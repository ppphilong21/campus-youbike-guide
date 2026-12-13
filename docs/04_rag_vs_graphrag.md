# 4. RAG vs GraphRAG on five questions

Same corpus, same local model (`qwen3:4b-instruct-2507`, Ollama, CPU), same embedding model (`bge-m3`).

- **Traditional RAG (Basic):** GraphRAG's basic search, which is vector search over the 60 text chunks.
- **GraphRAG (Hybrid):** this project's graph route (`app/graph_route.py`). It recognises the places
  in the question, follows place → gate → station paths in the knowledge graph, and adds facts
  computed from the curated tables.
- Microsoft GraphRAG's **Local** search is shown as a third column for reference.

Every answer was read and labelled by hand (`eval/results/manual_labels.csv`). The full answers are in
[`eval/results/rag_vs_graphrag_5.md`](../eval/results/rag_vs_graphrag_5.md), produced by
`python scripts/rag_vs_graphrag.py`.

## The five questions

| # | Question | Traditional RAG (Basic) | GraphRAG (Hybrid) | Local (reference) | Better |
|---|---|---|---|---|---|
| M01 | Which building is the CSIE department in, and what lies between that building and Keelung Road? | ✗ "The data does not mention the CSIE department" | ✓ Fourth Academic Building (T4); the Auditorium and RB lie between it and Keelung Road | ✗ First Academic Building (T1) | **GraphRAG** |
| S02 | Which YouBike station is nearest to the CSIE department? | ✗ "Cannot be determined"; guesses near EE / Gongguan Park | ✓ NTUST(Main Gate), 91 m from T4, with a backup station and the evening shortage | ✗ "CSIE is not in the data" | **GraphRAG** |
| R07 | I'm in Engineering Building 2 and want a bike at 5:15 pm on a weekday. Which station? | ✗ TR(North), while quoting that it is short of bikes at 17:00–18:00 | ✓ NTUST(Back Gate), 125 m; Side Gate is nearer (109 m) but short at 17:00–18:00 | ✗ NTU Cancer Center (far from E2) | **GraphRAG** |
| M03 | I live in the 2nd Student Dormitory. Which gate is closest, and what is just outside it? | ✓ Back Gate (Haoyang side) on Alley 68; the YouBike station is outside it | ✓ Same, adds "about 40 m" | ✓ | Tie |
| M04 | Which building stands right at the Back Gate where the YouBike station is, and which units are in it? | ✓ Haoyang Experimental Building; Industry-Academia Innovation College and the 3D Printing Research Center | ◐ Haoyang right; "the data does not list its units" | ✗ EE Building | **RAG** |

✓ right, ◐ partly right, ✗ wrong. GraphRAG wins three questions, ties one and loses one. Answer times
on the CPU laptop: Basic 88–138 s, Hybrid 63–147 s.

## Why each one goes the way it does

**M01 and S02: an acronym needs a graph.** "CSIE" never appears next to "Fourth Academic Building"
in any one chunk. Vector search finds chunks about stations or buildings, but none that ties the
acronym to the building, so Basic (and Local) answer that the department is not in the data.
Hybrid resolves the name through the alias table (CSIE → Department of Computer Science and
Information Engineering). It then follows two edges:

```
Department of CSIE  -housedIn->  Fourth Academic Building  -nearestStation->  NTUST(Main Gate)   (91 m)
```

This is the property chain `housedIn ∘ nearestStation ⊑ nearestStation` from the ontology
(rule R4, [section 2](02_ontology.md)). The same answer comes out of SPARQL query Q2 in
[section 3](03_kg_and_graphrag.md).

**R07: the answer depends on combining facts.** The question needs four steps:

1. E2's candidate stations and their distances (geometry);
2. what the snapshots say about each station at 17:00 (time series);
3. dropping the stations that are short at that hour;
4. ranking the rest.

Basic retrieves the right sentence about the 17:00–18:00 shortage, then recommends that very
station: the 4B model does not do the reasoning on its own. Hybrid computes steps 1–3 in code and
gives the model the result as numbered facts (F2, F3), so the model only has to explain them.

**M03: a tie when one chunk holds the answer.** The text about the Back Gate already says that it
is next to the dormitories and has the station outside. Any retriever that finds that chunk
answers correctly. GraphRAG adds only the exact distance.

**M04: a loss, and the graph shows the fix.** The building's description chunk names its two units,
so vector search finds them in one step. Hybrid's facts cover gates, stations and distances, but
not which units a building hosts. With no relationship in its context that carries the units, the
model said they were not listed. The curated KG has this as `hosts` (inferred as the inverse of
`housedIn`):

```sparql
SELECT ?unit WHERE {
  ?b rdfs:label "Haoyang Experimental Building"@en ; cy:hosts ?u .
  ?u rdfs:label ?unit . FILTER(lang(?unit) = "en")
}
# Industry-Academia Innovation College; Taiwan High Speed 3D Printing Research Center
```

The app's place card already lists these units (from the same table), so a user sees them. The next
step for the answer text is to add "units in the building" to Hybrid's facts. We did not change it
after the evaluation, so the reported results match the code that produced them.

## What the graph adds

The five questions show that GraphRAG wins some questions; an ablation shows why. Besides the
question, Hybrid gives the model two things:

- **the graph context**: the relationships of the places in the question, and the source texts
  reached through them;
- **the computed facts**: distances, the nearest gate, each station's shortage hours from the
  snapshot log, and the walking route.

On 4 December we ran Hybrid three times on the same 26 questions: as it is, without the graph
context, and without the computed facts (`python eval/run_eval.py --plan route_ablation`). In both
cut-down runs the candidate stations are still chosen by distance. Every answer was labelled by hand
with the same rules.

| Hybrid (GraphRAG) | 18 place questions | 8 suitability questions | All 26 | Median s | Prompt tokens |
|---|---:|---:|---:|---:|---:|
| Full | 16 | 8 | 24 (92%) | 139 | 4,030 |
| Without the graph context (facts only) | 10 | 7 | 17 (65%) | 29 | 1,047 |
| Without the computed facts (graph only) | 15 | 6 | 21 (81%) | 119 | 3,402 |

The table counts fully right answers, labelled by hand. Prompt tokens are medians. Paired McNemar
tests against the full run:

- Without the graph: p = 0.016. Seven questions were right only in the full run, none the other way.
- Without the facts: p = 0.38, four questions against one.

**The graph answers the place questions.** Without it, the model sees only distances and stations,
so it cannot tell which building a unit is in. Some of its answers:

- "The station nearest the Language Center is not in the data" (M05; the Language Center is in IB).
- "The Computer Center is in the CSIE building" (M11).
- "Park your scooter at the YouBike station" (M12).

On the 18 place questions it drops from 16 to 10 (p = 0.03).

**The computed facts make the station choice exact.** Without them the model still has the station
files from the index, which state each station's usual shortage hours, so 6 of 8 suitability answers
survive. What it loses is precision:

- a distance of 120 m instead of 75 m (S01);
- the Veterinary Hospital as a backup although it is short at that hour (R05);
- a station "at TR" that does not exist (R06).

On 26 questions this difference is not significant. One question went the other way: without the
facts, the model chose the right relationship for M11 (the Library lies between RB and the Main
Gate), which the full run missed.

**The two parts complement each other.** The facts alone answer 7 of 8 suitability questions in a
quarter of the time (29 s), because the prompt is a quarter of the size. The graph context is the
main cost of an answer, and the main source of its knowledge about places.

**The result is stable.** Two runs got the same 24 of 26 right, with the same two misses (M04, M11).
No question changed its label between them:

- 23 November, with a snapshot log of 5 weekdays;
- 4 December, with a log of 6 weekdays.

Between the full run and the two cut-down runs, the log gained one evening snapshot. It moved a few
shortage hours at 23:00–00:00 (for example Main Gate from 21:00–23:00 to 21:00–00:00). No label
depended on it. Tables: [`eval/results/hybrid2_ablation/summary.md`](../eval/results/hybrid2_ablation/summary.md).

## Walking routes

Five "how do I get from A to B" questions (W01–W05) in English, Vietnamese and Chinese. Basic, Local
and Hybrid answered them on 4 December (`python eval/run_eval.py --plan walk`). Each answer was
labelled by hand:

- **Right**: following the answer gets you there, and nothing it says about the way is wrong.
- **Partly right**: it gets you there, but says something wrong about the way (a street, a place
  passed, a distance or an option).
- **Wrong**: it goes the wrong way.

| | Traditional RAG (Basic) | Local | GraphRAG (Hybrid) |
|---|---:|---:|---:|
| Fully right | 0 of 5 | 1 of 5 | 5 of 5 |
| Score with half credit | 30% | 40% | 100% |
| Median answer time | 119 s | 327 s | 96 s |
| Answered in the question's language | 4 of 5 | 4 of 5 | 5 of 5 |

**Basic and Local describe streets.** That works when both places are on Keelung Road (IB to TR).
To reach the Back Gate from the Library, though, they lead you past RB and T1, towards the Lane 155
end of Keelung Road, and then "onto Alley 68" (W02, W05). Alley 68 runs along the back of campus and
does not meet Keelung Road.
They also get distances wrong ("about 40 m" for 245 m).

**Hybrid computes the route in code.** It recognises a route question and finds the shortest path
on the walkway graph of the 360° tour. The model gets each leg with its distance and only has to
say them in order, which is also why Hybrid is the fastest. For W02:

```
Library (31 m to panorama A03) -> AD, west side (43 m) -> central lawn (72 m) -> path to the Back Gate (58 m)
-> Back Gate (41 m): about 245 m, 3 minutes
```

**What the numbers can and cannot say:**

- The difference is clear but not significant: with 5 questions, McNemar p = 0.06 against Basic.
- The questions were written together with the feature.
- The automatic score gets these the wrong way round (Basic 100%, Hybrid 60%). Its key facts look
  for street names such as "Lane 155", which a route along the campus paths does not need. For
  routes, only reading the answers works.

Tables: [`eval/results/walk_routes/summary.md`](../eval/results/walk_routes/summary.md).

## Beyond the five questions

These five questions are part of the full evaluation (README, "Evaluation"; `eval/results/summary.md`).
Results on the 26 place and station questions (fact, multi-hop, station, suitability, multilingual,
unanswerable; the 5 route questions are counted separately above), checked by hand:

| | Traditional RAG (Basic) | GraphRAG (Hybrid) |
|---|---:|---:|
| Fully right | 15 of 26 (58%) | 24 of 26 (92%) |
| Questions only this system got fully right | 1 | 10 |
| Median answer time | 109 s | 130 s |

- The paired difference is significant (exact McNemar test, p = 0.012).
- On the 44 original questions Basic is the strongest of the original modes (80% fully right against
  66% for Local), because the corpus is small (60 chunks) and most fact questions sit in a single chunk.
- GraphRAG pays off where the question crosses sources: acronyms and aliases, department →
  building → station, and station × time.
- Global and DRIFT search were much weaker on this corpus (22% and 0% fully right) and slower
  (median 388 s and 1,603 s).
