"""Editable draw.io (diagrams.net) versions of the project's diagrams and charts.

- Graphviz diagrams (docs/img/*.dot, written by scripts/draw_diagrams.py): Graphviz computes the
  layout, and every node, cluster and edge becomes a normal draw.io shape or connector, so boxes,
  texts, colours and arrows can be moved and edited in draw.io.
- Charts from kg/graph_ml.json (PageRank, station catchment) and the walkway graph are written
  as draw.io shapes too (bars are rectangles whose length is the value).

Output: docs/diagrams/*.drawio. Open them at https://app.diagrams.net (File > Open from > Device)
or in the draw.io desktop app / VS Code extension; export PNG or SVG back to docs/img when edited.

Usage:  python scripts/make_drawio.py [extra.dot ...]
"""
import html
import json
import math
import re
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "diagrams"
INK, MUTED, BLUE, ORANGE, GRID = "#0E2A47", "#5B6B80", "#005BAC", "#E08600", "#E6EBF2"


class Doc:
    def __init__(self, name):
        self.name, self.cells, self.n = name, [], 2

    def _id(self):
        self.n += 1
        return f"c{self.n}"

    def box(self, x, y, w, h, label, style):
        i = self._id()
        self.cells.append(f'<mxCell id="{i}" value="{escape(label, {chr(34): "&quot;"})}" style="{style}" vertex="1" parent="1">'
                          f'<mxGeometry x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" as="geometry"/></mxCell>')
        return i

    def edge(self, src, dst, label, style, points=()):
        i = self._id()
        pts = "".join(f'<mxPoint x="{x:.1f}" y="{y:.1f}"/>' for x, y in points)
        self.cells.append(f'<mxCell id="{i}" value="{escape(label, {chr(34): "&quot;"})}" style="{style}" edge="1" parent="1" '
                          f'source="{src}" target="{dst}"><mxGeometry relative="1" as="geometry">'
                          + (f'<Array as="points">{pts}</Array>' if pts else "") + '</mxGeometry></mxCell>')

    def save(self):
        OUT.mkdir(parents=True, exist_ok=True)
        xml = (f'<mxfile host="campus-youbike-guide"><diagram name="{escape(self.name)}" id="{self.name}">'
               '<mxGraphModel grid="1" gridSize="10" guides="1" page="0" math="0"><root>'
               '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(self.cells) +
               '</root></mxGraphModel></diagram></mxfile>')
        path = OUT / f"{self.name}.drawio"
        path.write_text(xml, encoding="utf-8")
        return path



def find_dot():
    """Path of Graphviz's dot: on the PATH, or in the usual Windows install folder."""
    import os
    import shutil
    found = shutil.which("dot")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", "")):
        for exe in sorted(Path(base).glob("Graphviz*/bin/dot.exe")) if base else []:
            return str(exe)
    sys.exit("Graphviz (dot) was not found. The pictures in docs/img and docs/diagrams are already up to date, "
             "so this step can be skipped. To redraw them, install Graphviz "
             "(Windows: winget install -e --id Graphviz.Graphviz), then open a new terminal and run this again.")

def gv_html(label, name=""):
    """Graphviz label (plain or HTML-like) -> draw.io HTML label."""
    if label in (None, "", "\\N"):
        return html.escape(name)
    s = str(label)
    s = re.sub(r'<font\s+([^>]*)>', lambda m: _font(m.group(1)), s)
    s = re.sub(r'<br\s*(align="[a-z]+")?\s*/>', "<br>", s).replace("\\n", "<br>").replace("\n", "<br>")
    return s


def _font(attrs):
    size = re.search(r'point-size="([\d.]+)"', attrs)
    color = re.search(r'color="([^"]+)"', attrs)
    style = f' style="font-size:{float(size.group(1)):.0f}px"' if size else ""
    return f'<font{style}{f" color={chr(34)}{color.group(1)}{chr(34)}" if color else ""}>'


def from_dot(dot_path, name=None):
    data = json.loads(subprocess.run([find_dot(), "-Tjson", str(dot_path)], check=True, capture_output=True, text=True).stdout)
    H = float(data["bb"].split(",")[3])
    d = Doc(name or Path(dot_path).stem)
    objs = data.get("objects", [])
    gfont = data.get("fontname", "Helvetica")
    if data.get("label"):
        lx, ly = map(float, data["lp"].split(","))
        d.box(lx - 450, H - ly - 14, 900, 28, gv_html(data["label"]),
              f"text;strokeColor=none;fillColor=none;html=1;align=center;verticalAlign=middle;fontSize={data.get('fontsize', 18)};fontFamily={gfont};fontColor={INK};")
    ids = {}
    for i, o in enumerate(objs):            # clusters first, so they sit behind the nodes
        if "bb" in o and "pos" not in o:
            x1, y1, x2, y2 = map(float, o["bb"].split(","))
            d.box(x1, H - y2, x2 - x1, y2 - y1, gv_html(o.get("label", "")),
                  f"rounded=1;arcSize=6;whiteSpace=wrap;html=1;fillColor=none;strokeColor={o.get('color', '#D5DEEA')};"
                  f"verticalAlign=top;align=center;fontSize={o.get('fontsize', 14)};fontFamily={gfont};fontColor={INK};")
    for i, o in enumerate(objs):
        if "pos" not in o:
            continue
        x, y = map(float, o["pos"].split(","))
        w, h = float(o["width"]) * 72, float(o["height"]) * 72
        shape = o.get("shape", "box")
        if shape in ("plaintext", "plain") or o.get("style") == "invis":
            style = "text;strokeColor=none;fillColor=none;html=1;align=center;verticalAlign=middle;"
        elif shape in ("circle", "ellipse", "point"):
            style = "ellipse;shape=ellipse;perimeter=ellipsePerimeter;html=1;"
        elif shape == "note":
            style = "shape=note;size=10;whiteSpace=wrap;html=1;"
        else:
            style = ("rounded=1;" if "rounded" in o.get("style", "") else "") + "whiteSpace=wrap;html=1;"
        style += (f"fillColor={o.get('fillcolor', '#FFFFFF') if 'filled' in o.get('style', '') or shape != 'box' else 'none'};"
                  f"strokeColor={o.get('color', '#9AA7B8')};fontColor={o.get('fontcolor', '#000000')};"
                  f"strokeWidth={o.get('penwidth', 1)};fontSize={o.get('fontsize', 11)};fontFamily={o.get('fontname', gfont)};")
        if o.get("style") == "invis":
            style += "opacity=0;"
        label = str(o.get("label") or "")
        if 'align="left"' in label:          # Graphviz left-aligned lines (legends)
            style += "align=left;spacingLeft=10;"
        h += 4 * label.count("<br")            # draw.io lays out lines a little taller than Graphviz
        ids[i] = d.box(x - w / 2, H - y - h / 2, w, h, gv_html(o.get("label"), o.get("name", "")), style)
    for e in data.get("edges", []):
        t, h_ = int(e["tail"]), int(e["head"])
        if t not in ids or h_ not in ids or e.get("style") == "invis":
            continue
        pts = []
        for tok in e.get("pos", "").split():
            if tok.startswith(("e,", "s,")):
                continue
            px, py = map(float, tok.split(","))
            pts.append((px, H - py))
        if t == h_:                       # a loop: draw.io draws it by itself
            way = []
        elif e.get("label") and e.get("lp"):  # route through Graphviz's label point, so labels do not collide
            lx, ly = map(float, e["lp"].split(","))
            way = [(lx, H - ly)]
        else:                             # a few control points keep Graphviz's route
            way = pts[3:-3:3] if len(pts) > 7 else []
        arrow = e.get("arrowhead", "normal")
        style = ("html=1;" + ("edgeStyle=loopEdgeStyle;" if t == h_ else "curved=1;rounded=1;") + "endArrow=" + ("block;endFill=0;" if arrow == "empty" else "classic;endFill=1;")
                 + ("startArrow=classic;startFill=1;" if e.get("dir") == "both" else "")
                 + ("dashed=1;" if e.get("style") == "dashed" else "")
                 + ("dashed=1;dashPattern=1 3;" if e.get("style") == "dotted" else "")
                 + f"strokeColor={e.get('color', '#7F8EA3')};fontColor={e.get('fontcolor', e.get('color', MUTED))};"
                 f"strokeWidth={e.get('penwidth', 1)};fontSize={e.get('fontsize', 10)};labelBackgroundColor=#FFFFFF;")
        d.edge(ids[t], ids[h_], gv_html(e.get("label", "")), style, way)
    return d.save()


def bar_chart(name, title, subtitle, items, xlabel, highlight=None, note=None, unit=""):
    """Horizontal bar chart as draw.io shapes: one rectangle and two texts per bar."""
    d = Doc(name)
    left, top, width, bar_h, gap = 230, 70, 520, 20, 12
    top_v = max(v for _, v in items)
    step = next(m * 10 ** e for e in range(-2, 6) for m in (1, 2, 2.5, 5) if m * 10 ** e * 4 >= top_v)
    vmax = step * 4
    d.box(0, 0, 900, 26, f"<b>{html.escape(title)}</b>", f"text;strokeColor=none;fillColor=none;html=1;align=left;fontSize=17;fontColor={INK};")
    d.box(0, 28, 900, 20, html.escape(subtitle), f"text;strokeColor=none;fillColor=none;html=1;align=left;fontSize=12;fontColor={MUTED};")
    for k in range(5):
        x = left + width * k / 4
        d.box(x, top - 6, 1, len(items) * (bar_h + gap) + 6, "", f"shape=line;direction=south;strokeColor={GRID};html=1;")
        d.box(x - 30, top + len(items) * (bar_h + gap) + 4, 60, 16, f"{step * k:g}",
              f"text;strokeColor=none;fillColor=none;html=1;align=center;fontSize=10;fontColor={MUTED};")
    for i, (label, v) in enumerate(items):
        y = top + i * (bar_h + gap)
        col = ORANGE if highlight and highlight(label) else BLUE
        d.box(0, y, left - 10, bar_h, html.escape(label), f"text;strokeColor=none;fillColor=none;html=1;align=right;verticalAlign=middle;fontSize=12;fontColor={INK};")
        d.box(left, y, max(width * v / vmax, 1), bar_h, "", f"rounded=0;html=1;fillColor={col};strokeColor=none;")
        d.box(left + width * v / vmax + 6, y, 80, bar_h, f"{v:g}{unit}", f"text;strokeColor=none;fillColor=none;html=1;align=left;verticalAlign=middle;fontSize=11;fontColor={INK};")
    y = top + len(items) * (bar_h + gap) + 24
    d.box(left, y, width, 18, html.escape(xlabel), f"text;strokeColor=none;fillColor=none;html=1;align=center;fontSize=11;fontColor={MUTED};")
    if note:
        d.box(0, y + 24, 900, 18, html.escape(note), f"text;strokeColor=none;fillColor=none;html=1;align=left;fontSize=11;fontColor={MUTED};")
    return d.save()


def walkway():
    """The Tour A walkway graph at map positions, node size = betweenness."""
    import csv
    res = json.loads((ROOT / "kg" / "graph_ml.json").read_text(encoding="utf-8"))
    bt = res["walkway"]["betweenness"]
    with open(ROOT / "data" / "walkway_nodes.csv", encoding="utf-8") as f:
        nodes = {r["id"]: r for r in csv.DictReader(f)}
    with open(ROOT / "data" / "walkway_edges.csv", encoding="utf-8") as f:
        edges = list(csv.DictReader(f))
    lat = [float(r["lat"]) for r in nodes.values()]
    lng = [float(r["lng"]) for r in nodes.values()]
    sx, sy = 650 / (max(lng) - min(lng)), 650 / (max(lat) - min(lat)) * math.cos(math.radians(25))
    s = min(sx, sy)
    d = Doc("walkway_graph")
    d.box(0, 0, 900, 26, "<b>Tour A walkway graph: node size = betweenness centrality</b>",
          f"text;strokeColor=none;fillColor=none;html=1;align=left;fontSize=17;fontColor={INK};")
    hub = max(bt, key=bt.get)
    ids = {}
    for nid, r in nodes.items():
        size = 16 + 60 * bt[nid]
        x = 330 + (float(r["lng"]) - min(lng)) * s
        y = 60 + (max(lat) - float(r["lat"])) * s / math.cos(math.radians(25))
        ids[nid] = d.box(x - size / 2, y - size / 2, size, size, "",
                         f"ellipse;shape=ellipse;perimeter=ellipsePerimeter;html=1;fillColor={ORANGE if nid == hub else BLUE};strokeColor=#FFFFFF;strokeWidth=2;")
        dx, dy, align = {"A01": (-270 - size, -22, "right"), "A03": (-270 - size, 8, "right"),
                         "A09": (0, -24, "left"), "A04": (0, 6, "left")}.get(nid, (0, -9, "left"))
        d.box(x + size / 2 + 4 + dx, y + dy, 260, 18, f"{'<b>' if nid == hub else ''}{nid} {html.escape(r['name'])} ({bt[nid]:.2f}){'</b>' if nid == hub else ''}",
              f"text;strokeColor=none;fillColor=none;html=1;align={align};verticalAlign=middle;fontSize=11;fontColor={INK};")
    for e in edges:
        d.edge(ids[e["from"]], ids[e["to"]], "", "html=1;endArrow=none;strokeColor=#B7C3D3;strokeWidth=2;")
    d.box(0, 790, 900, 18, f"{hub} {html.escape(nodes[hub]['name'])} lies on {bt[hub]:.0%} of shortest paths between other panoramas. "
          "The graph is a tree: 13 panoramas, 12 links, no loops.", f"text;strokeColor=none;fillColor=none;html=1;align=left;fontSize=11;fontColor={MUTED};")
    return d.save()


def main():
    made = [from_dot(p) for p in sorted((ROOT / "docs" / "img").glob("*.dot"))]
    made += [from_dot(Path(p)) for p in sys.argv[1:]]
    gm = ROOT / "kg" / "graph_ml.json"
    if gm.exists():
        res = json.loads(gm.read_text(encoding="utf-8"))
        labels = {"YouBike_Taipei": "YouBike 2.0 (Taipei)"}
        made.append(bar_chart("graph_ml_pagerank", "Most central entities of the extracted knowledge graph",
                              "PageRank (%) after entity resolution merged duplicate names",
                              [(labels.get(n, n), round(v * 100, 2)) for n, v in res["pagerank_top10_after_er"]], "PageRank (%)"))
        tour = {c["station"] for c in res["station_catchment"] if c["in_tour"]}
        made.append(bar_chart("graph_ml_catchment", "Station catchment: organization units per nearest station",
                              "Nearest station of each unit, inferred by the property chain housedIn o nearestStation",
                              [(c["station"], c["units"]) for c in res["station_catchment"] if c["units"]],
                              "organization units (colleges, departments, offices, centres)",
                              highlight=lambda s: s not in tour,
                              note="Orange: station not covered by the 360° tour (no panorama at the station)."))
        made.append(walkway())
    for p in made:
        print("wrote", p.relative_to(ROOT) if p.is_relative_to(ROOT) else p)


if __name__ == "__main__":
    sys.exit(main())
