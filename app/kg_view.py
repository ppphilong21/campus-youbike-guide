"""Knowledge graph views for the app.

- full_graph(): the whole graph GraphRAG built, filtered by entity type or around one entity
- answer_subgraph(): only the entities and relationships one answer used, plus, in Hybrid
  mode, the distances the app computed from coordinates
- graph_html(): draws nodes and edges as an interactive vis-network page (pyvis), with the
  JavaScript inlined so it also works without internet during a demo

The graph is read from <root>/output/entities.parquet and relationships.parquet.
"""
import html
import re
from collections import defaultdict
from pathlib import Path

import pandas as pd

TYPE_COLORS = {
    "YOUBIKE_STATION": "#f08c00",
    "BUILDING": "#1c7ed6",
    "GATE": "#7048e8",
    "ROAD": "#868e96",
    "PARKING": "#495057",
    "BUS_STOP": "#0ca678",
    "LANDMARK": "#2f9e44",
    "FACILITY": "#1098ad",
    "DEPARTMENT": "#4263eb",
    "OFFICE": "#5f3dc4",
    "DISTRICT": "#74b816",
    "SERVICE": "#e8590c",
    "FEE": "#e03131",
    "RULE": "#c2255c",
    "PAYMENT_METHOD": "#ae3ec9",
    "USER_GROUP": "#d6336c",
}
OTHER_COLOR = "#adb5bd"
# Types the 4B model made up or misspelled during extraction (24 entities, see scripts/graph_quality.py),
# shown as the schema type they belong to. The index itself is unchanged: "type_raw" keeps what the
# model wrote, and Hybrid v2 still uses that, so its evaluation results stay comparable.
TYPE_FIX = {"YOBIKE_STATION": "YOUBIKE_STATION", "DORMITORY": "BUILDING", "FEES": "FEE",
            "SECURITY_POST": "FACILITY", "PROGRAM": "DEPARTMENT", "BICYCLE": "SERVICE", "LIMIT": "RULE"}
LIVE_COLOR = "#f08c00"
COMMUNITY_COLORS = ["#1c7ed6", "#f08c00", "#2f9e44", "#e03131", "#7048e8", "#0ca678", "#c2255c", "#5c940d",
                    "#1098ad", "#e8590c", "#4263eb", "#ae3ec9", "#868e96", "#d6336c", "#495057", "#74b816"]


def type_color(t):
    return TYPE_COLORS.get(str(t or "").upper(), OTHER_COLOR)


def _clean(text):
    """Entity text comes from the model, so angle brackets are replaced before it goes into the
    page: nothing it writes can close the script tag or add HTML."""
    return str(text or "").replace("<", "\u2039").replace(">", "\u203a")


KEEP_UPPER = {"NTU", "NTUST", "NTNU", "MRT", "TPASS", "IC", "QR", "NT", "CSIE", "ATM", "EV", "TV"}
SMALL_WORDS = {"AND", "OF", "THE", "TO", "FOR", "IN", "ON", "AT", "BY", "VIA", "A", "AN"}


def pretty(title):
    """GraphRAG stores names in capitals; show 'NTU AND NTNU' as 'NTU and NTNU', 'EE BUILDING' as
    'EE Building' and 'YOUBIKE 2.0E' as 'YouBike 2.0E'."""
    title = str(title or "")
    if not title.isupper():
        return title

    def word(m):
        w = m.group(0)
        if w == "YOUBIKE":
            return "YouBike"
        if w in SMALL_WORDS:
            return w.lower()
        if w in KEEP_UPPER or len(w) <= 2:
            return w
        return w.capitalize()

    out = re.sub(r"[A-Z]+", word, title)
    return out[0].upper() + out[1:] if out else out


def _short(text, n=300):
    text = " ".join(_clean(text).split())
    return text if len(text) <= n else text[: n - 3] + "..."


def doc_labels(root):
    """Readable name of each input text, for the screen ('faq_rates.txt' -> 'YouBike rates in Taipei
    City'): the first line after the source note; for a station text, the part before 'is a YouBike'."""
    labels = {}
    for f in sorted((Path(root) / "input").glob("*.txt")):
        try:
            lines = [ln.strip() for ln in f.read_text(encoding="utf-8").splitlines()]
        except OSError:
            continue
        body = [ln for ln in lines if ln and not ln.lower().startswith("source:")]
        if body:
            label = re.split(r" is an? YouBike", body[0])[0]
            labels[f.name] = label if len(label) <= 90 else label[:87] + "..."
    return labels


def doc_label(labels, name):
    """The readable name of an input text, or its file name made readable."""
    return labels.get(name) or Path(str(name)).stem.replace("_", " ").capitalize()


def load_graph(root):
    """Read the index once. Returns a dict, or None when the index is not there yet."""
    out = Path(root) / "output"
    if not (out / "entities.parquet").exists():
        return None
    ents = pd.read_parquet(out / "entities.parquet")
    rels = pd.read_parquet(out / "relationships.parquet")
    ents["type_raw"] = ents["type"].fillna("").astype(str).str.upper()
    ents["type"] = ents["type_raw"].str.replace(" ", "_").map(lambda t: TYPE_FIX.get(t, t))
    ents["description"] = ents["description"].fillna("")

    # Source texts of each entity: entity -> text units -> documents, by their readable names
    files = defaultdict(set)
    if (out / "text_units.parquet").exists() and (out / "documents.parquet").exists():
        units = pd.read_parquet(out / "text_units.parquet")
        docs = pd.read_parquet(out / "documents.parquet")
        labels = doc_labels(root)
        doc_title = {i: doc_label(labels, t) for i, t in zip(docs["id"], docs["title"])}
        unit_doc = dict(zip(units["id"], units["document_id"]))
        for title, unit_ids in zip(ents["title"], ents["text_unit_ids"]):
            for u in list(unit_ids) if unit_ids is not None else []:
                if unit_doc.get(u) in doc_title:
                    files[title].add(doc_title[unit_doc[u]])

    # Community of each entity at the lowest level, for the "colour by community" option
    community = {}
    if (out / "communities.parquet").exists():
        comms = pd.read_parquet(out / "communities.parquet")
        id_to_title = dict(zip(ents["id"], ents["title"]))
        for _, c in comms.sort_values("level", ascending=False).iterrows():
            for eid in c["entity_ids"] if c["entity_ids"] is not None else []:
                if eid in id_to_title:
                    community[id_to_title[eid]] = int(c["community"])

    return {"root": str(root), "entities": ents, "relationships": rels,
            "files": {k: sorted(v) for k, v in files.items()}, "community": community,
            "by_title": {t: r for t, r in zip(ents["title"], ents.to_dict("records"))},
            "upper": {str(t).upper(): t for t in ents["title"]}}


def find_title(g, name):
    """Entity title in the graph for a name, ignoring case ('Library' -> 'LIBRARY')."""
    return g["upper"].get(str(name or "").strip().upper()) if g else None


def _node(g, title, color_by="type", highlight=False):
    row = g["by_title"].get(title, {})
    t = row.get("type", "")
    if color_by == "community":
        c = g["community"].get(title)
        color = COMMUNITY_COLORS[c % len(COMMUNITY_COLORS)] if c is not None else OTHER_COLOR
    else:
        color = type_color(t)
    degree = int(row.get("degree") or 0)
    files = ", ".join(g["files"].get(title, [])) or "-"
    label = _clean(pretty(title))
    return {"id": title, "label": label, "color": color,
            "size": 10 + min(degree, 20) * 1.5, "type": t or "ENTITY",
            "tooltip": f"{_clean(title)}\nType: {_clean(t) or '-'}   Links: {degree}\nFound in: {_clean(files)}\n\n{_short(row.get('description'))}",
            "border": highlight}


def full_graph(g, types=None, min_degree=0, focus=None, hops=1, color_by="type"):
    """Nodes and edges of the whole graph, or of the neighbourhood around `focus`."""
    ents, rels = g["entities"], g["relationships"]
    keep = set(ents["title"])
    if types:
        keep = set(ents.loc[ents["type"].isin(types), "title"])
    if min_degree:
        keep &= set(ents.loc[ents["degree"] >= min_degree, "title"])
    if focus:
        around = {focus}
        for _ in range(hops):
            nxt = set(rels.loc[rels["source"].isin(around), "target"]) | set(rels.loc[rels["target"].isin(around), "source"])
            around |= nxt
        keep = (keep & around) | {focus}
    nodes = [_node(g, t, color_by, highlight=(t == focus)) for t in sorted(keep)]
    edges = [{"from": r["source"], "to": r["target"], "tooltip": _short(r["description"], 200),
              "width": 1 + min(float(r.get("weight") or 1), 10) / 4}
             for r in rels.to_dict("records") if r["source"] in keep and r["target"] in keep]
    return nodes, edges


def answer_subgraph(g, entity_titles, rel_pairs, place=None, stations=()):
    """The part of the graph one answer used.

    entity_titles, rel_pairs: what the search put in the model's context.
    place, stations: Hybrid mode only. place is a name, stations are (name, distance_m).
    Edges: thick = given to the model, thin dashed = other links in the graph between the
    same entities, orange dashed = straight-line distance computed by the app.
    """
    titles = [t for t in entity_titles if t in g["by_title"]]
    nodes = {t: _node(g, t) for t in titles}
    edges, seen = [], set()
    rels = g["relationships"]
    for s, t in rel_pairs:
        if s in nodes and t in nodes:
            seen.add(frozenset((s, t)))
            desc = rels.loc[((rels["source"] == s) & (rels["target"] == t)) | ((rels["source"] == t) & (rels["target"] == s)), "description"]
            edges.append({"from": s, "to": t, "width": 3, "tooltip": _short(desc.iloc[0] if len(desc) else "", 200)})
    for r in rels.to_dict("records"):
        pair = frozenset((r["source"], r["target"]))
        if r["source"] in nodes and r["target"] in nodes and pair not in seen:
            seen.add(pair)
            edges.append({"from": r["source"], "to": r["target"], "width": 1, "dashes": True,
                          "tooltip": "In the graph, not given to the model: " + _short(r["description"], 160)})
    if place:
        p = find_title(g, place) or place
        if p not in nodes:
            nodes[p] = {"id": p, "label": _clean(place), "color": type_color("BUILDING"), "size": 18, "type": "PLACE",
                        "tooltip": f"{_clean(place)}\nRecognised in the question", "border": True}
        else:
            nodes[p]["border"] = True
        for name, dist in stations:
            sid = find_title(g, name) or find_title(g, f"{name} station") or f"{name} station"
            if sid not in nodes:
                nodes[sid] = {"id": sid, "label": _clean(f"{name} station"), "color": LIVE_COLOR, "size": 16,
                              "type": "YOUBIKE_STATION", "tooltip": _clean(f"{name} station\nFrom the live YouBike data"),
                              "border": False}
            edges.append({"from": p, "to": sid, "width": 2, "dashes": True, "color": LIVE_COLOR,
                          "label": f"{dist} m" if dist is not None else "",
                          "tooltip": "Straight-line distance computed by the app from coordinates"})
    return list(nodes.values()), edges


def graph_html(nodes, edges, height=620, physics=True, directed=False):
    """Interactive graph as one HTML page (vis-network inlined, works offline)."""
    from pyvis.network import Network

    net = Network(height=f"{height}px", width="100%", bgcolor="#ffffff", font_color="#212529",
                  cdn_resources="in_line", directed=directed)
    for n in nodes:
        net.add_node(_clean(n["id"]), label=n["label"], title=n["tooltip"], color=n["color"], size=n["size"],
                     borderWidth=4 if n.get("border") else 1, shape="dot")
    for e in edges:
        kw = {k: e[k] for k in ("width", "dashes", "color", "label", "arrows") if k in e and e[k] not in (None, "")}
        net.add_edge(_clean(e["from"]), _clean(e["to"]), title=e.get("tooltip", ""), **kw)
    net.set_options("""
    {
      "nodes": {"font": {"size": 13, "face": "Arial"}},
      "edges": {"color": {"color": "#adb5bd", "highlight": "#495057"}, "smooth": false, "font": {"size": 11, "align": "top"}},
      "interaction": {"hover": true, "tooltipDelay": 120, "navigationButtons": true, "keyboard": false},
      "physics": {"enabled": %s, "solver": "forceAtlas2Based",
                  "forceAtlas2Based": {"gravitationalConstant": -60, "springLength": 110, "avoidOverlap": 0.4},
                  "stabilization": {"iterations": 250}}
    }""" % ("true" if physics else "false"))
    page = net.generate_html()
    # Fit the whole graph in view once the layout settles, and again whenever the frame is
    # shown or resized (a graph drawn inside a hidden tab starts with zero size).
    fit = """
<script>
(function () {
  function fit() { try { network.fit({animation: false}); } catch (e) {} }
  try { network.once("stabilizationIterationsDone", fit); } catch (e) {}
  window.addEventListener("resize", fit);
  var el = document.getElementById("mynetwork");
  if (el && "IntersectionObserver" in window) {
    new IntersectionObserver(function (es) { if (es[0].isIntersecting) { fit(); } }).observe(el);
  }
  setTimeout(fit, 1500);
})();
</script>
"""
    return page.replace("</body>", fit + "</body>") if "</body>" in page else page + fit


def legend_html(types):
    chips = "".join(
        f'<span style="display:inline-block;margin:2px 10px 2px 0;font-size:13px">'
        f'<span style="display:inline-block;width:11px;height:11px;border-radius:50%;background:{type_color(t)};'
        f'margin-right:5px;vertical-align:-1px"></span>{html.escape(t.replace("_", " ").lower())}</span>' for t in types)
    return f"<div>{chips}</div>"


def entity_details(g, title):
    """Description, files and neighbours of one entity, for the details panel."""
    row = g["by_title"].get(title)
    if row is None:
        return None
    rels = g["relationships"]
    links = [(r["target"] if r["source"] == title else r["source"], r["description"])
             for r in rels.to_dict("records") if title in (r["source"], r["target"])]
    return {"title": title, "type": row.get("type", ""), "type_raw": row.get("type_raw", ""),
            "degree": int(row.get("degree") or 0),
            "description": row.get("description", ""), "files": g["files"].get(title, []), "links": links}


# ---------------------------------------------------------------- campus KG (ontology, RDF)
# kg/kg_view.json is written by scripts/export_kg_view.py from kg/campus_kg.ttl and
# kg/campus_kg_full.ttl, so the app does not need rdflib.

RDF_GROUP_COLORS = {
    "Building": "#1c7ed6", "YouBike station": "#f08c00", "Gate": "#7048e8", "360° panorama": "#0ca678",
    "Academic unit": "#4263eb", "Administrative unit": "#9c36b5", "Facility": "#1098ad", "Landmark": "#2f9e44",
    "Other place": "#868e96", "Screen message": "#e03131", "Message detail": "#ff8787", "Service": "#e8590c",
    "Extracted name (GraphRAG)": "#ced4da",
}
EDGE_STYLE = {  # kind -> how the edge is drawn
    "data": {"color": "#7F8EA3", "dashes": False, "width": 1.6},
    "inferred": {"color": "#E08600", "dashes": True, "width": 1.6},
    "resolution": {"color": "#ADB5BD", "dashes": [2, 4], "width": 1},
}
RDF_PROPS = ["housedIn", "nearestStation", "nearestGate", "landmarkNear", "linksTo", "shows", "stationAt",
             "shownDuring", "possibleCause", "contactChannel", "locatedIn", "partOfSystem"]
RDF_PROPS_DEFAULT = RDF_PROPS[:10]   # locatedIn and partOfSystem tie everything to two hub nodes
STATION_COLORS = ["#f08c00", "#1c7ed6", "#2f9e44", "#9c36b5", "#e03131", "#0ca678", "#5c940d", "#c2255c",
                  "#1098ad", "#7048e8", "#d9480f", "#364fc7", "#087f5b", "#a61e4d", "#5f3dc4", "#e67700", "#495057"]
KIND_TEXT = {"data": "in the data", "inferred": "inferred by the OWL reasoner", "resolution": "entity resolution"}


def load_rdf_view(path):
    import json
    p = Path(path)
    if not p.exists():
        return None
    v = json.loads(p.read_text(encoding="utf-8"))
    v["by_id"] = {n["id"]: n for n in v["nodes"]}
    return v


def _short_label(text, n=30):
    t = str(text)
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def station_color(view, sid):
    order = sorted(view["stations"])
    return STATION_COLORS[order.index(sid) % len(STATION_COLORS)] if sid in order else "#dee2e6"


MESSAGE_PROPS = ["shownDuring", "possibleCause", "contactChannel"]
MESSAGE_COLORS = {"ScreenMessage": "#e03131", "Operation": "#e8590c", "Cause": "#c2255c", "ServiceChannel": "#1c7ed6"}
MESSAGE_EDGE_COLORS = {"shownDuring": "#e8590c", "possibleCause": "#c2255c", "contactChannel": "#1c7ed6"}
OTHER_MESSAGE_COLOR = "#ffa8a8"


def message_subgraph(view, msg_ids):
    """The screen messages of a question in the campus KG, for graph_html(directed=True).

    Thick lines: the relations of the asked messages (their operation, causes and contact channel),
    which are the facts given to the model. Thin dashed lines: the other screen messages that point to
    the same operation or cause. Returns (nodes, edges, number of thick relations)."""
    asked = [f"msg_{i}" for i in msg_ids if f"msg_{i}" in view["by_id"]]
    rels = [e for e in view["edges"] if e["kind"] == "data" and e["p"] in MESSAGE_PROPS]
    used = [e for e in rels if e["s"] in asked]
    targets = {e["o"] for e in used}
    other = [e for e in rels if e["o"] in targets and e["s"] not in asked]
    keep = list(dict.fromkeys(asked + sorted(targets) + sorted({e["s"] for e in other})))
    nodes = []
    for i in keep:
        n = view["by_id"][i]
        mine, cls = i in asked, n["cls"]
        zh = f" ({n['zh']})" if n.get("zh") else ""
        nodes.append({"id": i, "label": n["label"] + (f"\n{n['zh']}" if mine and n.get("zh") else ""),
                      "color": MESSAGE_COLORS.get(cls, OTHER_COLOR) if (mine or i in targets) else OTHER_MESSAGE_COLOR,
                      "size": 26 if mine else 17 if i in targets else 11, "border": mine,
                      "type": cls, "tooltip": f"{n['label']}{zh}\nClass: {cls}"})
    edges = []
    for e in used:
        c = MESSAGE_EDGE_COLORS[e["p"]]
        edges.append({"from": e["s"], "to": e["o"], "label": e["p"], "color": c, "width": 3, "arrows": "to",
                      "tooltip": f"{view['by_id'][e['s']]['label']} —{e['p']}→ {view['by_id'][e['o']]['label']}\n"
                                 "(given to the model as a fact)"})
    for e in other:
        edges.append({"from": e["s"], "to": e["o"], "color": "#ced4da", "width": 1, "dashes": True, "arrows": "to",
                      "tooltip": f"{view['by_id'][e['s']]['label']} —{e['p']}→ {view['by_id'][e['o']]['label']}"})
    return nodes, edges, len(used)


def message_legend_html(nodes):
    """Legend of message_subgraph(): the node kinds that are drawn."""
    kinds = [("ScreenMessage", "screen message in the question", MESSAGE_COLORS["ScreenMessage"]),
             ("Operation", "operation", MESSAGE_COLORS["Operation"]), ("Cause", "cause", MESSAGE_COLORS["Cause"]),
             ("ServiceChannel", "contact channel", MESSAGE_COLORS["ServiceChannel"])]
    have = {n["type"] for n in nodes}
    items = [(label, color) for cls, label, color in kinds if cls in have]
    if any(n["color"] == OTHER_MESSAGE_COLOR for n in nodes):
        items.append(("other screen message", OTHER_MESSAGE_COLOR))
    chips = "".join(
        f'<span style="display:inline-block;margin:2px 10px 2px 0;font-size:13px">'
        f'<span style="display:inline-block;width:11px;height:11px;border-radius:50%;background:{c};'
        f'margin-right:5px;vertical-align:-1px"></span>{html.escape(label)}</span>' for label, c in items)
    return f"<div>{chips}</div>"


def rdf_graph(view, props, inferred=True, resolution=False, focus=None, hops=1, color_by="class", size_by_rank=True,
              subset=None):
    """Nodes and edges of the campus KG for graph_html(), with arrows and the property as edge label.

    Solid grey: a fact in the data; dashed orange: added by the OWL 2 RL reasoner (inverse,
    transitive, property chain, subproperty); dotted: a GraphRAG name linked to the KG instance.
    """
    kinds = {"data"} | ({"inferred"} if inferred else set()) | ({"resolution"} if resolution else set())
    es = [e for e in view["edges"] if e["kind"] in kinds and (e["p"] in props or e["kind"] == "resolution")]
    keep = {e["s"] for e in es} | {e["o"] for e in es}
    if subset is not None:  # only these instances (for example the IRIs in a SPARQL result)
        keep = {i for i in subset if i in view["by_id"]}
    elif focus:
        around = {focus}
        for _ in range(hops):
            around |= {e["o"] for e in es if e["s"] in around} | {e["s"] for e in es if e["o"] in around}
        keep = around
    es = [e for e in es if e["s"] in keep and e["o"] in keep]
    nodes = []
    for i in sorted(keep):
        n = view["by_id"].get(i)
        if n is None:
            continue
        color = (station_color(view, n.get("station")) if color_by == "station"
                 else RDF_GROUP_COLORS.get(n["group"], OTHER_COLOR))
        size = 8 + 600 * n.get("pagerank", 0) if size_by_rank else 12
        attrs = "".join(f"\n{k}: {v}" for k, v in n.get("attrs", {}).items())
        near = view["stations"].get(n.get("station")) if n.get("station") and n["group"] != "YouBike station" else None
        tip = (f"{n['label']}" + (f" ({n['zh']})" if n.get("zh") else "") + f"\nClass: {n['cls']}  ·  {n['group']}"
               + attrs + (f"\nNearest station: {near}" if near else "")
               + f"\nPageRank: {n.get('pagerank', 0):.4f}")
        nodes.append({"id": i, "label": _short_label(n["label"]), "color": color, "size": min(size, 40),
                      "type": n["group"], "tooltip": tip, "border": i == focus})
    edges = []
    for e in es:
        st = EDGE_STYLE[e["kind"]]
        edges.append({"from": e["s"], "to": e["o"], "label": "" if e["kind"] == "resolution" else e["p"],
                      "color": st["color"], "dashes": st["dashes"], "width": st["width"], "arrows": "to",
                      "tooltip": f"{view['by_id'].get(e['s'], {}).get('label', e['s'])} —{e['p']}→ "
                                 f"{view['by_id'].get(e['o'], {}).get('label', e['o'])}\n({KIND_TEXT[e['kind']]})"})
    return nodes, edges


def rdf_legend_html(view, nodes, color_by="class"):
    def chip(color, text, round_=True):
        r = "50%" if round_ else "2px"
        return (f'<span style="display:inline-block;margin:2px 12px 2px 0;font-size:13px">'
                f'<span style="display:inline-block;width:11px;height:11px;border-radius:{r};background:{color};'
                f'margin-right:5px;vertical-align:-1px"></span>{html.escape(text)}</span>')
    shown = {n["id"] for n in nodes}
    if color_by == "station":
        used = sorted({view["by_id"][i].get("station") for i in shown if view["by_id"][i].get("station")})
        chips = "".join(chip(station_color(view, s), view["stations"].get(s, s)) for s in used)
        chips += chip("#dee2e6", "no nearest station")
    else:
        groups = [g for g in RDF_GROUP_COLORS if any(view["by_id"][i]["group"] == g for i in shown)]
        chips = "".join(chip(RDF_GROUP_COLORS[g], g) for g in groups)
    lines = ('<span style="font-size:13px;margin-right:14px"><b style="color:#7F8EA3">——</b> in the data</span>'
             '<span style="font-size:13px;margin-right:14px"><b style="color:#E08600">- - -</b> inferred by the reasoner</span>'
             '<span style="font-size:13px"><b style="color:#ADB5BD">· · ·</b> entity resolution (GraphRAG name → KG)</span>')
    return f"<div>{chips}</div><div style='margin-top:4px'>{lines}</div>"


def rdf_relations(view, node_id):
    """Every relation of one instance: (direction, property, other label, how we know it)."""
    rows = []
    for e in view["edges"]:
        if e["s"] == node_id:
            rows.append(("→", e["p"], view["by_id"].get(e["o"], {}).get("label", e["o"]), KIND_TEXT[e["kind"]]))
        elif e["o"] == node_id:
            rows.append(("←", e["p"], view["by_id"].get(e["s"], {}).get("label", e["s"]), KIND_TEXT[e["kind"]]))
    order = {"in the data": 0, "inferred by the OWL reasoner": 1, "entity resolution": 2}
    return sorted(rows, key=lambda r: (order[r[3]], r[1], r[0], r[2]))


# ---------------------------------------------------------------- ontology (classes and properties)
SCHEMA_COLORS = {"Place": "#1c7ed6", "OrganizationUnit": "#2f9e44", "Policy": "#e8590c", "Service": "#e8590c",
                 "UserGroup": "#7048e8", "ScreenMessage": "#e03131", "Operation": "#e03131", "Cause": "#e03131",
                 "ServiceChannel": "#e03131", "ExtractedEntity": "#868e96"}
PROP_COLORS = ["#005BAC", "#2E7D32", "#B26A00", "#B42318", "#5B3FB5", "#0E7490"]


def schema_graph(schema, show_isa=True, show_props=True):
    """The ontology as a graph: one node per class (size = curated instances after reasoning),
    grey arrows for is-a (subclass → superclass), coloured arrows for object properties (domain → range)."""
    nodes, edges = [], []
    for c in schema["classes"]:
        top = c["parent"] is None
        tip = (f"{c['id']}" + (f"  ⊑ {c['parent']}" if c["parent"] else "  (top class)")
               + (f"\nReused superclass: {c['ext']}" if c["ext"] else "")
               + f"\nCurated instances (after reasoning): {c['n']}"
               + (f"\n\n{c['comment']}" if c["comment"] else ""))
        nodes.append({"id": c["id"], "label": c["id"] + (f"\n{c['ext']}" if c["ext"] and top else ""),
                      "color": SCHEMA_COLORS.get(c["root"], OTHER_COLOR), "size": 10 + 3 * (c["n"] ** 0.5),
                      "type": c["root"], "tooltip": tip, "border": top})
        if show_isa and c["parent"]:
            edges.append({"from": c["id"], "to": c["parent"], "color": "#C5CED9", "width": 1, "arrows": "to",
                          "tooltip": f"{c['id']} is a {c['parent']} (rdfs:subClassOf)"})
    if show_props:
        for i, p in enumerate(schema["properties"]):
            col = PROP_COLORS[i % len(PROP_COLORS)]
            rng = p["range"] or "Place"
            for d in p["domain"] or ["ExtractedEntity"]:
                edges.append({"from": d, "to": rng, "label": p["id"], "color": col, "width": 2, "arrows": "to",
                              "tooltip": f"{p['id']}: {d} → {rng}" + (f"\n{', '.join(p['marks'])}" if p["marks"] else "")
                                         + f"\n{p['n']} edges in the KG after reasoning"})
    return nodes, edges


def schema_legend_html():
    groups = [("Place", "places"), ("OrganizationUnit", "organization units"), ("Policy", "service, policy"),
              ("UserGroup", "user groups"), ("ScreenMessage", "screen messages"), ("ExtractedEntity", "extracted (GraphRAG)")]
    chips = "".join(
        f'<span style="display:inline-block;margin:2px 12px 2px 0;font-size:13px">'
        f'<span style="display:inline-block;width:11px;height:11px;border-radius:50%;background:{SCHEMA_COLORS[g]};'
        f'margin-right:5px;vertical-align:-1px"></span>{html.escape(t)}</span>' for g, t in groups)
    return (f"<div>{chips}</div><div style='font-size:13px;margin-top:4px'>Grey arrow: is-a (subclass → superclass) · "
            "coloured arrow: object property (domain → range) · thick border: top class · node size: instances</div>")


# ---------------------------------------------------------------- SPARQL console
SPARQL_NS = {
    "cy": "http://example.org/campus-youbike/ontology#",
    "r": "http://example.org/campus-youbike/resource/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "owl": "http://www.w3.org/2002/07/owl#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "schema": "https://schema.org/",
    "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#",
    "prov": "http://www.w3.org/ns/prov#",
    "wd": "http://www.wikidata.org/entity/",
    "dbr": "http://dbpedia.org/resource/",
}


def sparql_graph(paths):
    """One rdflib graph from the given Turtle files, with the prefixes above and an English-label index."""
    from rdflib import Graph, Literal
    from rdflib.namespace import RDFS
    g = Graph()
    for p in paths:
        g.parse(p)
    for k, v in SPARQL_NS.items():
        g.bind(k, v, override=True, replace=True)
    labels = {}
    for s_, o in g.subject_objects(RDFS.label):
        if isinstance(o, Literal) and (o.language == "en" or s_ not in labels):
            labels[s_] = str(o)
    return {"graph": g, "labels": labels}


def run_sparql(kg, text, names=True, max_rows=1000):
    """Run a read-only SPARQL query (SELECT, ASK, CONSTRUCT, DESCRIBE); the prefixes above are
    declared already. Returns columns, rows (as text), the total count, the time, and the local
    names of the KG instances in the result (to draw them as a graph)."""
    import time
    from rdflib import URIRef
    import re
    g, labels = kg["graph"], kg["labels"]
    body = "\n".join(line for line in (text or "").splitlines() if not line.lstrip().startswith("#"))
    if re.search(r"\bSERVICE\s+(SILENT\s+)?[<?$]", body, re.I):
        raise ValueError("SERVICE (queries sent to other endpoints) is turned off in the app.")
    if re.match(r"\s*(INSERT|DELETE|LOAD|CLEAR|DROP|CREATE|ADD|MOVE|COPY)\b", re.sub(r"(?is)^(\s*PREFIX[^\n]*\n)*", "", body), re.I):
        raise ValueError("Updates are not allowed: the KG is read only here (SELECT, ASK, CONSTRUCT, DESCRIBE).")
    t0 = time.perf_counter()
    res = g.query(text, initNs=SPARQL_NS)
    if res.type == "ASK":
        return {"kind": "ask", "answer": bool(res.askAnswer), "seconds": time.perf_counter() - t0}
    if res.type in ("CONSTRUCT", "DESCRIBE"):
        raw, cols = [tuple(t) for t in res.graph], ["subject", "predicate", "object"]
    else:
        raw, cols = list(res), [str(v) for v in res.vars]
    seconds = time.perf_counter() - t0
    base = SPARQL_NS["r"]
    iris = set()

    def cell(v):
        if v is None:
            return ""
        if isinstance(v, URIRef):
            if str(v).startswith(base):
                iris.add(str(v)[len(base):])
            if names and v in labels:
                return labels[v]
            try:
                return g.namespace_manager.normalizeUri(v)
            except Exception:
                return str(v)
        return str(v)
    rows = [[cell(v) for v in r] for r in raw[:max_rows]]
    for r in raw[max_rows:]:   # still collect the instances for the graph
        for v in r:
            if isinstance(v, URIRef) and str(v).startswith(base):
                iris.add(str(v)[len(base):])
    return {"kind": "table", "columns": cols, "rows": rows, "total": len(raw), "seconds": seconds, "iris": iris}
