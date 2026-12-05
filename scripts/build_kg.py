"""Build the campus knowledge graph (RDF) that follows the ontology, reason over it and check it.

Pipeline (each stage prints what it did):
  1. Curated KG: instances from the data files, typed with ontology classes
     (buildings.csv, campus_units.csv, stations_campus.csv, walkway_nodes/edges.csv,
     screen_messages.csv) plus relations computed from coordinates (nearest station, nearest gate).
  2. Reasoning (OWL 2 RL, owlrl): subclass types, inverse, symmetric and transitive properties,
     and the property chain housedIn o nearestStation -> nearestStation.
  3. SHACL validation of the curated KG (closed-world checks: one station number per station,
     one building per unit, every panorama linked, ...), plus a deliberately broken copy to show
     that the shapes catch a reversed edge.
  4. Extracted KG: the 348 entities and 453 relationships found by GraphRAG (LLM extraction
     guided by the ontology's entity types), typed with the ontology class of their type.
  5. Entity resolution: each extracted entity is linked by cy:refersTo (a sub-property of
     skos:exactMatch, used instead of owl:sameAs so that noisy extracted nodes are not merged into
     the curated instances) to the curated instance it names (normalised names, aliases, codes, Chinese names; fuzzy match as a fallback),
     only inside a compatible class family. Extracted entities that name the same instance are
     duplicates; a type that the ontology says is disjoint with the instance's class is a conflict.

Outputs in kg/:
  campus_kg.ttl              curated instances (asserted)
  campus_kg_full.ttl         curated + extracted + refersTo links, after reasoning
  entity_resolution.csv      one row per extracted entity
  kg_stats.json              counts used in the docs
  shacl_report.txt           SHACL results

Usage:  python scripts/build_kg.py      (needs rdflib, owlrl, pyshacl, pandas, pyarrow)
"""
import csv
import difflib
import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import owlrl
import pandas as pd
from pyshacl import validate
from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import OWL, RDF, RDFS, SKOS, XSD, DCTERMS

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "kg"
GRAPH_OUT = ROOT / "graphrag" / "output"

CY = Namespace("http://example.org/campus-youbike/ontology#")
R = Namespace("http://example.org/campus-youbike/resource/")
GEO = Namespace("http://www.w3.org/2003/01/geo/wgs84_pos#")
DBR = Namespace("http://dbpedia.org/resource/")
WD = Namespace("http://www.wikidata.org/entity/")
DOT_FAQ = URIRef("https://dot.gov.taipei/News_Content.aspx?n=8AF5CCCCF7B8610A&s=5E6FB6D19BA53254")

CATEGORY_CLASS = {
    "academic": CY.AcademicBuilding, "administration": CY.AdministrationBuilding, "research": CY.ResearchBuilding,
    "public": CY.PublicBuilding, "dormitory": CY.Dormitory, "gate": CY.Gate, "sports": CY.SportsFacility,
    "parking": CY.ParkingFacility, "dining": CY.DiningFacility, "security": CY.SecurityPost,
    "service": CY.ServiceFacility, "neighbour": CY.NeighbourPlace,
}
TRANSPORT_CLASS = {"shuttle_huaxia": CY.BusStop, "shuttle_3u": CY.BusStop, "go_station": CY.ServiceFacility}
UNIT_CLASS = {
    "college": CY.College, "department": CY.Department, "graduate_institute": CY.GraduateInstitute,
    "program": CY.Program, "office": CY.Office, "center": CY.Center, "association": CY.Association,
}
# GraphRAG entity types (settings.yaml entity_types, plus the stray types the 4B model invented)
EXTRACTED_CLASS = {
    "YOUBIKE_STATION": CY.YouBikeStation, "YOBIKE_STATION": CY.YouBikeStation, "BUS_STOP": CY.BusStop,
    "PARKING": CY.ParkingFacility, "BUILDING": CY.Building, "DORMITORY": CY.Dormitory, "LANDMARK": CY.Landmark,
    "GATE": CY.Gate, "ROAD": CY.Road, "DISTRICT": CY.District, "FACILITY": CY.Facility,
    "SECURITY_POST": CY.SecurityPost, "DEPARTMENT": CY.Department, "PROGRAM": CY.Program, "OFFICE": CY.Office,
    "SERVICE": CY.Service, "BICYCLE": CY.Service, "RULE": CY.Rule, "LIMIT": CY.Rule, "FEE": CY.Fee, "FEES": CY.Fee,
    "PAYMENT_METHOD": CY.PaymentMethod, "USER_GROUP": CY.UserGroup,
}
# entity resolution only links inside a family: a station is never matched to a building, ...
FAMILY = {
    "YOUBIKE_STATION": "station", "YOBIKE_STATION": "station", "DEPARTMENT": "unit", "OFFICE": "unit",
    "PROGRAM": "unit", "DISTRICT": "district", "SERVICE": "service",
}
for _t in ("BUS_STOP", "PARKING", "BUILDING", "DORMITORY", "LANDMARK", "GATE", "FACILITY", "SECURITY_POST", "ROAD"):
    FAMILY[_t] = "place"
# families searched for each family, in order: a "facility" in the text is often a centre or
# institute (an organization unit), so places and units are searched for each other. A match in
# the second family is kept and reported as a type conflict (Place and OrganizationUnit are disjoint).
SEARCH = {"place": ["place", "unit"], "unit": ["unit", "place"], "station": ["station"],
          "district": ["district"], "service": ["service"]}
FUZZY_MIN_LEN, FUZZY_MIN_RATIO = 12, 0.9
OPERATIONS = {"rental": ("Rental", "租車"), "return": ("Return", "還車"), "temporary_parking": ("Temporary parking", "臨時停車")}
CAUSES = {"low_battery": "Low battery", "communication_fault": "Communication fault", "card_read_failure": "Card not read",
          "insufficient_balance": "Balance too low", "abnormal_card_record": "Abnormal card record",
          "not_pulled_in_time": "Bike not pulled out within 30 seconds", "no_return_record": "No return record for the last rental",
          "re_rent_same_station": "Renting again at the same station", "card_not_registered": "Card not registered",
          "unpaid_previous_fee": "Unpaid earlier fee", "different_card": "A different card used to return",
          "different_phone_or_bike": "A different phone or the wrong bike", "different_card_or_bike": "A different card or the wrong bike"}


def read(name):
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def haversine(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def slug(text):
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower()


def norm(text):
    """Key for matching names: lower case, no YouBike prefix, no 'station', no punctuation or spaces."""
    t = unicodedata.normalize("NFKC", str(text)).casefold().replace("_", " ").replace('"', "")
    t = re.sub(r"^youbike ?2\.0 ?", "", t)
    t = re.sub(r"\bstation$", "", t.strip())
    return re.sub(r"[\W_]+", "", t)


def short_station(name):
    return re.sub(r"^YouBike2\.0_", "", name).strip()


# ------------------------------------------------------------------ 1. curated KG

def curated():
    g = Graph()
    for p, ns in (("cy", CY), ("r", R), ("geo", GEO), ("skos", SKOS), ("owl", OWL), ("dbr", DBR), ("wd", WD),
                  ("dcterms", DCTERMS)):
        g.bind(p, ns, override=True, replace=True)
    index = defaultdict(list)       # (family, normalised name) -> instances, for entity resolution

    def label(s, en=None, zh=None, alt=()):
        if en:
            g.add((s, RDFS.label, Literal(en, lang="en")))
        if zh:
            g.add((s, RDFS.label, Literal(zh, lang="zh")))
        for a in alt:
            if a and a not in (en, zh):
                g.add((s, SKOS.altLabel, Literal(a)))

    def key(family, s, *names):
        for n in names:
            k = norm(n) if n else ""
            if len(k) >= 2 and s not in index[(family, k)]:
                index[(family, k)].append(s)

    def coords(s, lat, lng):
        g.add((s, GEO.lat, Literal(f"{float(lat):.6f}", datatype=XSD.decimal)))
        g.add((s, GEO.long, Literal(f"{float(lng):.6f}", datatype=XSD.decimal)))

    # campus, districts, the YouBike system
    campus, daan, ntu_dist, youbike = R.NTUST, R.Daan_District, R.NTU_Dist, R.YouBike_Taipei
    g.add((campus, RDF.type, CY.Campus))
    label(campus, "National Taiwan University of Science and Technology", "國立臺灣科技大學", ("NTUST", "Taiwan Tech"))
    g.add((campus, OWL.sameAs, DBR["National_Taiwan_University_of_Science_and_Technology"]))
    g.add((campus, CY.locatedIn, daan))
    g.add((daan, RDF.type, CY.District))
    label(daan, "Daan District", "大安區", ("Daan Dist.",))
    g.add((daan, OWL.sameAs, WD.Q252951))
    g.add((daan, OWL.sameAs, DBR["Daan_District,_Taipei"]))
    g.add((ntu_dist, RDF.type, CY.District))
    label(ntu_dist, "NTU Dist (YouBike service area on the NTU campus)", None, ("NTU Dist", "NTU campus"))
    g.add((youbike, RDF.type, CY.Service))
    label(youbike, "YouBike 2.0 (Taipei)", "YouBike 2.0 微笑單車", ("YouBike", "YouBike 2.0", "YouBike service"))
    g.add((youbike, OWL.sameAs, DBR.YouBike))
    key("district", daan, "Daan District", "Daan Dist.", "大安區")
    key("district", ntu_dist, "NTU Dist", "NTU campus")
    key("service", youbike, "YouBike", "YouBike 2.0", "YouBike service", "YouBike_2_0")

    # places
    places = {}
    for b in read("buildings.csv"):
        s = R[b["id"]]
        cls = TRANSPORT_CLASS.get(b["id"]) or CATEGORY_CLASS.get(b["category"], CY.Place)
        g.add((s, RDF.type, cls))
        aliases = [a for a in b["aliases"].split("|") if a]
        label(s, b["name"], b["name_zh"], aliases)
        if b["code"]:
            g.add((s, CY.code, Literal(b["code"])))
        if b["map_no"]:
            g.add((s, CY.mapNumber, Literal(int(b["map_no"]))))
        if b["lat"]:
            coords(s, b["lat"], b["lng"])
        if b["description"]:
            g.add((s, RDFS.comment, Literal(b["description"], lang="en")))
        if b["category"] != "neighbour":
            g.add((s, CY.locatedIn, campus))
        key("place", s, b["name"], b["name_zh"], *aliases, *( [b["code"] + " building"] if b["code"] else []))
        places[b["id"]] = (s, b)

    # stations
    stations = {}
    for st in read("stations_campus.csv"):
        s = R["station_" + st["sno"]]
        g.add((s, RDF.type, CY.YouBikeStation))
        en, zh = short_station(st["snaen"]), short_station(st["sna"])
        label(s, en, zh)
        g.add((s, CY.stationNo, Literal(st["sno"])))
        g.add((s, CY.address, Literal(st["aren"], lang="en")))
        coords(s, st["lat"], st["lng"])
        g.add((s, CY.locatedIn, daan if st["sareaen"].startswith("Daan") else ntu_dist))
        g.add((s, CY.partOfSystem, youbike))
        near = next((p for p, b in places.values() if b["name"] == st["nearest_place"]), None)
        if near is not None:
            g.add((s, CY.landmarkNear, near))
        key("station", s, en, zh, st["snaen"], st["sno"])
        stations[st["sno"]] = (s, (float(st["lat"]), float(st["lng"])))
    for m in read("map_youbike_markers.csv"):   # OpenStreetMap node of a station, where known
        osm = re.search(r"OpenStreetMap node (\d+)", m.get("coord_source", ""))
        if osm and m.get("sno") in stations:
            g.add((stations[m["sno"]][0], RDFS.seeAlso, URIRef(f"https://www.openstreetmap.org/node/{osm.group(1)}")))

    # nearest station and nearest gate, computed from coordinates
    gates = [(s, (float(b["lat"]), float(b["lng"]))) for s, b in places.values() if b["category"] == "gate" and b["lat"]]
    for pid, (s, b) in places.items():
        if not b["lat"] or b["category"] == "neighbour":
            continue
        pt = (float(b["lat"]), float(b["lng"]))
        st, d = min(((st, haversine(pt, ll)) for st, ll in stations.values()), key=lambda x: x[1])
        g.add((s, CY.nearestStation, st))
        g.add((s, CY.distanceToNearestStation, Literal(round(d))))
        if b["category"] != "gate":
            gt, dg = min(((gt, haversine(pt, ll)) for gt, ll in gates), key=lambda x: x[1])
            g.add((s, CY.nearestGate, gt))
            g.add((s, CY.distanceToNearestGate, Literal(round(dg))))

    # organization units (rooms are places located in a building, not units)
    for u in read("campus_units.csv"):
        s = R["unit_" + slug(u["unit_en"])]
        building = places[u["building_id"]][0]
        aliases = [a for a in u.get("aliases", "").split("|") if a]
        if u["unit_type"] == "facility":
            g.add((s, RDF.type, CY.Room))
            g.add((s, CY.locatedIn, building))
            key("place", s, u["unit_en"], u["unit_zh"], *aliases)
        else:
            g.add((s, RDF.type, UNIT_CLASS[u["unit_type"]]))
            g.add((s, CY.housedIn, building))
            key("unit", s, u["unit_en"], u["unit_zh"], *aliases)
        label(s, u["unit_en"], u["unit_zh"], aliases)

    # the virtual tour: panoramas, hotspot links, what each panorama shows
    for n in read("walkway_nodes.csv"):
        s = R[n["id"]]
        g.add((s, RDF.type, CY.VirtualPoint))
        label(s, f'{n["id"]} {n["name"]}')
        g.add((s, RDFS.comment, Literal(n["where"], lang="en")))
        coords(s, n["lat"], n["lng"])
        if n["tour_url"]:
            g.add((s, CY.tourUrl, Literal(n["tour_url"], datatype=XSD.anyURI)))
        for pid in filter(None, n["shows"].split("|")):
            g.add((s, CY.shows, R[pid]))
        if n["sno"]:
            g.add((s, CY.stationAt, stations[n["sno"]][0]))
    for e in read("walkway_edges.csv"):
        g.add((R[e["from"]], CY.linksTo, R[e["to"]]))     # stored one way; symmetry adds the other

    # YouBike screen messages (policy knowledge from the Taipei Department of Transportation)
    for op, (en, zh) in OPERATIONS.items():
        g.add((R["op_" + op], RDF.type, CY.Operation))
        label(R["op_" + op], en, zh)
    for c, en in CAUSES.items():
        g.add((R["cause_" + c], RDF.type, CY.Cause))
        label(R["cause_" + c], en)
    cs = R.customer_service_taipei
    g.add((cs, RDF.type, CY.ServiceChannel))
    label(cs, "YouBike customer service (Taipei)")
    g.add((cs, CY.phone, Literal("1999 ext. 5855")))
    g.add((cs, CY.phone, Literal("02-8978-8822")))
    for m in read("screen_messages.csv"):
        s = R["msg_" + m["id"]]
        g.add((s, RDF.type, CY.ScreenMessage))
        label(s, m["message_en"], m["message_zh"])
        g.add((s, CY.meaning, Literal(m["meaning"], lang="en")))
        if m["what_to_do"]:
            g.add((s, CY.whatToDo, Literal(m["what_to_do"], lang="en")))
        for op in m["operation"].split("|"):
            g.add((s, CY.shownDuring, R["op_" + op]))
        for c in filter(None, m["causes"].split("|")):
            g.add((s, CY.possibleCause, R["cause_" + c]))
        if m["contact"] == "yes":
            g.add((s, CY.contactChannel, cs))
        g.add((s, DCTERMS.source, DOT_FAQ))
    return g, index


# ------------------------------------------------------------------ 2. reasoning

def reason(data, onto):
    g = Graph()
    for p, ns in data.namespaces():          # keep the readable prefixes (cy:, r:, geo:, ...)
        g.bind(p, ns, override=True, replace=True)
    for t in onto:
        g.add(t)
    for t in data:
        g.add(t)
    before = len(g)
    owlrl.DeductiveClosure(owlrl.OWLRL_Semantics, axiomatic_triples=False, datatype_axioms=False).expand(g)
    return g, len(g) - before


def data_part(g):
    """Triples about resources (drops ontology axioms and owlrl's bookkeeping about classes)."""
    out = Graph()
    for p, ns in g.namespaces():
        out.bind(p, ns, override=True, replace=True)
    for s, p, o in g:
        if isinstance(s, URIRef) and str(s).startswith(str(R)):
            if isinstance(o, Literal) or isinstance(o, URIRef):
                out.add((s, p, o))
    return out


# ------------------------------------------------------------------ 4-5. extraction and entity resolution

def extracted(g, index):
    ents = pd.read_parquet(GRAPH_OUT / "entities.parquet")
    rels = pd.read_parquet(GRAPH_OUT / "relationships.parquet")
    keys_by_family = defaultdict(dict)
    for (family, k), insts in index.items():
        keys_by_family[family][k] = insts
    rows, by_title = [], {}
    for e in ents.itertuples():
        s = R[f"ext_{e.human_readable_id}"]
        by_title[e.title] = s
        g.add((s, RDF.type, CY.ExtractedEntity))
        cls = EXTRACTED_CLASS.get(e.type)
        if cls is not None:
            g.add((s, RDF.type, cls))
        g.add((s, RDFS.label, Literal(e.title)))
        g.add((s, CY.extractedType, Literal(e.type)))
        g.add((s, CY.degree, Literal(int(e.degree))))
        family = FAMILY.get(e.type)
        match, rule, score, found_in = None, "", "", ""
        k = norm(e.title)
        for fam in SEARCH.get(family, []):
            hits = keys_by_family[fam].get(k, [])
            if len(hits) == 1:
                match, rule, score, found_in = hits[0], "exact name, alias, code or Chinese name", 1.0, fam
            elif len(hits) > 1:
                rule = "ambiguous: " + " / ".join(str(h).rsplit("/", 1)[-1] for h in hits)
            elif len(k) >= FUZZY_MIN_LEN:
                best = max(((difflib.SequenceMatcher(None, k, c).ratio(), c) for c in keys_by_family[fam]),
                           default=(0, None))
                if best[0] >= FUZZY_MIN_RATIO and len(keys_by_family[fam][best[1]]) == 1:
                    match, rule, score, found_in = keys_by_family[fam][best[1]][0], "fuzzy name", round(best[0], 2), fam
            if match is not None or rule:
                break
        if match is not None:
            g.add((s, CY.refersTo, match))
        rows.append({"extracted_id": e.human_readable_id, "title": e.title, "type": e.type,
                     "ontology_class": str(cls).rsplit("#", 1)[-1] if cls is not None else "",
                     "degree": int(e.degree), "matched": str(match).rsplit("/", 1)[-1] if match else "",
                     "family": family or "", "matched_in": found_in, "rule": rule, "score": score})
    n_rel = 0
    for r in rels.itertuples():
        if r.source in by_title and r.target in by_title:
            g.add((by_title[r.source], CY.relatedTo, by_title[r.target]))
            n_rel += 1
    return rows, n_rel


DISJOINT_GROUPS = [
    [CY.Place, CY.OrganizationUnit, CY.Service, CY.Policy, CY.ScreenMessage, CY.Operation, CY.Cause,
     CY.ServiceChannel, CY.UserGroup],
    [CY.Building, CY.Gate, CY.YouBikeStation, CY.BusStop, CY.VirtualPoint, CY.Road, CY.District, CY.Campus],
]


def conflicts(rows, cur_inf):
    """Matched extracted entities whose extraction type is disjoint with the matched instance's class.

    The check uses the inferred types of the curated instance (so Dormitory counts as Building) and
    the superclasses of the extracted class, against the two AllDisjointClasses axioms."""
    sup = {}
    def supers(c):
        if c not in sup:
            out, todo = {c}, [c]
            while todo:
                x = todo.pop()
                for y in ONTO.objects(x, RDFS.subClassOf):
                    if isinstance(y, URIRef) and y not in out:
                        out.add(y)
                        todo.append(y)
            sup[c] = out
        return sup[c]
    out = []
    for r in rows:
        if not r["matched"] or not r["ontology_class"]:
            continue
        ext = supers(CY[r["ontology_class"]])
        inst = set().union(*(supers(t) for t in cur_inf.objects(R[r["matched"]], RDF.type) if isinstance(t, URIRef)))
        for group in DISJOINT_GROUPS:
            a = [c for c in group if c in ext]
            b = [c for c in group if c in inst]
            if a and b and a[0] != b[0]:
                out.append({"title": r["title"], "extracted_type": r["type"], "matched": r["matched"],
                            "classes": f'{str(a[0]).rsplit("#", 1)[-1]} vs {str(b[0]).rsplit("#", 1)[-1]}'})
                break
    return out


ONTO = Graph()


# ------------------------------------------------------------------ main

def main():
    OUT.mkdir(exist_ok=True)
    onto = ONTO.parse(ROOT / "ontology" / "campus_youbike.ttl")
    shapes = Graph().parse(ROOT / "ontology" / "shapes.ttl")
    stats = {"ontology": {
        "classes": len(set(onto.subjects(RDF.type, OWL.Class)) - {x for x in onto.subjects(RDF.type, OWL.Class) if not isinstance(x, URIRef)}),
        "object_properties": len(set(onto.subjects(RDF.type, OWL.ObjectProperty))),
        "datatype_properties": len([p for p in set(onto.subjects(RDF.type, OWL.DatatypeProperty)) if str(p).startswith(str(CY))]),
        "axioms": len(onto)}}

    # 1. curated
    cur, index = curated()
    cur.serialize(OUT / "campus_kg.ttl", format="turtle")
    stats["curated"] = {"triples": len(cur), "instances": len(set(cur.subjects(RDF.type, None))),
                        "by_class": Counter(str(o).rsplit("#", 1)[-1] for o in cur.objects(None, RDF.type)).most_common()}
    print(f"1. curated KG: {len(cur)} triples, {stats['curated']['instances']} instances")

    # 2. reasoning
    cur_inf, added = reason(cur, onto)
    stats["curated"]["inferred_triples"] = added
    def own(g, p):
        return {(a, b) for a, _, b in g.triples((None, p, None))
                if str(a).startswith(str(R)) and str(b).startswith(str(R))}

    def own_types(g):
        return {(a, b) for a, _, b in g.triples((None, RDF.type, None))
                if str(a).startswith(str(R)) and str(b).startswith(str(CY))}
    examples = {
        "linksTo (symmetric), new": len(own(cur_inf, CY.linksTo) - own(cur, CY.linksTo)),
        "hosts (inverse of housedIn)": len(own(cur_inf, CY.hosts)),
        "shownIn (inverse of shows)": len(own(cur_inf, CY.shownIn)),
        "nearestStation of units (property chain)": len([a for a, b in own(cur_inf, CY.nearestStation)
                                                          if (a, RDF.type, CY.OrganizationUnit) in cur_inf]),
        "locatedIn (transitive), new": len(own(cur_inf, CY.locatedIn) - own(cur, CY.locatedIn)),
        "shows (from stationAt subproperty), new": len(own(cur_inf, CY.shows) - own(cur, CY.shows)),
        "rdf:type from the class hierarchy, new": len(own_types(cur_inf) - own_types(cur)),
    }
    stats["curated"]["inferred_examples"] = examples
    print(f"2. OWL 2 RL reasoning added {added} triples:", examples)

    # 3. SHACL on the curated KG, then on a copy with a reversed edge
    conforms, _, text = validate(data_part(cur_inf), shacl_graph=shapes, ont_graph=onto, inference="none")
    broken = data_part(cur_inf)
    unit = R["unit_department_of_mechanical_engineering"]
    broken.remove((unit, CY.housedIn, None))
    broken.add((R.e1, CY.housedIn, unit))              # the edge written the wrong way round
    b_conforms, _, b_text = validate(broken, shacl_graph=shapes, ont_graph=onto, inference="none")
    (OUT / "shacl_report.txt").write_text(
        "Curated KG\n==========\n" + text + "\n\nCopy with a reversed housedIn edge\n=================================\n" + b_text,
        encoding="utf-8")
    stats["shacl"] = {"curated_conforms": conforms, "reversed_edge_conforms": b_conforms,
                      "reversed_edge_violations": b_text.count("Constraint Violation")}
    print(f"3. SHACL: curated conforms={conforms}; reversed-edge copy conforms={b_conforms} "
          f"({stats['shacl']['reversed_edge_violations']} violations)")

    # 4-5. extracted entities + entity resolution, then reasoning over everything
    full = Graph()
    for p, ns in cur.namespaces():
        full.bind(p, ns, override=True, replace=True)
    for t in cur:
        full.add(t)
    rows, n_rel = extracted(full, index)
    with open(OUT / "entity_resolution.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    full_inf, added_full = reason(full, onto)
    data_part(full_inf).serialize(OUT / "campus_kg_full.ttl", format="turtle")
    matched = [r for r in rows if r["matched"]]
    per_inst = Counter(r["matched"] for r in matched)
    dups = {k: [r["title"] for r in matched if r["matched"] == k] for k, n in per_inst.items() if n > 1}
    merged = sum(n - 1 for n in per_inst.values())
    in_family = [r for r in rows if FAMILY.get(r["type"]) in ("place", "station", "unit", "district")]
    conf = conflicts(rows, cur_inf)
    stats["extracted"] = {
        "entities": len(rows), "relationships": n_rel,
        "typed_with_ontology_class": sum(1 for r in rows if r["ontology_class"]),
        "matched": len(matched), "matched_exact": sum(1 for r in matched if r["score"] == 1.0),
        "matched_fuzzy": sum(1 for r in matched if r["score"] != 1.0),
        "ambiguous": sum(1 for r in rows if r["rule"].startswith("ambiguous")),
        "place_station_unit_district_entities": len(in_family),
        "place_station_unit_district_matched": sum(1 for r in in_family if r["matched"]),
        "matched_by_type": Counter(r["type"] for r in matched).most_common(),
        "curated_instances_with_duplicates": len(dups), "extracted_entities_merged": merged, "duplicates": dups,
        "matched_in_other_family": [(r["title"], r["type"], r["matched"]) for r in matched if r["matched_in"] != r["family"]],
        "type_conflicts": conf, "inferred_triples": added_full, "triples_after_reasoning": len(data_part(full_inf)),
    }
    print(f"4. extracted: {len(rows)} entities, {n_rel} relationships")
    print(f"5. entity resolution: {len(matched)} linked ({stats['extracted']['matched_exact']} exact, "
          f"{stats['extracted']['matched_fuzzy']} fuzzy), {stats['extracted']['ambiguous']} ambiguous; "
          f"{len(dups)} curated instances named by 2+ extracted entities; {len(conf)} type conflicts")
    (OUT / "kg_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=1, default=str), encoding="utf-8")

    import export_kg_view          # nodes and edges for the app's Campus KG view (kg/kg_view.json)
    print("6. ", end="")
    export_kg_view.main()


if __name__ == "__main__":
    sys.exit(main())
