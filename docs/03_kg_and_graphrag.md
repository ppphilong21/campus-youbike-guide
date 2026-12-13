# 3. Knowledge graph construction and GraphRAG

## System architecture

![Architecture](img/architecture.png)

Editable version: [`diagrams/architecture.drawio`](diagrams/architecture.drawio) (draw.io).

| Stage | What runs | Output |
|---|---|---|
| 1. Data | campus map tables, station table, tour, screen messages; text corpus; live API | `data/`, `graphrag/input/` |
| 2. Ontology | designed first (section 2) | `ontology/campus_youbike.ttl`, `shapes.ttl` |
| 3a. Curated KG | `python scripts/build_kg.py`: CSV rows → typed instances; nearest station and gate computed from coordinates | 204 instances, 1,765 triples |
| 3b. LLM extraction | `graphrag index` with `qwen3:4b-instruct` and `bge-m3` on Ollama; `entity_types` = the ontology's classes | 348 entities, 453 relationships, 37 communities with reports |
| 3c. Entity resolution | `build_kg.py`: extracted entity → curated instance (`cy:refersTo`) | 192 links |
| 3d. Reasoning, validation | OWL 2 RL (`owlrl`), SHACL (`pyshacl`) | +4,495 inferred triples; curated KG conforms |
| 4. Storage, queries | RDF/Turtle files, SPARQL with `rdflib`; NetworkX for graph analytics | `kg/campus_kg.ttl`, `kg/campus_kg_full.ttl`, `kg/query_results.md` |
| 5. Retrieval | Basic (vector RAG), Local / Global / DRIFT (GraphRAG), Hybrid (graph route, this project) | answers with citations in the Streamlit app |

Run it all again: `python scripts/build_kg.py && python scripts/query_kg.py && python scripts/graph_ml.py`
(about 30 seconds; needs `rdflib`, `owlrl`, `pyshacl`, `networkx`, `scikit-learn`, `matplotlib`).

## Ontology-guided KG construction

**Curated layer (rule-based).** Every row of the data tables becomes an instance of the class its
category maps to (mapping table in [section 2](02_ontology.md)); names in English and Chinese become
`rdfs:label@en/@zh`, aliases `skos:altLabel`; `nearestStation` and `nearestGate` are computed by
haversine distance from the georeferenced coordinates.

**Extracted layer (LLM).** GraphRAG's extraction prompt (`graphrag/prompts/extract_graph.txt`) asks
for entities of 16 types that correspond to ontology classes (`youbike_station`, `building`, `gate`,
`department`, `office`, `rule`, `fee`, …) instead of GraphRAG's defaults (person, organization, geo,
event), which do not fit a campus. The 4B model still invented 7 types (YOBIKE_STATION, DORMITORY,
FEES, …); all 23 types are mapped to classes, so each of the 348 entities gets an ontology type.

**Entity resolution.** Text names the same thing in many ways ("IB", "IB BUILDING", "INTERNATIONAL
BUILDING", "國際大樓"). `build_kg.py` links an extracted entity to a curated instance when:

1. the normalised name (case, punctuation, the `YouBike2.0_` prefix and a trailing "station"
   removed) equals one of the instance's names, aliases, codes or Chinese names, within the
   class family of the extracted type (stations only match stations, …); places and units are
   searched for each other, because the model often calls a centre or an institute a "facility";
2. otherwise, a fuzzy match (similarity ≥ 0.9, names of 12 characters or more) to a single instance.

Ambiguous names (one name, two instances) are not linked.

| Result | Count |
|---|---:|
| Extracted entities | 348 |
| Linked to a curated instance | 192 (186 exact, 6 fuzzy) |
| Place, station, unit and district entities linked | 189 of 253 (75%) |
| Curated instances named by 2 or more extracted entities | 30 (40 duplicate nodes merged) |
| Type conflicts found by the disjointness axioms | 33 |

Examples of duplicates (query Q6): Administration Building = AD / AD BUILDING / ADMINISTRATION
BUILDING; NTUST(Main Gate) station = YOUBIKE2.0_NTUST_MAIN_GATE / NTUST(MAIN GATE) STATION.
Type conflicts (query Q7): 30 centres, institutes and colleges extracted as FACILITY (a `Place`)
although they are `OrganizationUnit`s, which are disjoint from places; "E1" and "T4" extracted as
ROAD; "MAIN_GATE" as BUILDING. Most of the 64 place-like entities left unlinked are generic
("YOUBIKE STATION", "SHUTTLE BUS STOP"), off-campus NTU places, or noise ("LOCK SLOT" as a gate,
"APP STORE" as an office).

What this tells us about the extraction: the schema had no type for centres and institutes, so the
model put them in FACILITY. Adding `center` and `graduate_institute` to `entity_types` (they are
already ontology classes) is the next fix for the extraction step.

We link with `cy:refersTo` (a sub-property of `skos:exactMatch`) instead of `owl:sameAs`, so the
reasoner does not merge the noisy extracted node (with its wrong type) into the curated instance.

## Graph storage and querying

The KG is stored as RDF (Turtle): `kg/campus_kg.ttl` (curated, asserted) and `kg/campus_kg_full.ttl`
(curated + extracted + links, after reasoning). `scripts/query_kg.py` runs nine SPARQL queries
with `rdflib`; all results are in [`kg/query_results.md`](../kg/query_results.md).
The app shows the same KG on its Knowledge graph page (tab *Knowledge graph & GraphRAG*, part "Explore and query the knowledge graph"): every
relation as an arrow from domain to range, inferred relations dashed, entity-resolution links
dotted (`scripts/export_kg_view.py` writes the view file `kg/kg_view.json`). Below it, a SPARQL
editor runs any read-only query, including the nine examples, on the KG with or without reasoning.

| Query | Uses |
|---|---|
| Q1 How many curated instances fall under each class below `Place`? | `rdfs:subClassOf*` (class hierarchy) |
| Q2 Which station should each department use, and how far is it? | `housedIn`, `nearestStation` inferred by the property chain |
| Q3 How many units does each station serve? | inferred `nearestStation`, `OrganizationUnit` subclasses |
| Q4 Which places can be seen within two clicks of panorama A08? | `linksTo` (symmetric), property path `linksTo/linksTo`, `shows` |
| Q5 Which screen messages can appear when returning, and what to do? | `ScreenMessage`, `shownDuring`, `contactChannel` |
| Q6 Which instances did the extraction name in several ways? | `refersTo` (entity resolution) |
| Q7 Which extracted entities contradict the ontology? | `owl:AllDisjointClasses`, `rdf:rest*/rdf:first` |
| Q8 What does an application that only knows schema.org see? | schema.org types inferred from `rdfs:subClassOf` |
| Q9 Which instances link to Wikidata, DBpedia or OpenStreetMap? | `owl:sameAs`, `rdfs:seeAlso` |

Example (Q2):

```sparql
SELECT ?department ?building ?station ?metres WHERE {
  ?d a cy:Department ; rdfs:label ?department ; cy:housedIn ?b ; cy:nearestStation ?s .
  ?b rdfs:label ?building ; cy:distanceToNearestStation ?metres .
  ?s rdfs:label ?station .
  FILTER(lang(?department) = "en" && lang(?building) = "en" && lang(?station) = "en")
  FILTER NOT EXISTS { ?d a cy:ExtractedEntity }
} ORDER BY ?station ?department
```

| department | building | station | metres |
|---|---|---|---:|
| Department of Computer Science and Information Engineering | Fourth Academic Building | NTUST(Main Gate) | 91 |
| Department of Electrical Engineering | EE Building | NTUST(Back Gate) | 25 |
| Department of Mechanical Engineering | Engineering Building 1 | NTUST(Main Gate) | 157 |
| Department of Civil and Construction Engineering | Engineering Building 2 | NTUST(Side Gate) | 109 |
| … (14 departments) | | | |

No department has a `nearestStation` triple in the data; all 14 come from rule R4.

## Working GraphRAG with multi-hop reasoning

The app (`streamlit run app/streamlit_app.py`) offers five modes. **Hybrid** (`app/graph_route.py`,
default) is this project's GraphRAG:

1. recognise the places in the question by their names and aliases (CSIE → Department of Computer
   Science and Information Engineering → Fourth Academic Building);
2. compute facts from coordinates: nearest gate, candidate stations, distances, the walking route on
   the tour graph, and what the bike-count snapshots show at the hour asked;
3. walk the GraphRAG knowledge graph for paths of up to three steps between the place, the gates and
   the stations (hub entities skipped), and take the text chunks behind those relationships;
4. the local model writes the answer from Facts, Relationships and Sources, and cites them.

**Live demo questions (multi-hop)**, the same as the buttons on the app's Knowledge graph page
(`MULTI_HOP` in `app/streamlit_app.py`; all inside the 360° Tour A):

| Question | Hops |
|---|---|
| Which YouBike station is nearest to the CSIE department? | department (CSIE, an alias) → building (T4) → nearest station (NTUST Main Gate, 91 m) |
| I'm leaving the Gymnasium at 5:30 pm on a weekday. Which YouBike station is nearest, and what should I do if it has no bikes? | building → nearest station (NTU Cancer Center, 47 m) → bike counts at 17:00–18:00 (often short) → backup station that is not short at that hour |
| How do I walk from the Library to the Back Gate? | building → panorama A03 → path on the walkway graph (A03 → A07) → gate, 245 m, with 360° links |
| My YouBike screen says Out of service when I tap my card. Why? | message → cause (low battery, communication fault) → what to do |

R07 in section 4 (Engineering Building 2 at 5:15 pm) is the same kind of station × time question
as the Gymnasium one, from the evaluation set.

The screen-message questions are answered from `data/screen_messages.csv` (the same rows are the
`ScreenMessage` instances of the KG) and the policy text, which Hybrid reads directly, so they work
before the GraphRAG index is rebuilt. Basic and Local see the new policy file only after
`graphrag index` (or `graphrag update`) is run again.

Section 4 compares Hybrid with plain vector RAG on five of these kinds of question.
