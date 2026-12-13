# 5. Graph ML on the knowledge graphs

`python scripts/graph_ml.py` runs every analysis here in about 10 seconds. It uses NetworkX and
scikit-learn with a fixed seed (42). Its outputs:

- the numbers: `kg/graph_ml.json`;
- the tables: [`kg/graph_ml.md`](../kg/graph_ml.md);
- the charts: `docs/img/graph_ml_*.png`, with editable draw.io versions in `docs/diagrams/`;
- in the app: Knowledge graph page, tab *Graph ML* (results) and tab *Knowledge graph & GraphRAG* (explore and query) with
  "Colour by: Nearest station" (the catchments of insight 2, interactive).

| Graph | Nodes, edges | Methods |
|---|---|---|
| Extracted KG (GraphRAG entities and relationships, after entity resolution, section 3) | 308 nodes, 379 edges, 80 components (348 / 414 / 87 before resolution; the index's 453 relationships link 414 distinct pairs) | PageRank, betweenness, Louvain communities compared with GraphRAG's Leiden, link prediction (Adamic-Adar) |
| Walkway graph of Tour A (panoramas = nodes, hotspots = edges) | 13 nodes, 12 edges | betweenness, articulation points, eccentricity |
| Curated KG after reasoning (`kg/campus_kg_full.ttl`) | units → inferred `nearestStation` | station catchment |

## 1. Centrality: what the extracted graph is about

![PageRank](img/graph_ml_pagerank.png)

Editable version: [`diagrams/graph_ml_pagerank.drawio`](diagrams/graph_ml_pagerank.drawio).

**PageRank.** After entity resolution, the top nodes are the YouBike service, the IA and TR
buildings, the Research Building and the two gates. Entity resolution changes the ranking. For
example, "MAIN GATE" and "MAIN_GATE" were two nodes before and are one node after. The same holds
for Research Building, RB and RB BUILDING: once merged, the Research Building moves up from 6th to
4th place.

**Betweenness.** The ranking is different. Generic policy and service nodes (Youbike Station,
Taipei City, Base Rates, Tpe City Single Rental, Credit Card) lie on many shortest paths even
though their PageRank is low. They join parts of the graph that have nothing to do with each other.
A path from a dormitory through "Credit Card" to a station carries no meaning for a user.
**This is why Hybrid skips hub entities when it looks for paths** (`app/graph_route.py`,
`hubs`). The campus places in the list are real bridges. The Back Gate (Haoyang side) is second:
it links the dormitory area to the station and the Haoyang Experimental Building.

## 2. Community detection: the graph rediscovers station catchments

| | Value |
|---|---:|
| Louvain communities on the resolved graph | 88 (most are 1–3 node fragments) |
| GraphRAG Leiden, level 0 | 16 |
| Agreement on the 232 shared nodes | NMI 0.84, ARI 0.71 |

The two algorithms find nearly the same structure. The large communities are geographic:

- the Main Gate area (Research Building, Administration Building, Library);
- the Back Gate area (Haoyang Experimental Building, Alley 68, NTUST(Back Gate));
- the Lane 155 side (IA Building, NTU Cancer Center station).

The YouBike rules and payments form one community of their own (IC card, credit card, membership
agreement).

![Station catchment purity](img/graph_ml_catchment.png)

Editable version: [`diagrams/graph_ml_catchment.drawio`](diagrams/graph_ml_catchment.drawio).

**Test.** The extracted graph was built from text only and never saw a coordinate. Do its
communities match the stations that the curated KG computes from coordinates? We looked at the 6
communities that have at least 5 members with a known nearest station (96 members in total).

- **Purity:** 0.76 of the members have the community's most common nearest station.
- **Baseline:** 0.38 when the stations are shuffled among the same members (500 shuffles; none
  reached 0.76).
- **Per community:** from 0.57 (NTU Veterinary Hospital) to 1.00 (NTU Cancer Center).

**Insight 1. The text already encodes "which station serves this part of campus".** Clustering
the LLM-extracted graph recovers station catchments that we had only computed from geometry. The
two layers agree, which supports both the extraction and the georeferencing. It also means the
GraphRAG community reports are summaries of catchments, so a question about an area of campus can
be routed to the report of its catchment.

## 3. Station catchment: which stations matter, and which ones the tour misses

The curated KG after reasoning gives every unit an inferred `nearestStation` (property chain
`housedIn ∘ nearestStation`, section 2). SPARQL query Q3 counts the units per station:

| Station | Units served | Buildings served | Panorama in the 360° tour |
|---|---:|---:|---|
| NTUST(Side Gate) | 20 | 3 (International Building 10, Administration Building 8, Engineering Building 2 2) | **no** |
| NTU Cancer Center | 20 | 6 | yes (A13) |
| NTUST(Main Gate) | 14 | 7 | yes (A02) |
| NTUST(Back Gate) | 10 | 10 | yes (A08) |
| NTU Veterinary Hospital | 8 | 1 | no |
| Gongguan Park | 1 | 2 | no |

**Insight 2. The station that serves the most departments and offices has no panorama.**
NTUST(Side Gate) is tied for the most units served (20). Most of them are offices in the
International and Administration Buildings, where students and visitors go for services. Yet Tour A
stops at the other three stations. A user asking from IB or AD gets the right station from the KG,
but the "Walk it in 360°" button can only lead them to the nearest panorama, not to the station
itself. **Next panorama to shoot: the Side Gate station on Keelung Road.** This came out of the
KG, not from walking the campus.

## 4. Walkway graph: the tour's bottleneck

![Walkway graph](img/graph_ml_walkway.png)

Editable version: [`diagrams/walkway_graph.drawio`](diagrams/walkway_graph.drawio).

The 13 panoramas and 12 hotspot links form a **tree**. There is only one route between any two
panoramas, so every panorama with two or more links is an articulation point. Removing it splits
the tour.

| Panorama | Betweenness | Farthest panorama (clicks) |
|---|---:|---:|
| A03 Library | 0.68 | 5 |
| A04 AD, west side | 0.48 | 6 |
| A09 South of T4 | 0.48 | 6 |
| A02, A08, A13 (the three station panoramas) | 0 | 7, 10, 10 |

**Insight 3. A03 Library is the hub of the tour.** About two thirds of the routes between the other
panoramas pass through it, and every panorama is at most 5 clicks away from it. The farthest panoramas from
each other are the two station ends, A08 (Back Gate station) and A13 (Cancer Center station),
10 clicks apart. So:

- the Library panorama is the best place to put the shared "YouBike stations" element (the group
  assignment uses A03);
- one extra hotspot link between the two branches would turn the tree into a loop. For example,
  if a path between the central lawn (A05) and the west end of T4 (A10), about 150 m apart, can be
  shot, the longest walk drops from 10 to 7 clicks and the average from 4.0 to 3.3.

## 5. Link prediction: a negative result

**Task.** Can graph structure alone recover which building a unit is in? We hid every unit–building
edge and ranked the 49 buildings for each unit by the Adamic-Adar index.

| | Adamic-Adar | Random ranking |
|---|---:|---:|
| Hits@1 | 0.03 | 0.02 |
| Hits@3 | 0.07 | 0.06 |
| MRR | 0.10 | 0.09 |

**Result.** No better than random. All 70 units found in the extracted graph are leaves:

- 44 of them hang off their building by a single edge;
- the other 26 have no edges at all.

Once that one edge is hidden, a unit has no neighbours, so every neighbourhood score is zero.

**Lesson.** For units, the text gives one fact ("X is in building Y") and nothing else, so `housedIn`
has to come from the curated table, not from structure. This is the role of the curated layer and
entity resolution in this project.

## Limitations and future work

- **Small, sparse graph.** The extracted graph is small and fragmented (80 components). Results
  that depend on paths, such as betweenness and link prediction, are sensitive to single missing
  edges.
- **Purity depends on the station assignment.** Purity uses the straight-line nearest station.
  Walking distance through the gates would be a better ground truth.
- **Hubs are found by a degree threshold.** A better way would be to learn which entity types
  bridge meaningfully, for example by node classification on the ontology types.
- **Next steps:**
  - node embeddings (node2vec or a GNN) on the merged curated and extracted graph, to predict
    `nearestStation` for places described only in text;
  - adding the Side Gate panorama and the extra hotspot link, then recomputing the walkway
    metrics;
  - repeating the catchment test when more text is indexed (for example the screen-message FAQ).
