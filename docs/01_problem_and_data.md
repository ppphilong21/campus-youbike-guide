# 1. Problem, contributions and dataset

## Problem and knowledge discovery goal

Students at Taiwan Tech (NTUST) ride YouBike 2.0 to and from a campus with three gates, 61 named
places and 17 stations within 300 m. The station nearest on the map is not always the right one:
it may be on the other side of a gate, often empty at the hour you need it, or not in service.
The facts needed to choose sit in different places: building names and their departments (campus
map, department pages), station positions and names (YouBike open data), live counts (API), and
rules, fees and screen messages (YouBike and Taipei City pages). They are written in English,
Chinese and, for many of our users, asked about in Vietnamese.

**Goal.** Build a knowledge graph that connects these sources through a campus ontology, and use it
(GraphRAG) to answer multi-hop questions such as *department → building → gate → station → is it
short at 17:00?* We also look for knowledge that is not visible in any single source: which places
each station really serves, and where the knowledge (and the 360° tour) has gaps.

### Competency questions

The ontology and the KG are designed to answer these questions (Noy and McGuinness, step 1):

| # | Competency question | Answered by |
|---|---|---|
| CQ1 | Which YouBike station is nearest to a building or a department, and how far is it? | `housedIn`, `nearestStation` (property chain), `distanceToNearestStation` |
| CQ2 | Which gate do I leave by, and how do I recognise the station? | `nearestGate`, `landmarkNear`, station text in GraphRAG |
| CQ3 | Is that station usually short of bikes or docks at a given hour, and is it in service now? | bike-count snapshots (facts), live API (`bikesAvailable`, `inService`) |
| CQ4 | How do I walk from building A to building B, and can I see each step? | `VirtualPoint`, `linksTo`, `shows` (walkway graph of the 360° tour) |
| CQ5 | What does a message on the bike's screen mean, why does it appear, and what should I do? | `ScreenMessage`, `shownDuring`, `possibleCause`, `contactChannel` |
| CQ6 | What rules, fees and payment methods apply to me? | `Policy` (`Rule`, `Fee`, `PaymentMethod`), `UserGroup`, GraphRAG text |
| CQ7 | Which places and units does each station serve, and which busy stations are not in the tour? | graph analytics on the KG (`docs/05_graph_ml.md`) |
| CQ8 | Which names in the text refer to the same place? | entity resolution (`refersTo`) |

## Contributions

1. **Ontology.** We design an OWL ontology for campus bike-share mobility with 45 classes in an
   is-a hierarchy three levels deep, 16 object and 16 datatype properties, five kinds of rules
   (symmetric, inverse, transitive, property chain, disjoint classes) and SHACL shapes, aligned with
   schema.org, W3C Basic Geo, PROV-O and the GBFS bike-share standard
   ([`ontology/`](../ontology), [docs/02_ontology.md](02_ontology.md)).
2. **Knowledge graph.** We build an ontology-guided pipeline that turns the curated campus data into
   an RDF KG of 204 instances and 1,765 triples (4,495 more inferred by an OWL 2 RL reasoner) and
   links it to the 348 entities that GraphRAG extracted with a local 4B model: 189 of the 253 place,
   station, unit and district entities are resolved, 40 duplicate names are merged into 30 instances, and the
   ontology's disjointness axioms expose 33 extraction type errors
   ([`scripts/build_kg.py`](../scripts/build_kg.py), [docs/03_kg_and_graphrag.md](03_kg_and_graphrag.md)).
3. **GraphRAG.** We implement a graph-route GraphRAG (Hybrid) that follows place → gate → station
   paths and adds code-computed facts. On 26 place and station questions it was fully right on 92%
   of them against 58% for vector RAG (paired McNemar p = 0.01), all on a CPU laptop with
   `qwen3:4b-instruct`. An ablation shows where the gain comes from: without the graph context it
   falls to 65% (p = 0.02), without the computed facts to 81%. On walking routes it was right on 5 of 5
   against 0 of 5 for vector RAG ([docs/04_rag_vs_graphrag.md](04_rag_vs_graphrag.md), README "Evaluation").
4. **Knowledge discovery.** Community detection on the extracted graph, which never saw a
   coordinate, recovers the station catchments (purity 0.76 against 0.38 for shuffled stations), and
   the catchment analysis shows that NTUST (Side Gate), tied for the most units served (20), has no
   panorama in the 360° tour ([docs/05_graph_ml.md](05_graph_ml.md)).
5. **Application and openness.** A web app with live station cards, walking routes on the 360°
   iStaging tour (13 panoramas are KG nodes, hotspots are edges), answers in English, Chinese and
   Vietnamese, and an open repository with data, ontology, KG, code and evaluation.

## Related work and what is new

| Area | Work | What we take, what we add |
|---|---|---|
| RAG | Lewis et al., *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*, NeurIPS 2020 | Vector RAG is our baseline (Basic). |
| GraphRAG | Edge et al., *From Local to Global: A Graph RAG Approach to Query-Focused Summarization*, arXiv:2404.16130, 2024 (Microsoft GraphRAG); DRIFT search (Microsoft Research, 2024) | We use Microsoft GraphRAG 3.3 for extraction, communities and Local / Global / DRIFT search, and add a graph-route mode that starts from the places in the question and mixes in computed facts. |
| Ontology engineering | Noy and McGuinness, *Ontology Development 101*, 2001; W3C OWL 2 RL profile; W3C SHACL (2017) | Competency questions, class hierarchy, rules checked by a reasoner and closed-world shapes. |
| Vocabularies | schema.org; W3C Basic Geo (WGS84); GBFS, General Bikeshare Feed Specification (MobilityData); OpenStreetMap `amenity=bicycle_rental` | Reused for places, coordinates and station fields; we add the campus layer (gates, units, nearest station, virtual tour, screen messages). |
| Graph mining | Blondel et al., Louvain method, 2008; Traag et al., Leiden, 2019; Adamic and Adar, 2003; PageRank | Used on our graphs in section 5. |

What is new here: a campus-scale, multilingual mobility KG that joins a georeferenced curated layer,
an LLM-extracted layer, live bike-share data and a VR tour through one ontology; ontology axioms
used as a check on LLM extraction; and everything running locally on a 4B model.

## Dataset

Numbers from `python scripts/dataset_stats.py` (`kg/dataset_stats.json`).

| Source | Content | Size | How it was collected and cleaned |
|---|---|---:|---|
| Campus layout map (NTUST, read 15 Nov 2026) | places with category, code, map number, English and Chinese names, aliases, description | 61 places, 298 aliases | Read from the official campus map; coordinates georeferenced from 5 anchor points (RMS 6 m); aliases added for English, Chinese and Vietnamese names and codes |
| Campus map legend (NTUST) | colleges, departments, institutes, offices, centres, rooms and their building | 79 units in 16 buildings | Typed from the map legend with English, Chinese and short names (CSIE, 資工系); IA (14) and IB (13) hold the most |
| YouBike 2.0 Taipei open data | stations within 300 m of campus | 17 stations (12 Daan District, 5 NTU) | API fields `sno`, `sna`, `snaen`, `lat`, `lng`, `ar`; distance to the nearest campus place 18–296 m (median 217 m) |
| YouBike live API | bikes, free docks, in service | every request; 206 snapshots, 6,205 station rows | Snapshot log in `data/raw/snapshots.csv`: 17 Nov to 5 Dec 2026, 6 weekdays, mostly 15:00–18:00 and 21:00–00:00 (laptop runs, then GitHub Actions, which GitHub starts only a few times a day) |
| Text corpus | building, gate and station descriptions; YouBike FAQs, rules, fees; screen messages | 48 files, 9,169 words (median 144 per file) | Written from the sources above, each with its source line; 47 files are in the GraphRAG index (60 text units, median 274 tokens) |
| Taipei Department of Transportation FAQ | on-bike screen messages, causes, what to do | 13 messages | `data/screen_messages.csv`, December 2026 |
| iStaging Tour A | 360° panoramas and hotspot links | 13 panoramas, 12 links, 7 building photos | Shot by the team on 28 Nov 2026; links `?index=N` |
| Evaluation set | questions with reference answers and key facts | 57 questions | 12 fact, 12 multi-hop, 8 suitability, 6 global, 6 station, 5 route, 4 unanswerable, 4 multilingual |

**GraphRAG extraction output:** 348 entities, 453 relationships, 37 communities. Most frequent
types: FACILITY 51, BUILDING 50, SERVICE 35, ROAD 30, DEPARTMENT 24, RULE 24; the model also
invented 7 types outside the schema (for example YOBIKE_STATION 10, DORMITORY 4), which are mapped
to ontology classes.

**Known limitations**
- Coordinates come from a georeferenced map (about 6 m error), and distances are straight-line.
- Units are placed in one building each; units spread over several buildings are simplified.
- The snapshot sample is small (6 weekdays, afternoons and evenings only); patterns are reported with their sample size.
- The text corpus is small (60 chunks), which favours plain vector RAG (see section 4).
- The screen-message file is answered by Hybrid directly; Basic and Local only see it after re-indexing.
