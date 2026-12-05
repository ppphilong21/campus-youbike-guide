"""Export the campus KG as nodes and edges for the app's graph view (kg/kg_view.json).

Reads kg/campus_kg.ttl (asserted data) and kg/campus_kg_full.ttl (after OWL 2 RL reasoning,
with the GraphRAG entities and their refersTo links). An edge is marked "inferred" when the
reasoner added it. hosts and shownIn are not exported: they are the inverses of housedIn and
shows, so they would draw every such edge twice.

Graph ML for the view: PageRank on the KG (undirected, curated instances, without locatedIn and
partOfSystem) sets the node size, and each place or unit keeps its nearest station, so the view can colour the station
catchments of docs/05_graph_ml.md.

Usage: python scripts/export_kg_view.py   (scripts/build_kg.py also runs it at the end)
"""
import json
import sys
from pathlib import Path

import networkx as nx
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS

ROOT = Path(__file__).resolve().parent.parent
KG = ROOT / "kg"
CY = Namespace("http://example.org/campus-youbike/ontology#")
R = "http://example.org/campus-youbike/resource/"

PROPS = ["housedIn", "nearestStation", "nearestGate", "landmarkNear", "locatedIn", "linksTo", "shows",
         "stationAt", "partOfSystem", "shownDuring", "possibleCause", "contactChannel", "refersTo"]
SYMMETRIC = {"linksTo"}
# (class, group shown in the legend), most specific first: a node takes the first group it belongs to
GROUPS = [("ExtractedEntity", "Extracted name (GraphRAG)"), ("YouBikeStation", "YouBike station"),
          ("Gate", "Gate"), ("VirtualPoint", "360° panorama"), ("Building", "Building"),
          ("AcademicUnit", "Academic unit"), ("AdministrativeUnit", "Administrative unit"),
          ("OrganizationUnit", "Administrative unit"), ("Facility", "Facility"), ("Landmark", "Landmark"),
          ("TransportStop", "Other place"), ("ScreenMessage", "Screen message"),
          ("Operation", "Message detail"), ("Cause", "Message detail"), ("ServiceChannel", "Message detail"),
          ("Service", "Service"), ("Place", "Other place")]
ATTRS = {"code": "Code", "mapNumber": "Map no.", "stationNo": "Station no.",
         "distanceToNearestStation": "To nearest station (m)", "distanceToNearestGate": "To nearest gate (m)",
         "extractedType": "Extracted as"}


def local(u):
    return str(u).rsplit("#", 1)[-1] if "#" in str(u) else str(u).rsplit("/", 1)[-1]


def label(g, s, lang="en"):
    for o in g.objects(s, RDFS.label):
        if isinstance(o, Literal) and o.language == lang:
            return str(o)
    return None


def schema(full, curated):
    """The ontology itself for the app's interactive class view: classes (with their parent, reused
    superclass and number of curated instances after reasoning) and object properties."""
    from rdflib.namespace import OWL
    onto = Graph().parse(ROOT / "ontology" / "campus_youbike.ttl")
    prefix = {"https://schema.org/": "schema:", "http://www.w3.org/ns/prov#": "prov:"}
    mine = lambda u: isinstance(u, URIRef) and str(u).startswith(str(CY))
    classes = sorted({c for c in onto.subjects(RDF.type, OWL.Class) if mine(c)}, key=local)
    parent = {c: next((p for p in onto.objects(c, RDFS.subClassOf) if mine(p)), None) for c in classes}

    def root(c):
        while parent.get(c) is not None:
            c = parent[c]
        return local(c)
    out_c = []
    for c in classes:
        ext = next((p for p in onto.objects(c, RDFS.subClassOf) if isinstance(p, URIRef) and not mine(p)), None)
        ext = next((v + local(ext) for k, v in prefix.items() if ext is not None and str(ext).startswith(k)), None)
        comment = str(onto.value(c, RDFS.comment) or "")
        n = sum(1 for s_ in full.subjects(RDF.type, c) if local(s_) in curated)
        out_c.append({"id": local(c), "parent": local(parent[c]) if parent[c] is not None else None,
                      "root": root(c), "ext": ext, "n": n, "comment": comment[:300]})
    out_p = []
    for p in sorted(onto.subjects(RDF.type, OWL.ObjectProperty), key=local):
        if not mine(p) or onto.value(p, OWL.inverseOf) is not None:
            continue
        dom, rng = onto.value(p, RDFS.domain), onto.value(p, RDFS.range)
        doms = [local(dom)] if mine(dom) else ([local(x) for x in onto.items(onto.value(dom, OWL.unionOf))]
                                               if dom is not None else [])
        marks = [m for m, t in (("transitive", OWL.TransitiveProperty), ("symmetric", OWL.SymmetricProperty))
                 if (p, RDF.type, t) in onto]
        if (p, OWL.propertyChainAxiom, None) in onto:
            marks.append("property chain")
        inv = next((local(x) for x in onto.subjects(OWL.inverseOf, p)), None)
        if inv:
            marks.append(f"inverse: {inv}")
        sup = next((local(x) for x in onto.objects(p, RDFS.subPropertyOf) if mine(x)), None)
        if sup:
            marks.append(f"subproperty of {sup}")
        out_p.append({"id": local(p), "domain": doms, "range": local(rng) if mine(rng) else None, "marks": marks,
                      # edges between our own instances (owl:sameAs copies to Wikidata/DBpedia IRIs not counted)
                      "n": sum(1 for a, b in full.subject_objects(p) if str(a).startswith(R) and str(b).startswith(R))})
    out_d = []
    for p in sorted(onto.subjects(RDF.type, OWL.DatatypeProperty), key=local):
        if not mine(p):
            continue
        dom, rng = onto.value(p, RDFS.domain), onto.value(p, RDFS.range)
        sup = next((x for x in onto.objects(p, RDFS.subPropertyOf)), None)
        out_d.append({"id": local(p), "domain": local(dom) if mine(dom) else "",
                      "range": ("xsd:" + local(rng)) if rng is not None else "",
                      "reuses": next((v + local(sup) for k, v in prefix.items() if sup is not None and str(sup).startswith(k)), ""),
                      "n": sum(1 for a, _ in full.subject_objects(p) if str(a).startswith(R))})
    return {"classes": out_c, "properties": out_p, "datatype": out_d}


def main():
    asserted = Graph().parse(KG / "campus_kg.ttl")
    full = Graph().parse(KG / "campus_kg_full.ttl")
    own = lambda u: isinstance(u, URIRef) and str(u).startswith(R)

    edges, seen = [], set()
    for p in PROPS:
        for s, o in full.subject_objects(CY[p]):
            if not (own(s) and own(o)) or s == o:
                continue
            key = (p,) + tuple(sorted((str(s), str(o)))) if p in SYMMETRIC else (p, str(s), str(o))
            if key in seen:
                continue
            seen.add(key)
            given = (s, CY[p], o) in asserted or (p in SYMMETRIC and (o, CY[p], s) in asserted)
            kind = "resolution" if p == "refersTo" else ("data" if given else "inferred")
            edges.append({"s": local(s), "p": p, "o": local(o), "kind": kind})

    ids = {e["s"] for e in edges} | {e["o"] for e in edges}
    curated = {local(s) for s in asserted.subjects(RDF.type, None) if own(s)}
    ids |= curated
    nodes = []
    for i in sorted(ids):
        s = URIRef(R + i)
        types = {local(t) for t in full.objects(s, RDF.type)}
        group = next((g for c, g in GROUPS if c in types), "Other")
        cls = sorted(local(t) for t in asserted.objects(s, RDF.type)) or sorted(
            t for t in types if t not in ("Thing", "ExtractedEntity", "Place", "Resource"))
        attrs = {}
        for prop, name in ATTRS.items():
            v = full.value(s, CY[prop])
            if v is not None:
                attrs[name] = str(v)
        station = full.value(s, CY.nearestStation)
        nodes.append({"id": i, "label": label(full, s) or label(full, s, None) or i, "zh": label(full, s, "zh") or "",
                      "group": group, "cls": cls[0] if cls else group, "attrs": attrs,
                      "station": local(station) if station is not None and own(station) else
                      (i if group == "YouBike station" else None)})

    # PageRank on the curated part (undirected), for the node size. locatedIn and partOfSystem are
    # left out: every place is in the district and every station in the system, so those two
    # nodes would take most of the rank and say nothing about how places and stations connect.
    g = nx.Graph()
    g.add_nodes_from(curated)
    g.add_edges_from((e["s"], e["o"]) for e in edges
                     if e["kind"] != "resolution" and e["p"] not in ("locatedIn", "partOfSystem"))
    pr = nx.pagerank(g, alpha=0.85)
    for n in nodes:
        n["pagerank"] = round(pr.get(n["id"], 0.0), 5)

    station_names = {n["id"]: n["label"] for n in nodes if n["group"] == "YouBike station"}
    out = {"nodes": nodes, "edges": edges, "stations": station_names, "schema": schema(full, curated),
           "counts": {"nodes": len(nodes), "edges": len(edges),
                      "inferred_edges": sum(e["kind"] == "inferred" for e in edges),
                      "resolution_edges": sum(e["kind"] == "resolution" for e in edges)}}
    (KG / "kg_view.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"kg_view.json: {len(nodes)} nodes, {len(edges)} edges "
          f"({out['counts']['inferred_edges']} inferred, {out['counts']['resolution_edges']} entity-resolution links)")


if __name__ == "__main__":
    sys.exit(main())
