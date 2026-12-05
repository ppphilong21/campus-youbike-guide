"""Example SPARQL queries over the campus knowledge graph (run scripts/build_kg.py first).

Each query uses the class hierarchy or the relations of the ontology, and most need facts that
only the reasoner adds (inverse, symmetric and transitive properties, the property chain, types
from subclasses). Results are printed and written to kg/query_results.md.

Usage:  python scripts/query_kg.py
"""
import sys
from pathlib import Path

from rdflib import Graph

ROOT = Path(__file__).resolve().parent.parent
PREFIXES = """PREFIX cy: <http://example.org/campus-youbike/ontology#>
PREFIX r: <http://example.org/campus-youbike/resource/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
"""

QUERIES = [
    ("Q1. Class hierarchy: how many curated instances fall under each class below cy:Place?",
     "Uses rdfs:subClassOf* to walk the hierarchy; the types of the superclasses were added by the reasoner, "
     "so a Dormitory is also counted as a Building and a Place.",
     """SELECT ?class (COUNT(DISTINCT ?x) AS ?n) WHERE {
  ?class rdfs:subClassOf* cy:Place .
  FILTER(STRSTARTS(STR(?class), STR(cy:)))
  ?x a ?class .
  FILTER NOT EXISTS { ?x a cy:ExtractedEntity }
} GROUP BY ?class ORDER BY DESC(?n) ?class"""),

    ("Q2. Multi-hop with inference: which YouBike station should each department use, and how far is it?",
     "department -housedIn-> building -nearestStation-> station. The department's own nearestStation "
     "is inferred by the property chain housedIn o nearestStation.",
     """SELECT ?department ?building ?station ?metres WHERE {
  ?d a cy:Department ; rdfs:label ?department ; cy:housedIn ?b ; cy:nearestStation ?s .
  ?b rdfs:label ?building ; cy:distanceToNearestStation ?metres .
  ?s rdfs:label ?station .
  FILTER(lang(?department) = "en" && lang(?building) = "en" && lang(?station) = "en")
  FILTER NOT EXISTS { ?d a cy:ExtractedEntity }
} ORDER BY ?station ?department"""),

    ("Q3. Station catchment: how many organization units have each station as their nearest station?",
     "Counts the inferred nearestStation links of all units (any subclass of OrganizationUnit).",
     """SELECT ?station (COUNT(DISTINCT ?u) AS ?units) WHERE {
  ?u a cy:OrganizationUnit ; cy:nearestStation ?s .
  ?s rdfs:label ?station . FILTER(lang(?station) = "en")
  FILTER NOT EXISTS { ?u a cy:ExtractedEntity }
} GROUP BY ?station ORDER BY DESC(?units)"""),

    ("Q4. Virtual tour: which places can a user see within two clicks of the Back Gate station panorama (A08)?",
     "linksTo is stored one way per hotspot; the symmetric property lets the path go back towards the campus.",
     """SELECT DISTINCT ?point ?place WHERE {
  { r:A08 cy:linksTo ?p } UNION { r:A08 cy:linksTo/cy:linksTo ?p }
  FILTER(?p != r:A08)
  ?p rdfs:label ?point ; cy:shows ?x .
  ?x rdfs:label ?place . FILTER(lang(?place) = "en")
} ORDER BY ?point ?place"""),

    ("Q5. YouBike policy: which screen messages can appear when returning a bike, and what should the rider do?",
     "ScreenMessage -shownDuring-> Operation; contactChannel marks the ones that need customer service.",
     """SELECT ?message ?zh ?whatToDo ?phone WHERE {
  ?m a cy:ScreenMessage ; cy:shownDuring r:op_return ; rdfs:label ?message , ?zh .
  FILTER(lang(?message) = "en" && lang(?zh) = "zh")
  OPTIONAL { ?m cy:whatToDo ?whatToDo }
  OPTIONAL { ?m cy:contactChannel/cy:phone ?phone }
} ORDER BY ?message"""),

    ("Q6. Entity resolution: which curated instances did the LLM extraction name in more than one way?",
     "cy:refersTo links made by scripts/build_kg.py; each group is one real thing that GraphRAG holds as several nodes.",
     """SELECT ?i (SAMPLE(?label) AS ?instance) (COUNT(DISTINCT ?e) AS ?names)
       (GROUP_CONCAT(DISTINCT ?title; separator=" / ") AS ?extracted) WHERE {
  ?e a cy:ExtractedEntity ; rdfs:label ?title ; cy:refersTo ?i .
  ?i rdfs:label ?label . FILTER(lang(?label) = "en")
} GROUP BY ?i HAVING (COUNT(DISTINCT ?e) > 1) ORDER BY DESC(?names) ?i"""),

    ("Q7. Consistency: which extracted entities are typed against the ontology?",
     "The extracted entity's class (from its GraphRAG type) and the class of the curated instance it refers to "
     "appear in the same owl:AllDisjointClasses axiom, so both cannot be true.",
     """SELECT DISTINCT ?title ?extractedAs ?instance ?isA WHERE {
  ?ax a owl:AllDisjointClasses ; owl:members ?list .
  ?list rdf:rest*/rdf:first ?c1 . ?list rdf:rest*/rdf:first ?c2 .
  FILTER(?c1 != ?c2)
  ?e a cy:ExtractedEntity , ?c1 ; rdfs:label ?title ; cy:refersTo ?i .
  ?i a ?c2 ; rdfs:label ?instance . FILTER(lang(?instance) = "en")
  BIND(STRAFTER(STR(?c1), "#") AS ?extractedAs) BIND(STRAFTER(STR(?c2), "#") AS ?isA)
} ORDER BY ?extractedAs ?title"""),
    ("Q8. Reuse: what does an application that only knows schema.org see in the KG?",
     "No instance is typed with a schema.org class in the data; the types below come from the ontology's "
     "rdfs:subClassOf links to schema.org, applied by the reasoner.",
     """SELECT ?schemaClass (COUNT(DISTINCT ?x) AS ?instances) WHERE {
  ?x a ?schemaClass . FILTER(STRSTARTS(STR(?schemaClass), "https://schema.org/"))
  FILTER NOT EXISTS { ?x a cy:ExtractedEntity }
} GROUP BY ?schemaClass ORDER BY DESC(?instances) ?schemaClass"""),
    ("Q9. Alignment: which curated instances link to Wikidata, DBpedia or OpenStreetMap?",
     "owl:sameAs for the same real-world thing; rdfs:seeAlso for the OpenStreetMap node of a station.",
     """SELECT ?instance ?link ?target WHERE {
  VALUES ?p { owl:sameAs rdfs:seeAlso }
  ?x ?p ?target ; rdfs:label ?instance . FILTER(lang(?instance) = "en")
  FILTER(isIRI(?target) && (CONTAINS(STR(?target), "wikidata.org") || CONTAINS(STR(?target), "dbpedia.org")
                            || CONTAINS(STR(?target), "openstreetmap.org")))
  FILTER NOT EXISTS { ?x a cy:ExtractedEntity }
  BIND(STRAFTER(STR(?p), "#") AS ?link)
} ORDER BY ?instance ?target"""),
]


def short(v):
    s = str(v)
    for pre in ("http://example.org/campus-youbike/ontology#", "http://example.org/campus-youbike/resource/"):
        if s.startswith(pre):
            return s[len(pre):]
    return s


def main():
    g = Graph()
    g.parse(ROOT / "ontology" / "campus_youbike.ttl")
    g.parse(ROOT / "kg" / "campus_kg_full.ttl")
    out = ["# Example queries on the campus knowledge graph", "",
           "Generated by `python scripts/query_kg.py` from `ontology/campus_youbike.ttl` and "
           "`kg/campus_kg_full.ttl` (the KG after OWL 2 RL reasoning).", ""]
    for title, note, q in QUERIES:
        rows = list(g.query(PREFIXES + q))
        print(f"\n{title}  ({len(rows)} rows)")
        for r in rows[:12]:
            print("  ", " | ".join(short(x) for x in r))
        out += [f"## {title}", "", note, "", "```sparql", q, "```", "", f"{len(rows)} rows" + (", first 15:" if len(rows) > 15 else ":"), ""]
        if rows:
            cols = [str(v) for v in rows[0].labels] if hasattr(rows[0], "labels") else []
            out.append("| " + " | ".join(cols) + " |")
            out.append("|" + "---|" * len(cols))
            for r in rows[:15]:
                out.append("| " + " | ".join(short(x).replace("|", "/") if x is not None else "" for x in r) + " |")
        out.append("")
    (ROOT / "kg" / "query_results.md").write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
