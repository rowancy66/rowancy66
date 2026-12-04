#!/usr/bin/env python3
"""Render a public GitHub contribution calendar. No token or third-party API required."""
from __future__ import annotations
import csv
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
from io import StringIO
import json
from pathlib import Path
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

USER = "rowancy66"
BG = "#090e1b"
PANEL = "#111827"
PRIMARY = "#e8effb"
SECONDARY = "#a5b2c8"
MUTED = "#8594ae"
RAMP = ["#182235", "#1f6171", "#3a8b99", "#65b5c2", "#a0e3ec"]
SANS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif"
MONO = "'SFMono-Regular',Consolas,'Liberation Mono',monospace"


def label(x, y, value, size=14, color=SECONDARY, weight=400, anchor="start", mono=False):
    family = MONO if mono else SANS
    return f'<text x="{x}" y="{y}" fill="{color}" font-family="{family}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(value))}</text>'


def document(w, h, title, description, body, extra_style=""):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-labelledby="title desc">
<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>
<style>text{{font-kerning:normal}} .sweep{{animation:orbit 22s linear infinite}} .eyes{{animation:orbit 22s linear infinite}} @keyframes orbit{{0%,6%{{stroke-dashoffset:52}}90%,100%{{stroke-dashoffset:calc(-1 * var(--length))}}}} @media(prefers-reduced-motion:reduce){{.sweep,.eyes{{animation:none;display:none}}.eaten{{animation:none!important;opacity:1!important}}}} {extra_style}</style>
{body}</svg>'''


class PublicCalendarParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.tips = {}
        self.tip_for = None
        self.tip_text = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "td" and attr.get("data-date"):
            self.cells[attr["id"]] = {"date": attr["data-date"], "level": int(attr["data-level"])}
        if tag == "tool-tip" and attr.get("for") in self.cells:
            self.tip_for = attr["for"]
            self.tip_text = []

    def handle_data(self, value):
        if self.tip_for:
            self.tip_text.append(value)

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self.tip_for:
            text = "".join(self.tip_text).strip()
            if text.startswith("No contributions"):
                count = 0
            else:
                match = re.match(r"([\d,]+) contributions? on ", text)
                if not match:
                    raise ValueError(f"Unrecognized public contribution tooltip: {text[:80]}")
                count = int(match.group(1).replace(",", ""))
            self.tips[self.tip_for] = count
            self.tip_for = None

    def rows(self):
        if len(self.cells) < 300 or len(self.tips) != len(self.cells):
            raise ValueError("Incomplete public calendar; existing outputs were not changed")
        return sorted([dict(item, count=self.tips[key]) for key, item in self.cells.items()], key=lambda row: row["date"])


def parse_public_calendar(markup):
    parser = PublicCalendarParser()
    parser.feed(markup)
    rows = parser.rows()
    assert len({item["date"] for item in rows}) == len(rows)
    latest = date.fromisoformat(rows[-1]["date"])
    rows = [item for item in rows if date.fromisoformat(item["date"]).year == latest.year]
    return latest, rows


def stats(rows):
    return {"total": sum(item["count"] for item in rows), "active": sum(item["count"] > 0 for item in rows), "peak": max(item["count"] for item in rows)}


def outline(w, h):
    return f'<rect width="{w}" height="{h}" rx="12" fill="{BG}"/><rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="11.5" fill="none" stroke="#263248"/>'


def chart_grid(rows, cutoff, first, last, x, y, cell, gap, font_size):
    by_date = {row["date"]: row for row in rows}
    aligned = first - timedelta(days=(first.weekday()+1) % 7)
    columns = ((last-aligned).days // 7) + 1
    step = cell + gap
    content = []
    for weekday, text_value in ((1, "M"), (3, "W"), (5, "F")):
        content.append(label(x-18, y+weekday*step+cell-1, text_value, font_size, MUTED, anchor="end", mono=True))
    for month in range(first.month, last.month+1):
        start = date(first.year, month, 1)
        column = (start-aligned).days // 7
        px = x + column*step
        content.append(label(px, y-15, start.strftime("%b"), font_size, MUTED, mono=True))
    for col in range(columns):
        for weekday in range(7):
            current = aligned + timedelta(days=col*7+weekday)
            if current < first or current > last:
                continue
            px, py = x+col*step, y+weekday*step
            if current > cutoff:
                content.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" rx="2" fill="none" stroke="#182235" stroke-width=".8" opacity=".55"><title>{current.isoformat()}: future date</title></rect>')
            else:
                row = by_date[current.isoformat()]
                content.append(f'<rect x="{px}" y="{py}" width="{cell}" height="{cell}" rx="2" fill="{RAMP[row["level"]]}" data-date="{current.isoformat()}" data-count="{row["count"]}"><title>{current.isoformat()}: {row["count"]} contributions</title></rect>')
    return "".join(content)


def legend(x, y, size=11, step=16):
    s = label(x-12, y+size-1, "Less", 12, MUTED, anchor="end", mono=True)
    for level, color in enumerate(RAMP):
        s += f'<rect x="{x+level*step}" y="{y}" width="{size}" height="{size}" rx="2" fill="{color}"/>'
    return s + label(x+5*step+3, y+size-1, "More", 12, MUTED, mono=True)


def board(rows, cutoff, mobile=False):
    values = stats(rows)
    year = cutoff.year
    if not mobile:
        w, h = 1000, 385
        s = outline(w, h)
        s += label(34, 39, "A YEAR IN PIXELS", 16, SECONDARY, 500, mono=True)
        s += label(966, 39, str(year), 16, MUTED, anchor="end", mono=True)
        for x, value, caption in ((34, f'{values["total"]:,}', "CONTRIBUTIONS"), (363, values["active"], "ACTIVE DAYS"), (692, values["peak"], "BEST DAY")):
            s += label(x, 109, value, 48, PRIMARY, 600)
            s += label(x, 136, caption, 12, MUTED, mono=True)
        s += '<path d="M34 157H966" stroke="#243046"/>'
        s += chart_grid(rows, cutoff, date(year,1,1), date(year,12,31), 66, 197, 13, 4, 12)
        s += label(34, 355, f"PUBLIC GITHUB ACTIVITY · {cutoff.isoformat()}", 11, MUTED, mono=True)
        s += legend(836, 343)
    else:
        w, h = 600, 540
        s = outline(w, h)
        s += label(28, 38, "A YEAR IN PIXELS", 17, SECONDARY, 500, mono=True)
        s += label(572, 38, str(year), 17, MUTED, anchor="end", mono=True)
        for x, value, caption in ((28, f'{values["total"]:,}', "CONTRIBUTIONS"), (231, values["active"], "ACTIVE DAYS"), (434, values["peak"], "BEST DAY")):
            s += label(x, 103, value, 44, PRIMARY, 600)
            s += label(x, 130, caption, 16, MUTED, mono=True)
        s += '<path d="M28 153H572" stroke="#243046"/>'
        s += chart_grid(rows, cutoff, date(year,1,1), date(year,6,30), 54, 194, 14, 5, 18)
        s += chart_grid(rows, cutoff, date(year,7,1), date(year,12,31), 54, 369, 14, 5, 18)
        s += label(28, 517, f"UPDATED {cutoff.isoformat()}", 13, MUTED, mono=True)
        s += legend(432, 505)
    return document(w,h,f"{USER} — {year} public contributions",f'{values["total"]} contributions across {values["active"]} active days. Peak: {values["peak"]}. Data through {cutoff.isoformat()}. Open data/contributions.csv for individual values.',s)


def snake(rows, cutoff):
    # The static calendar above remains untouched; this is a separate decorative traversal.
    w, h = 1000, 206
    s = f'<rect width="{w}" height="{h}" rx="12" fill="{BG}"/>'
    s += label(28, 30, "FOLLOW THE CURIOSITY", 12, MUTED, mono=True)
    by_date = {r["date"]:r for r in rows}
    first = date(cutoff.year,1,1)
    last = date(cutoff.year,12,31)
    aligned = first-timedelta(days=(first.weekday()+1)%7)
    columns = ((last-aligned).days//7)+1
    cell, step, left, top = 11, 17, 54, 56
    path = []
    css = []
    total_steps = columns*7
    for col in range(columns):
        order = range(7) if col%2==0 else range(6,-1,-1)
        for row in order:
            current = aligned+timedelta(days=col*7+row)
            x,y=left+col*step,top+row*step
            path.append((x+cell/2,y+cell/2))
            if first<=current<=cutoff:
                item=by_date[current.isoformat()]
                if item["count"]:
                    idx=len(path)-1
                    when=6+84*(idx/total_steps)
                    next_when=min(when+0.2,90)
                    css.append(f'@keyframes eat{idx}{{0%,{when:.3f}%{{opacity:1}}{next_when:.3f}%,94%{{opacity:.09}}99%,100%{{opacity:1}}}} .e{idx}{{animation:eat{idx} 22s linear infinite}}')
                    class_name=f'eaten e{idx}'
                else:
                    class_name=""
                s+=f'<rect class="{class_name}" x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="{RAMP[item["level"]]}"/>'
            elif first<=current<=last:
                s+=f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2" fill="#121a29"/>'
    path_d="M"+"L".join(f'{x},{y}' for x,y in path)
    length=sum(abs(path[i][0]-path[i-1][0])+abs(path[i][1]-path[i-1][1]) for i in range(1,len(path)))
    # A finite dash travels once over the grid, restoring all cells before the next loop.
    css.append(f'.sweep,.eyes{{--length:{length}px;stroke-dasharray:52 {length*2};stroke-dashoffset:{length};}} .eyes{{stroke-dasharray:2 {length*2};animation-name:eye-travel}} @keyframes eye-travel{{0%,6%{{stroke-dashoffset:4}}90%,100%{{stroke-dashoffset:{-length-48}}}}}')
    s+=f'<path class="sweep" d="{path_d}" pathLength="{length}" fill="none" stroke="#b6c2ff" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>'
    s+=f'<path class="eyes" d="{path_d}" pathLength="{length}" transform="translate(-2,0)" fill="none" stroke="#111827" stroke-width="2" stroke-linecap="round"/>'
    s+=label(28,190,"THE SAME CONTRIBUTIONS. A LITTLE MORE PLAY.",10,MUTED,mono=True)
    return document(w,h,"Animated contribution trail","A decorative snake-like trail across the same public contribution calendar; use the static chart and CSV above for the original values.",s,"".join(css))


def render(root, markup):
    cutoff, rows = parse_public_calendar(markup)
    files = {
        "assets/contributions-desktop.svg": board(rows,cutoff),
        "assets/contributions-mobile.svg": board(rows,cutoff,True),
        "assets/contribution-snake.svg": snake(rows,cutoff),
    }
    csv_text=StringIO(newline="")
    writer=csv.writer(csv_text)
    writer.writerow(["date","contributions","level"])
    writer.writerows((r["date"],r["count"],r["level"]) for r in rows)
    files["data/contributions.csv"]=csv_text.getvalue()
    for name,value in files.items():
        if name.endswith(".svg"):
            ET.fromstring(value)
        target=root/name
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(value,encoding="utf-8")
    readme = root/"README.md"
    if readme.exists():
        previous = readme.read_text(encoding="utf-8")
        replacement = "<!-- CONTRIBUTION_ROWS:START -->\n\n| 日期 | 贡献次数 |\n| --- | ---: |\n" + "\n".join(f'| {r["date"]} | {r["count"]} |' for r in rows) + "\n\n<!-- CONTRIBUTION_ROWS:END -->"
        updated = re.sub(r"<!-- CONTRIBUTION_ROWS:START -->.*?<!-- CONTRIBUTION_ROWS:END -->", lambda match: replacement, previous, flags=re.S)
        if updated != previous:
            readme.write_text(updated,encoding="utf-8")
    print(json.dumps({"through":cutoff.isoformat(),"days":len(rows),**stats(rows)},ensure_ascii=False))
    return cutoff,rows


if __name__ == "__main__":
    destination=Path(__file__).resolve().parents[1]
    if len(sys.argv)>1:
        # A local, previously captured PUBLIC response can be used to reproduce a draft.
        markup=Path(sys.argv[1]).read_text(encoding="utf-8")
    else:
        request=urllib.request.Request(f"https://github.com/users/{USER}/contributions",headers={"User-Agent":"rowancy66-profile-calendar/1.0","Accept":"text/html"})
        with urllib.request.urlopen(request,timeout=30) as response:
            markup=response.read().decode("utf-8")
    render(destination,markup)
