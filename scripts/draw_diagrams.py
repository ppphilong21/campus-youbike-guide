"""Draw the ontology diagram (from ontology/campus_youbike.ttl) and the system architecture.

Needs Graphviz (`dot`) on the PATH.  Writes docs/img/ontology_hierarchy, ontology_relations and
architecture (.png, .svg, .dot); scripts/make_drawio.py turns them into editable draw.io files.
Usage:  python scripts/draw_diagrams.py
"""
import subprocess
import sys
from pathlib import Path

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, RDFS

ROOT = Path(__file__).resolve().parent.parent
IMG = ROOT / "docs" / "img"
CY = "http://example.org/campus-youbike/ontology#"
DOT = "dot"

FILL = {"Place": "#E8F1FB", "OrganizationUnit": "#EAF6EC", "Policy": "#FFF1DC", "Service": "#FFF1DC",
        "ScreenMessage": "#FDEBEC", "Operation": "#FDEBEC", "Cause": "#FDEBEC", "ServiceChannel": "#FDEBEC",
        "UserGroup": "#F1EEFB", "ExtractedEntity": "#F4F6F9"}
STROKE = {"Place": "#005BAC", "OrganizationUnit": "#2E7D32", "Policy": "#B26A00", "Service": "#B26A00",
          "ScreenMessage": "#B42318", "Operation": "#B42318", "Cause": "#B42318", "ServiceChannel": "#B42318",
          "UserGroup": "#5B3FB5", "ExtractedEntity": "#5B6B80"}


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


def local(u):
    return str(u).split("#")[-1] if "#" in str(u) else str(u).rsplit("/", 1)[-1]


def run_dot(src, name):
    (IMG / f"{name}.dot").write_text(src, encoding="utf-8")
    for fmt in ("png", "svg"):
        args = [DOT, f"-T{fmt}", "-o", str(IMG / f"{name}.{fmt}"), str(IMG / f"{name}.dot")]
        if fmt == "png":
            args.insert(1, "-Gdpi=170")
        subprocess.run(args, check=True)


def ontology():
    """Two pictures: the is-a hierarchy, and the object properties between the main classes."""
    g = Graph().parse(ROOT / "ontology" / "campus_youbike.ttl")
    classes = sorted({c for c in g.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef) and str(c).startswith(CY)}, key=local)
    parent = {}
    for c in classes:
        for p in g.objects(c, RDFS.subClassOf):
            if isinstance(p, URIRef) and str(p).startswith(CY):
                parent[c] = p

    def root(c):
        while c in parent:
            c = parent[c]
        return local(c)
    prefix = {"https://schema.org/": "schema:", "http://www.w3.org/ns/prov#": "prov:"}
    align = {}
    for c in classes:
        ext = [p for p in g.objects(c, RDFS.subClassOf) if isinstance(p, URIRef) and not str(p).startswith(CY)]
        if ext:
            ns = next((k for k in prefix if str(ext[0]).startswith(k)), "")
            align[c] = prefix.get(ns, "") + local(ext[0])

    def node(c, extra=""):
        r = root(c)
        sub = f'<br/><font point-size="8" color="#5B6B80">{align[c]}</font>' if c in align else ""
        top = c not in parent
        return (f'"{local(c)}" [label=<{"<b>" if top else ""}{local(c)}{"</b>" if top else ""}{sub}>, '
                f'fillcolor="{FILL.get(r, "#FFFFFF")}", color="{STROKE.get(r, "#5B6B80")}"{", penwidth=2" if top else ""}{extra}];')
    head = ['graph [rankdir=RL, nodesep=0.12, ranksep=0.5, fontname="Helvetica", labelloc=t, fontsize=18, pad=0.3, {label}];',
            'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, margin="0.12,0.05"];',
            'edge [fontname="Helvetica", fontsize=10];']

    # 1. hierarchy (children on the left, the top classes on the right)
    lines = ['digraph H {'] + [h.replace("{label}", 'label=<<b>Class hierarchy</b> (is-a), 45 classes; grey text: reused superclass (schema.org, PROV-O)>') for h in head]
    lines += [node(c) for c in classes]
    lines += [f'"{local(c)}" -> "{local(p)}" [arrowhead=empty, color="#9AA7B8", penwidth=1.2];' for c, p in parent.items()]
    run_dot("\n".join(lines + ["}"]), "ontology_hierarchy")

    # 2. relations between the main classes
    colours = ["#005BAC", "#2E7D32", "#B26A00", "#B42318", "#5B3FB5", "#0E7490"]
    edges, used = [], set()
    for i, prop in enumerate(sorted(set(g.subjects(RDF.type, OWL.ObjectProperty)), key=local)):
        if not str(prop).startswith(CY) or g.value(prop, OWL.inverseOf) is not None:
            continue
        dom, rng = g.value(prop, RDFS.domain), g.value(prop, RDFS.range)
        if dom is not None and not isinstance(dom, URIRef):
            dom = URIRef(CY + "Place")      # union domain (Place or OrganizationUnit), drawn from Place
        if local(prop) == "refersTo":
            rng = URIRef(CY + "Place")
        if dom is None or rng is None:
            continue
        marks = []
        if (prop, RDF.type, OWL.TransitiveProperty) in g:
            marks.append("transitive")
        if (prop, RDF.type, OWL.SymmetricProperty) in g:
            marks.append("symmetric")
        if (prop, OWL.propertyChainAxiom, None) in g:
            marks.append("chain: housedIn o nearestStation")
        inv = next((local(x) for x in g.subjects(OWL.inverseOf, prop)), None)
        if inv:
            marks.append(f"inverse {inv}")
        label = local(prop) + ("\\n(" + ", ".join(marks) + ")" if marks else "")
        col = colours[len(edges) % len(colours)]
        edges.append(f'"{local(dom)}" -> "{local(rng)}" [label="{label}", color="{col}", fontcolor="{col}", penwidth=1.6];')
        used |= {dom, rng}
    used |= {URIRef(CY + x) for x in ("Building", "Gate", "YouBikeStation", "VirtualPoint")}
    lines = ['digraph R {'] + [h.replace("rankdir=RL", "rankdir=LR").replace("{label}", 'label=<<b>Object properties</b> between the main classes (domain → range)>') for h in head]
    lines += [node(c) for c in classes if c in used]
    # is-a links of the shown subclasses to Place, so the picture says where they sit
    lines += [f'"{local(c)}" -> "Place" [arrowhead=empty, color="#C5CED9", style=dashed];'
              for c in used if c in parent and local(parent[c]) == "Place" or (c in parent and local(c) == "YouBikeStation")]
    lines += edges
    run_dot("\n".join(lines + ["}"]), "ontology_relations")


ARCH = r'''digraph A {
graph [rankdir=LR, fontname="Helvetica", nodesep=0.35, ranksep=0.6, pad=0.3,
       label=<<b>Campus YouBike Guide: data → ontology-guided extraction → knowledge graph → GraphRAG → app</b>>, labelloc=t, fontsize=18];
node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, fillcolor="#FFFFFF", color="#9AA7B8", margin="0.15,0.08"];
edge [color="#7F8EA3", fontname="Helvetica", fontsize=9, fontcolor="#5B6B80"];
subgraph cluster_data { label=<<b>1. Data</b>>; color="#D5DEEA"; style=rounded; fontname="Helvetica";
  csv [label=<Curated tables<br/><font point-size="9">61 places (georeferenced campus map), 79 units,<br/>17 stations, 13 panoramas + 12 links, 13 screen messages</font>>];
  text [label=<Text corpus<br/><font point-size="9">47 indexed files: buildings, gates, station profiles,<br/>YouBike FAQs (+1 policy file read directly)</font>>];
  api [label=<YouBike live API<br/><font point-size="9">bikes, free docks, in service; snapshots every 15 min</font>>];
  tour [label=<iStaging Tour A<br/><font point-size="9">13 panoramas, the links between them, photos</font>>];
}
subgraph cluster_onto { label=<<b>2. Ontology</b>>; color="#D5DEEA"; style=rounded; fontname="Helvetica";
  onto [label=<OWL ontology + SHACL shapes<br/><font point-size="9">45 classes, 16 object properties, rules;<br/>aligned with schema.org, GBFS, W3C Geo</font>>, fillcolor="#E8F1FB", color="#005BAC"];
}
subgraph cluster_build { label=<<b>3. KG construction</b>>; color="#D5DEEA"; style=rounded; fontname="Helvetica";
  rdf [label=<Curated RDF KG<br/><font point-size="9">rule-based, from the tables (rdflib)</font>>];
  extract [label=<LLM extraction (GraphRAG 3.3)<br/><font point-size="9">qwen3:4b + bge-m3 on Ollama;<br/>entity types from the ontology</font>>];
  er [label=<Entity resolution<br/><font point-size="9">names, aliases, codes, Chinese names → cy:refersTo</font>>];
  reason [label=<Reasoning + validation<br/><font point-size="9">OWL 2 RL (owlrl), SHACL (pyshacl)</font>>];
}
subgraph cluster_kg { label=<<b>4. Knowledge graphs</b>>; color="#D5DEEA"; style=rounded; fontname="Helvetica";
  kg [label=<Campus KG (RDF/Turtle)<br/><font point-size="9">SPARQL queries; graph analytics (NetworkX)</font>>, fillcolor="#EAF6EC", color="#2E7D32"];
  grk [label=<GraphRAG index<br/><font point-size="9">348 entities, 453 relationships,<br/>37 communities with reports, vectors (LanceDB)</font>>, fillcolor="#EAF6EC", color="#2E7D32"];
}
subgraph cluster_q { label=<<b>5. Retrieval</b>>; color="#D5DEEA"; style=rounded; fontname="Helvetica";
  basic [label=<Basic (vector RAG baseline)>];
  gr [label=<Local / Global / DRIFT>];
  hyb [label=<<b>Hybrid (graph route)</b><br/><font point-size="9">place → gate → station paths, computed facts,<br/>walking route on the tour graph, policy facts</font>>, fillcolor="#FFF1DC", color="#B26A00"];
}
app [label=<<b>Streamlit app</b><br/><font point-size="9">answer with citations, station cards (live),<br/>map, 360° links, graph view</font>>, fillcolor="#0E2A47", fontcolor="white", color="#0E2A47"];
csv -> rdf; onto -> rdf [label="classes, properties"]; onto -> extract [label="entity types"]; text -> extract;
tour -> rdf [label="panoramas, links"]; rdf -> reason; extract -> grk; grk -> er; rdf -> er; er -> kg; reason -> kg;
grk -> basic; grk -> gr; grk -> hyb; csv -> hyb [label="same curated tables:\nplaces, stations, tour,\nscreen messages", constraint=false]; api -> app [label="live counts\n(not via the LLM)"];
basic -> app; gr -> app; hyb -> app; tour -> app [label="360° links"];
}
'''


OVERVIEW = r'''digraph O {
graph [rankdir=LR, fontname="Helvetica", nodesep=0.22, ranksep=0.55, pad=0.3, newrank=true,
       label=<<b>Campus YouBike ontology at a glance</b>: classes (is-a), object properties (domain → range) and reused vocabularies>, labelloc=t, fontsize=18];
node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11, margin="0.12,0.06", fillcolor="#E8F1FB", color="#005BAC"];
edge [fontname="Helvetica", fontsize=9.5, penwidth=1.5];

legend [shape=box, style="rounded", color="#C5CED9", fontsize=9.5, margin="0.15,0.1", label=<<b>How to read</b><br align="left"/>grey hollow arrow: is-a (rdfs:subClassOf)<br align="left"/>coloured arrow: object property, domain → range<br align="left"/>grey small text: reused vocabulary term<br align="left"/>italic: datatype properties<br align="left"/>top classes are pairwise disjoint (owl:AllDisjointClasses)<br align="left"/>>];

subgraph cluster_org { label=<<b>Organization</b>>; color="#CFE5D2"; style=rounded; fontname="Helvetica";
  Org [label=<<b>OrganizationUnit</b><br/><font point-size="8.5" color="#5B6B80">schema:Organization</font>>, fillcolor="#EAF6EC", color="#2E7D32", penwidth=2];
  Acad [label=<AcademicUnit<br/><font point-size="8.5" color="#5B6B80">College · Department ·<br/>GraduateInstitute · Program</font>>, fillcolor="#EAF6EC", color="#2E7D32"];
  Adm [label=<AdministrativeUnit<br/><font point-size="8.5" color="#5B6B80">Office · Center · Association</font>>, fillcolor="#EAF6EC", color="#2E7D32"];
}
subgraph cluster_place { label=<<b>Places</b>>; color="#C9DAEE"; style=rounded; fontname="Helvetica";
  Place [label=<<b>Place</b><br/><font point-size="8.5" color="#5B6B80">schema:Place</font><br/><font point-size="8.5"><i>geo:lat, geo:long, code, mapNumber</i></font>>, penwidth=2];
  Building [label=<Building<br/><font point-size="8.5" color="#5B6B80">Academic · Administration · Research ·<br/>Public · Dormitory (schema:Residence)</font>>];
  Facility [label=<Facility<br/><font point-size="8.5" color="#5B6B80">Sports · Parking · Dining · Security · Service</font>>];
  Gate [label="Gate"];
  Stop [label="TransportStop"];
  Station [label=<<b>YouBikeStation</b><br/><font point-size="8.5" color="#5B6B80">GBFS station · OSM amenity=bicycle_rental</font><br/><font point-size="8.5"><i>stationNo (exactly 1), capacity, address</i></font>>];
  Bus [label=<BusStop<br/><font point-size="8.5" color="#5B6B80">schema:BusStop</font>>];
  VP [label=<<b>VirtualPoint</b> (360° panorama)<br/><font point-size="8.5"><i>tourUrl</i></font>>];
  Other [label=<Landmark (NeighbourPlace) · Campus ·<br/>District · Road · Room>, fontsize=10];
}
subgraph cluster_service { label=<<b>YouBike service knowledge</b>>; color="#F0D9B5"; style=rounded; fontname="Helvetica";
  Policy [label=<<b>Policy</b><br/><font point-size="8.5" color="#5B6B80">Rule · Fee (schema:PriceSpecification) ·<br/>PaymentMethod (schema:PaymentMethod)</font>>, fillcolor="#FFF1DC", color="#B26A00", penwidth=2];
  Users [label=<<b>UserGroup</b><br/><font point-size="8.5" color="#5B6B80">schema:Audience</font>>, fillcolor="#F1EEFB", color="#5B3FB5", penwidth=2];
  Msg [label=<<b>ScreenMessage</b><br/><font point-size="8.5"><i>meaning, whatToDo</i></font>>, fillcolor="#FDEBEC", color="#B42318", penwidth=2];
  Op [label=<<b>Operation</b>>, fillcolor="#FDEBEC", color="#B42318", penwidth=2];
  Cause [label=<<b>Cause</b>>, fillcolor="#FDEBEC", color="#B42318", penwidth=2];
  Chan [label=<<b>ServiceChannel</b><br/><font point-size="8.5" color="#5B6B80">schema:ContactPoint</font><br/><font point-size="8.5"><i>phone</i></font>>, fillcolor="#FDEBEC", color="#B42318", penwidth=2];
}
Service [label=<<b>Service</b> (YouBike 2.0 system)<br/><font point-size="8.5" color="#5B6B80">schema:Service</font>>, fillcolor="#FFF1DC", color="#B26A00", penwidth=2];
Ext [label=<<b>ExtractedEntity</b><br/><font point-size="8.5" color="#5B6B80">prov:Entity</font><br/><font point-size="8.5"><i>extractedType, degree</i></font>>, fillcolor="#F4F6F9", color="#5B6B80", penwidth=2];

edge [arrowhead=empty, color="#9AA7B8", penwidth=1.2, style=solid];
Acad -> Org; Adm -> Org;
Building -> Place; Facility -> Place; Gate -> Place; Stop -> Place; VP -> Place; Other -> Place;
Station -> Stop; Bus -> Stop;

edge [arrowhead=normal, penwidth=1.6];
Org -> Building [label="housedIn\n(inverse: hosts)", color="#2E7D32", fontcolor="#2E7D32"];
Place -> Station [label="nearestStation\n(chain: housedIn ∘ nearestStation)", color="#005BAC", fontcolor="#005BAC"];
Place -> Gate [label="nearestGate", color="#0E7490", fontcolor="#0E7490"];
Place -> Place [label="locatedIn\n(transitive)", color="#5B3FB5", fontcolor="#5B3FB5"];
Station -> Place [label="landmarkNear", color="#B26A00", fontcolor="#B26A00", constraint=false];
Station -> Service [label="partOfSystem", color="#2E7D32", fontcolor="#2E7D32"];
VP -> VP [label="linksTo\n(symmetric)", color="#B42318", fontcolor="#B42318"];
VP -> Place [label="shows\n(inverse: shownIn)", color="#005BAC", fontcolor="#005BAC", constraint=false];
VP -> Station [label="stationAt ⊑ shows", color="#2E7D32", fontcolor="#2E7D32", constraint=false];
Msg -> Op [label="shownDuring", color="#0E7490", fontcolor="#0E7490"];
Msg -> Cause [label="possibleCause", color="#B26A00", fontcolor="#B26A00"];
Msg -> Chan [label="contactChannel", color="#005BAC", fontcolor="#005BAC"];
Ext -> Place [label="refersTo ⊑ skos:exactMatch", color="#B42318", fontcolor="#B42318"];
Ext -> Ext [label="relatedTo\n(symmetric)", color="#5B6B80", fontcolor="#5B6B80"];
{ rank=same; legend; Ext; }
}
'''


def main():
    global DOT
    DOT = find_dot()
    IMG.mkdir(parents=True, exist_ok=True)
    ontology()
    run_dot(OVERVIEW, "ontology_overview")
    run_dot(ARCH, "architecture")
    print("wrote", ", ".join(str(p.relative_to(ROOT)) for p in sorted(IMG.glob("*.png"))))


if __name__ == "__main__":
    sys.exit(main())
