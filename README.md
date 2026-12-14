# Campus YouBike Guide (NTUST)

A question answering assistant that helps students choose a YouBike station around the
Taiwan Tech campus. Knowledge comes from GraphRAG over a small campus corpus, running on a
local model through Ollama on a CPU laptop. Live bike counts come straight from the Taipei
YouBike API and never pass through the language model.

Final project for *Data Mining and Knowledge Discovery* (NTUST, 115-1).

**Research question.** On a small, place-centred corpus, does a knowledge graph (GraphRAG)
answer campus mobility questions better than plain vector RAG, and does adding computed
distances and live data (Hybrid) help further, when everything runs on a local 4B model?

## Project report

| Section | Document | Main files |
|---|---|---|
| 1. Problem, contributions, dataset | [docs/01_problem_and_data.md](docs/01_problem_and_data.md) | `scripts/dataset_stats.py`, `kg/dataset_stats.json` |
| 2. Ontology and conceptual modelling | [docs/02_ontology.md](docs/02_ontology.md) | `ontology/campus_youbike.ttl`, `ontology/shapes.ttl` |
| 3. KG construction and GraphRAG | [docs/03_kg_and_graphrag.md](docs/03_kg_and_graphrag.md) | `scripts/build_kg.py`, `scripts/query_kg.py`, `kg/` |
| 4. RAG vs GraphRAG (five questions) | [docs/04_rag_vs_graphrag.md](docs/04_rag_vs_graphrag.md) | `scripts/rag_vs_graphrag.py`, `eval/results/rag_vs_graphrag_5.md` |
| 5. Graph ML on the KG | [docs/05_graph_ml.md](docs/05_graph_ml.md) | `scripts/graph_ml.py`, `kg/graph_ml.md` |

Every diagram and chart in these documents has an editable draw.io version in `docs/diagrams/`
(open it at https://app.diagrams.net or in the draw.io desktop app).

![Architecture](docs/img/architecture.png)

## How it works

```
campus map, building and gate texts, YouBike FAQ, station profiles (47 files)
        │  graphrag index (qwen3:4b-instruct + bge-m3 through Ollama)
        ▼
knowledge graph: 348 entities, 453 relationships, 37 communities with reports
        │
question ──► Basic | Local | Global | DRIFT | Hybrid ──► answer with citations
                                                │
             Hybrid: place in the question ─► nearest stations by coordinates
                                            ─► live counts from the YouBike API (shown in cards, not given to the model)
```

- **Basic**: vector search over text chunks, no graph (the traditional RAG baseline).
- **Local**: entities that match the question, their neighbours, linked text chunks and community reports.
- **Global**: map-reduce over community reports, for overview questions.
- **DRIFT**: a Global primer followed by Local follow-up questions.
- **Hybrid** (this project): recognises the campus place in the question, computes the three nearest
  stations from coordinates, adds them to a Local search, and shows live station cards and a map.
- **Hybrid v2, graph route** (this project, `app/graph_route.py`): starts from the places named in the
  question and follows paths place → gate → station on two graphs. A campus layer built by code
  gives exact facts (distances, nearest gates, where each station is marked, and what the bike-count
  snapshots show at the time asked, with the number of snapshots behind it; an hour that was never
  sampled is reported as unknown). The GraphRAG graph gives the
  relationships on paths of up to three steps between the place, the gates and the candidate
  stations, filtered by entity type from the schema, with hub entities skipped, plus the source
  text behind them. The model must cite facts, relationships and sources, and explains why a
  station suits the question, not only which one is nearest.
- **Walking routes** (`app/walk_route.py`): the 13 panoramas of the 360° campus tour are the nodes of
  a walkway graph and its hotspot links are the edges (`data/walkway_nodes.csv`, `walkway_edges.csv`,
  built by `scripts/make_walkway.py`). For "how do I get from IB to TR?", Hybrid v2 joins both places
  to the walkway graph (at the panorama that shows the place when that adds at most 40 m, else at
  the nearest one), finds the shortest path (Dijkstra) and gives it to the model as a fact to put
  into words. The app draws the route on the map, links each step to its 360° view and offers
  "Walk it in 360°", which opens the tour next to the start place. Questions without route words
  are not affected.
- **Your location**: when the page opens, the browser asks whether to share the location (it works
  on localhost or https). Once allowed, Hybrid v2 starts from it when the question names no place or
  says "here". The location button sits next to the mode menu and shows the nearest campus place
  ("Around …" when the browser reports an error wider than 60 m). Its menu lets the user type the
  building they are in when the position is off, ask the device again, or stop using the location.

## Quick start (Windows 11, PowerShell)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull bge-m3
python -m streamlit run app/streamlit_app.py
```

The finished index (`graphrag/output/`) is in the repository, so the app runs without indexing.
To rebuild it: `graphrag index --root graphrag` (about 6 hours on a CPU laptop; see the timings below).

## Pipeline

| Step | Command | Output |
| --- | --- | --- |
| Place coordinates | `python scripts/georef.py` | lat, lng in `data/buildings.csv` |
| Campus stations | `python scripts/fetch_stations.py --radius 300` | `data/stations_campus.csv` |
| Bike count history | `scripts/snapshot.py` on the laptop while it was awake, and on GitHub Actions (`.github/workflows/snapshot.yml`, asked for every 15 min; GitHub has started it only 1 to 4 times a day since 24 Nov) | `data/raw/snapshots.csv` (copy on main: 17 Nov to 5 Dec; the Actions log is on the `snapshots` branch) |
| Campus text | `python scripts/make_building_docs.py` | `graphrag/input/*.txt` |
| Station text | `python scripts/make_station_profiles.py --date 2026-11-18` | `graphrag/input/station_*.txt` |
| Index | `graphrag index --root graphrag` | `graphrag/output/` |
| Index timings | `python scripts/cache_report.py graphrag --calls` | calls, tokens, minutes per step |
| One query | `python app/graph_query.py local "your question"` | answer and timing |
| Debug one question | `python scripts/debug_retrieval.py graphrag "your question"` | what local search retrieved |
| App | `python -m streamlit run app/streamlit_app.py` | demo at http://localhost:8501 |
| Evaluation | `python eval/run_eval.py --plan full`, then `python eval/score_eval.py ...` | `eval/results/` |
| Hybrid v2 evaluation | `python eval/run_eval.py --plan route` | `eval/results/route.jsonl` |
| Hybrid v2 ablation | `python eval/run_eval.py --plan route_ablation` | `eval/results/h2_nograph.jsonl`, `h2_nofacts.jsonl` |
| Walking route evaluation | `python eval/run_eval.py --plan walk` | `eval/results/walk.jsonl` |
| Walkway graph | `python scripts/make_walkway.py` | `data/walkway_nodes.csv`, `walkway_edges.csv` |
| Graph quality | `python scripts/graph_quality.py` | `eval/results/graph_quality.md` |
| Recorded demo answers | `python scripts/cache_demo.py` | `data/demo_cache/*.json` |

`graphrag/settings.yaml` is set up for Ollama on a CPU laptop: `qwen3:4b-instruct-2507-q4_K_M`
(the plain `qwen3:4b` tag keeps thinking even with `think: false`), `bge-m3` embeddings, one
request at a time, chunks of 400 tokens, at most 3,000 output tokens per call, `seed: 42`,
`use_lcc: false` (keeps small graph components such as fee entities searchable) and a lighter
DRIFT (2 primer folds, depth 1, 3 follow-ups). The entity types and the extraction prompt in
`graphrag/prompts/extract_graph.txt` are adapted to the campus domain (16 entity types).

## Ontology and knowledge graph

- **Ontology** (`ontology/campus_youbike.ttl`, OWL 2, Turtle): 45 classes in an is-a hierarchy
  (`Place` ⊃ `Building`, `Gate`, `TransportStop` ⊃ `YouBikeStation`, …; `OrganizationUnit`;
  `Policy`; `VirtualPoint` for the 360° panoramas; `ScreenMessage`; …), 16 object properties with
  domain and range, 16 datatype properties, and rules: symmetric `linksTo`, `hosts` inverse of
  `housedIn`, transitive `locatedIn`, the chain `housedIn ∘ nearestStation ⊑ nearestStation`,
  disjoint classes and a cardinality on `stationNo`. It is aligned with schema.org, W3C Basic Geo,
  SKOS, W3C PROV-O and the GBFS bike-share standard, and the KG links to Wikidata, DBpedia and
  OpenStreetMap. `ontology/shapes.ttl` holds SHACL shapes for the data.
  Details, diagram and mapping tables: [docs/02_ontology.md](docs/02_ontology.md).
- **Knowledge graph** (`kg/`): the curated tables become an RDF graph (204 instances, 1,765
  triples). The 348 entities that GraphRAG extracted are linked to it by entity resolution
  (192 links; 40 duplicate names merged into 30 instances). An OWL 2 RL reasoner adds 4,495 triples, and the
  disjointness axioms flag 33 extraction type errors.

| Step | Command | Output |
| --- | --- | --- |
| Build, reason, validate, resolve | `python scripts/build_kg.py` | `kg/campus_kg.ttl`, `kg/campus_kg_full.ttl`, `kg/entity_resolution.csv`, `kg/kg_stats.json`, `kg/shacl_report.txt`, `kg/kg_view.json` (for the app's Ontology and Campus KG tabs, via `scripts/export_kg_view.py`) |
| Example SPARQL queries | `python scripts/query_kg.py` | `kg/query_results.md` |
| Graph analytics | `python scripts/graph_ml.py` | `kg/graph_ml.json`, `kg/graph_ml.md`, `docs/img/graph_ml_*.png` |
| Dataset statistics | `python scripts/dataset_stats.py` | `kg/dataset_stats.json` |
| Diagrams (needs Graphviz) | `python scripts/draw_diagrams.py` | `docs/img/ontology_*.png`, `architecture.png` |
| Editable diagrams (needs Graphviz) | `python scripts/make_drawio.py` (after the two above) | `docs/diagrams/*.drawio` |
| RAG vs GraphRAG table | `python scripts/rag_vs_graphrag.py` | `eval/results/rag_vs_graphrag_5.md` |

These scripts read the data files and the existing index; they do not call the model and take
under a minute in total.

## The app

- **Ask**: a question box with a retrieval-mode menu (with the measured time of each mode; Hybrid v2,
  shown as **Hybrid** in the menu, is the default and replaces the first Hybrid, which is kept only
  for the evaluation) and the user's location next to it; the place asked about (where it is, the departments and offices
  inside from `data/campus_units.csv`, a photo when `data/place_photos.csv` has one, and the Tour A
  panorama that shows it); the walking route; the nearest station with live
  bikes and free docks, a campus map, backup stations, the answer with its citations, "How this
  answer was found" (the part of the graph the model saw) and the sources.
- **Knowledge graph** page, background for curious users, in five tabs:
  - *Ontology*: classes and hierarchy (interactive), relations and attributes (tables), rules with
    the facts the reasoner added and the CSIE → T4 → station example, shared vocabularies with
    live SPARQL evidence (Q8, Q9), the overview diagram, the data-to-KG mapping and one CSV row
    with its triples.
  - *Knowledge graph & GraphRAG*: the architecture; how the KG is built (extraction, entity
    resolution, type errors, all 348 extracted entities); the interactive KG (arrows from domain to
    range; dashed orange = inferred; dotted = GraphRAG names; colour by class or nearest station)
    with a **SPARQL editor** (nine examples, run on the KG with or without reasoning, results as a
    table, CSV download and a graph); the steps of a multi-hop answer, with buttons that ask the
    example questions.
  - *RAG vs GraphRAG*: the five-question table and why each side wins or loses.
  - *Graph ML*: the methods, what the graphs tell us, limitations and next steps.
  - *GraphRAG graph*: the graph extracted from text, coloured by entity type or by community, with
    a focus mode and entity details.
  - Every picture zooms (buttons, mouse wheel, drag, full screen).
- 360° links: every Tour A panorama has its iStaging link in `data/walkway_nodes.csv` (`tour_url`,
  `?index=N` for panorama A0N). Each walkway step and each place card opens its panorama; a place
  card uses the panorama whose `shows` column names the place, else the nearest one within 60 m.
  Station cards lead the user to the station in the tour: "Walk there in 360°" opens the tour at
  the panorama of the place in the question (or the user's location) and lists the panoramas to
  click through to the station (A02, A08 or A13), so the walk starts with a view of where the
  question starts. A station outside the tour points to the nearest station that is in it. These
  links change only the buttons, not the facts given to the model. Without a start place, a
  station card opens its own panorama; a link in `data/virtual_tours.csv`
  (`station_id,station_name,tour_url`), if that file exists, takes its place.
- **Screen messages and return problems**: questions such as "My YouBike screen says Out of service
  when I tap my card. Why?" or "I returned the bike but it was not locked" are answered by Hybrid
  from `data/screen_messages.csv` (13 messages from the Taipei Department of Transportation FAQ:
  meaning, possible causes, what to do, customer service number) and
  `graphrag/input/faq_screen_messages_and_return_problems.txt`, which Hybrid reads directly
  (`app/policy.py`). A station that the live API marks as out of service gets a warning on its
  card. The other modes see the FAQ file only after the index is updated (`graphrag update --root graphrag`).
- **Recorded answers for a live demo**: open the app as http://localhost:8501/?recorded=1 and the
  questions recorded beforehand with `scripts/cache_demo.py` are answered at once, with live station
  counts (an answer takes 1.5 to 4 minutes on the CPU laptop); the bar under the question box says
  "Recorded answers on". Without a connection to the YouBike API the cards say "No live data" instead
  of showing the counts saved at recording time. Other questions are answered by the model as usual.
- **Screen messages** (Hybrid): a question about a message on the bike's screen ("Out of service",
  "Tap the IC card again", a failed return, ...) shows a card with what the message means, its causes and
  what to do. "How this answer was found" draws the same message in the campus KG, like the graph of a
  place question: `ScreenMessage` -shownDuring-> `Operation`, -possibleCause-> `Cause`,
  -contactChannel-> `ServiceChannel` (thick: the facts given to the model), and the other messages linked to
  the same nodes (thin dashed), read from `kg/kg_view.json`. The answer itself is unchanged, so the
  evaluation is not affected.
- **What the answer shows**: the mode and the place recognised; not the answer time (it is measured in
  the evaluation and logged to `notes/query_log.csv`) and not the notes about how the answer was
  produced (no place recognised, answered from the screen-message data), which stay in the result.
- **Demo questions**: the four questions suggested in the sidebar are the ones of the demo video, in
  order: the station nearest to the Library, a station at a given hour (the Gymnasium at 5:30 pm,
  with a backup), a walking route (Library → Back Gate, with 360° views) and a screen message (Out of
  service). Tour A covers only three paths from the Main Gate, so the three questions that lead a
  360° tour start and end at photographed places, and together walk all three paths: Library (A03) →
  Main Gate station (A02); Gymnasium / Cancer Center station (A13) → Main Gate station; Library →
  Back Gate (A07) → Back Gate station (A08). The Knowledge graph tab keeps the multi-hop question
  (CSIE → T4 → nearest station, also inside Tour A) with the last three. Both lists are at the top
  of `app/streamlit_app.py` (`DEMOS`, `MULTI_HOP`), and all five questions are at the top of
  `data/demo_questions.txt`, so `scripts/cache_demo.py` records them.
- **Only what was asked**: a question about stations or bikes (the words that also make Hybrid answer
  in the Station / Why / Backup shape) gets the station card and map in front. A question about a
  place or a route gets the place card, the walking route and its map, and the nearest stations
  folded into "Nearest YouBike stations".
- **Text on screen**: the Knowledge graph page shows parts of the report in `docs/`, without the file
  names, commands and links to other files that the report has for readers of the repository; a
  reference to another section names the tab that shows it.

## Evaluation

44 questions with reference answers (`eval/questions.csv`): 12 fact, 12 multi-hop, 6 global,
6 station, 4 unanswerable, 4 multilingual (Vietnamese, Chinese). Eight suitability questions
(R01–R08: "which station should I use, and why", often at a given time) were added for Hybrid v2;
their answers need the gate, the station's shortage hours or a backup station. All 335 answers were checked by hand
(right, partly right, wrong): 242 in the main comparison, the Local ablation and the first Hybrid v2 run,
and 93 in the runs of 4 December (Hybrid v2 again and its ablation, walking routes). An automatic key-fact
score is reported next to the hand labels.
Details: `eval/README.md`; tables and charts: `eval/results/summary.md`, `summary.html`.

| Mode | Answers | Fully right (by hand) | Median seconds |
| --- | ---: | ---: | ---: |
| Basic (vector RAG) | 44 | **80%** | **93** |
| Local (GraphRAG) | 44 | 66% | 237 |
| Hybrid (Local + distances) | 44 | 73% | 244 |
| Global | 18 (multi-hop, global) | 22% | 388 |
| DRIFT | 6 (global) | 0% | 1603 |

Ablation on the same 18 multi-hop and station questions, no re-indexing:

| Change | Fully right | Median seconds |
| --- | ---: | ---: |
| Local, default | 50% | 234 |
| Local without community reports | **67%** | 266 |
| Local with `qwen3:8b` writing the answer | 50% | 340 |

Hybrid v2 (graph route) on the 18 questions where a campus place is recognised, plus the 8
suitability questions answered by all four modes:

| Mode | 18 place questions | 8 suitability questions | All 26 | Median seconds (26) |
| --- | ---: | ---: | ---: | ---: |
| Basic | 72% | 25% | 58% | 109 |
| Local | 56% | 12% | 42% | 261 |
| Hybrid | 72% | 38% | 62% | 255 |
| **Hybrid v2** | **89%** | **100%** | **92%** | **130** |

Hybrid v2 prompts are about 4,000 tokens (median, instructions included), while Local search fills a
data context of up to 7,000 tokens (`max_context_tokens`), which is probably the main reason it is
faster. Its snapshot facts used the log up to 23 November (5 weekdays); every answer stores the
facts it was given (`facts` in `eval/results/route.jsonl`).

### How the answers were scored

- Each question has a reference answer written from the input files, its key facts (all must
  appear; spelling variants accepted) and the files that hold the answer.
- Automatic score: key facts matched in the answer text (case, hyphens, thousands separators and
  NT$ spellings normalised). It agrees with the hand labels on 86–91% of answers, but it is
  lenient with answers that quote many numbers, so the hand labels are the main result.
- Hand labels: right (1), partly right (0.5) or wrong (0), with a note for every answer that is not
  right (`eval/results/manual_labels.csv`).
- Also measured: key-fact recall, false refusals, whether the retrieved context contains the
  expected file, and seconds per answer.

### Faithfulness and groundedness

- **No invented answers to out-of-scope questions**: the 4 unanswerable questions were answered
  "not in the data" in every mode (12 of 12 for Basic, Local and Hybrid).
- **Citations**: 95–100% of answers cite the records they used (`[Data: Sources (…); Entities (…)]`).
  The app turns these into a "Sources used" list and draws the part of the graph the model saw.
- **Retrieval**: the context contained a chunk from the expected file for 90% (Basic), 88% (Local)
  and 85% (Hybrid) of the answerable questions.
- **Live numbers are grounded by design**: bike and dock counts go from the API to the station
  cards and never through the model, so the model cannot misquote them.
- **Where it fails**: a citation does not guarantee a correct claim. DRIFT invented opening hours;
  the 4B model miscalculated fees (NT$80 for a NT$40 ride); acronyms missing from the data (CSIE)
  caused false refusals (8% of answerable questions).

### Is the difference real?

Paired McNemar tests on the same questions (fully right or not):

| Comparison | Questions | Only first right | Only second right | p |
| --- | ---: | ---: | ---: | ---: |
| Basic vs Local | 44 | 10 | 4 | 0.18 |
| Basic vs Hybrid | 44 | 8 | 5 | 0.58 |
| Local vs Hybrid | 44 | 1 | 4 | 0.38 |
| Local vs Local without reports | 18 | 0 | 3 | 0.25 |
| Local vs Local with qwen3:8b | 18 | 2 | 2 | 1.00 |
| Hybrid vs Hybrid v2 | 26 | 1 | 9 | **0.02** |
| Hybrid vs Hybrid v2, place questions only | 18 | 1 | 4 | 0.38 |
| Hybrid vs Hybrid v2, suitability only | 8 | 0 | 5 | 0.06 |
| Basic vs Hybrid v2 | 26 | 1 | 10 | **0.01** |
| Hybrid v2, 23 Nov vs 4 Dec (same code, longer snapshot log) | 26 | 0 | 0 | 1.00 |
| Hybrid v2 vs Hybrid v2 without the graph context | 26 | 7 | 0 | **0.02** |
| Hybrid v2 vs Hybrid v2 without the computed facts | 26 | 4 | 1 | 0.38 |
| Basic vs Hybrid v2, walking routes | 5 | 0 | 5 | 0.06 |
| Local vs Hybrid v2, walking routes | 5 | 0 | 4 | 0.13 |

None of the differences between the GraphRAG modes and Basic on the 44 questions is significant.
Hybrid v2 is the only change with a significant gain (p < 0.05 on 26 questions), and most of it
comes from the suitability questions, which were written together with Hybrid v2 (see the
limitations). The tests are computed by `eval/score_eval.py` (section "Ablation and paired
comparisons" of each `summary.md`).

**Hybrid v2 ablation (4 December).** The same 26 questions, run again as they are, without the
graph context (relationships and source texts) and without the computed facts (`--plan
route_ablation`). Fully right answers, by hand:

| Hybrid v2 | 18 place questions | 8 suitability questions | All 26 | Median s |
| --- | ---: | ---: | ---: | ---: |
| Full (run again on 4 Dec) | 16 | 8 | 24 (92%) | 139 |
| Without the graph context | 10 | 7 | 17 (65%) | 29 |
| Without the computed facts | 15 | 6 | 21 (81%) | 119 |

**Walking routes (W01–W05, 4 December).** Fully right: Basic 0 of 5, Local 1 of 5, Hybrid v2 5 of 5
(median 119 s, 327 s and 96 s). Tables: `eval/results/hybrid2_ablation/summary.md` and
`eval/results/walk_routes/summary.md`; details in [docs/04](docs/04_rag_vs_graphrag.md).

Main findings:

1. On a corpus this small (60 chunks), vector RAG is strong: ten chunks cover a sixth of the corpus.
   Local search sometimes anchors on generic hub entities and misses the right file.
2. Hybrid is best on station questions (83% against 50%): distances come from coordinates, not the model.
3. Hybrid adds the station list to the search query, which sometimes pulls the search towards
   station entities (questions F10, L02). Searching with the original question is the next fix.
4. Community reports hurt Local search here; removing them raised accuracy from 9 to 12 of 18.
5. A larger answer model does not help: the bottleneck is retrieval, not generation.
6. All four unanswerable questions were refused in every mode (no invented answers).
7. Hybrid v2 answers all 8 suitability questions right, against 1 to 3 of 8 for the other modes.
   The others name the nearest station but miss that it is short at the time asked (R06, R07) or
   contradict themselves about it (R03). The route facts (gate, place on the map, snapshot counts
   at that hour) are computed by code, so the model only has to compare them.
8. On the 18 place questions Hybrid v2 is right on 16, including the two that Hybrid's changed
   search query broke (F10, L02). Its two misses: the units of a building reached through the
   graph but whose own file was not in the context (M04), and the model choosing the wrong
   relationship although the right one was in its context (M11).
9. The automatic score cannot tell a recommended station from a mentioned one: on the suitability
   questions it gives Hybrid 88%, the hand labels 38%. For "which one and why" questions, reading
   the answers is necessary.
10. The graph context carries the place questions: without it Hybrid v2 falls from 16 to 10 of 18
    (p = 0.03), because the model can no longer tell which building a unit is in (Language Center →
    IB, Computer Center → RB). The computed facts carry the precision of the station choice
    (distances, backups at that hour): without them 6 of 8 suitability questions instead of 8, not
    significant, because the station files in the index already state the usual shortage hours.
    The graph context is also the main cost: without it an answer takes 29 s instead of 139 s.
11. Hybrid v2 is stable: run again on 4 December with a snapshot log of 6 weekdays instead of 5, it got
    the same 24 of 26 right with the same two misses (M04, M11).
12. Walking routes need the walkway graph: Basic and Local describe streets, and to reach the Back
    Gate they lead the user past RB and T1 towards Lane 155, away from it. Hybrid v2 gives the
    shortest path on the 360° tour graph with each leg's distance, right on all 5 questions and in
    the question's language. The automatic score ranks them the other way round (Basic 100%, Hybrid
    v2 60%), because its key facts look for street names.

## Local AI deployment

Everything runs on a CPU-only Windows laptop through Ollama (about 10 tokens per second when
generating). Indexing took 205 model calls and 433,210 tokens (about 5.8 hours of model time; `python scripts/cache_report.py graphrag`).
With `seed: 42` the answers are repeatable: when Hybrid recognises no place it gives exactly the
Local answer, word for word. Choices made for the CPU: the non-thinking instruct model (the
thinking model spent thousands of tokens per call), one request at a time, 400-token chunks so
extraction answers are not cut off, and a lighter DRIFT. Even so, an answer takes 1.5 to 4 minutes,
and DRIFT about 27, which is too slow for live use; see the limitations below.

## Limitations and future work

- **Small test set**: 44 questions, one corpus, differences not significant. A larger question
  set (and a second annotator for the hand labels) would make the comparison firmer.
- **The suitability questions favour Hybrid v2**: R01–R08 were written while Hybrid v2 was being
  built, and their references use the same station files that Hybrid v2's facts come from. The
  other modes had the same files in their index, but the 100% should be read as "the design works
  on the cases it was designed for", not as a general result. New suitability questions written
  by someone else would be a fairer test.
- **Retrieval, not generation, is the weak point**: Local search can anchor on hub entities and
  Hybrid's station list changes the search query. Hybrid v2 avoids both by starting from the
  places in the question and filtering paths by entity type; its remaining retrieval gap is that
  the source text of an entity reached through the graph (M04) is not always added. Next: add the
  file of every place on the chosen path.
- **Data gaps**: common names and acronyms (CSIE, 資工系 variants) should be added to the building
  files as aliases; the corpus has no opening hours or phone numbers.
- **Community reports** add generic text to Local search on a small corpus; a smaller report
  share or none (`local_search.community_prop`) worked better here.
- **Speed on a CPU**: 4 minutes per answer is acceptable for a demo but not for daily use. A GPU,
  a shorter context (fewer than 7,000 tokens) or caching common questions would help.
- **The bike-count history is thin**: up to 22 November the log has 42 weekday snapshots on 4 days,
  only between 14:00-18:00 and 21:00-24:00, because the laptop slept at other times. A "usual
  shortage" such as Main Gate at 21:00-22:00 rests on 4 snapshots from 2 evenings. The station files
  in the index state their sample size; Hybrid v2 reads the log when a question is asked, reports the
  number of snapshots and days, calls an hour with fewer than 3 snapshots on 2 days "too few to say",
  and an hour never sampled "not known". The log on main now runs to 5 December (206 snapshots, 6
  weekdays), but still only 15:00-18:00 and 21:00-00:00 have enough snapshots. The GitHub Actions
  workflow was meant to fill the other hours every 15 minutes, but GitHub has started it only 1 to 4
  times a day since 24 November, and its log (`snapshots` branch) does not have the laptop's snapshots of
  28 November and 4-5 December. To use both: `git fetch origin snapshots`, then merge the two CSV files
  (same columns; drop duplicate rows). No re-indexing is needed.
- **The 4B model is weak at arithmetic**: fee questions could be answered by code from the fee
  table, the same way live counts are, instead of by the model.
- **The extracted graph is noisy** (`python scripts/graph_quality.py`, `eval/results/graph_quality.md`):
  24 of 348 entities (7%) got a type outside the 16 of the schema (for example `yobike station`,
  `fees`, `program`); 16 entities are written twice (`IC CARD` and `IC_CARD`, `MAIN GATE` and
  `MAIN_GATE`); 82 entities (24%) have no relationship; a few relationships are wrong ("The Main
  Gate is located on Lane 155"). The graph view shows the 7 stray types under the schema type they
  belong to (`TYPE_FIX` in `app/kg_view.py`, display only; the entity details still say what the
  model wrote). Hybrid v2 keeps the raw types, so its results stay comparable, and works around part
  of the noise with aliases and type filters. `scripts/build_kg.py` now does the clean-up outside
  the index: it maps every stray type to an ontology class, merges duplicate names by entity
  resolution and lists the type errors (section 3 of the report). Feeding this back into the
  GraphRAG index still needs a new index.
- **Walking routes cover only the photographed paths**: the walkway graph has the 13 panoramas of
  the 360° tour on two routes (Main Gate → Library → Back Gate, Library → Lane 155 → NTU Cancer
  Center station) and Keelung Road in front of the Main Gate. A place far from them gets a
  straight-line last step, which the facts say.
  Tour A was photographed on 28 Nov 2026, but the panorama positions still come from the campus
  map; the real shooting spots can replace them (`coord_source` "verified"). The route questions
  (W01–W05) were written together with the feature, so their result (5 of 5, against 0 and 1 of 5
  for Basic and Local) shows that it works, not how well it generalises.
- **Location**: browsers share the position only on localhost or https and after the user allows
  it. A laptop locates by Wi-Fi, which can be 100 m or more off (in one test from the 2nd Student
  Dormitory the browser reported ±183 m and named the T2 Cafeteria, 108 m away); a phone with GPS
  is usually within 5–20 m. Typing the building in the location menu covers the laptop case.
- **Future work**: availability forecasts per hour once the snapshot log covers a few weeks (or the
  TDX history API, which keeps station counts since June 2021); a walkway graph for the whole
  campus; a LINE bot; other campuses with the same pipeline.

## Layout

```
app/        Streamlit app (streamlit_app.py, ui.py, components/geolocation), hybrid logic, graph route
            (graph_route.py), walking routes (walk_route.py), recorded answers (demo_cache.py), graph views
data/       campus places, units, YouBike markers and stations, walkway graph, virtual tour links,
            place photos, screen messages, recorded demo answers
docs/       project report (sections 1–5), images (img/) and editable draw.io diagrams (diagrams/)
eval/       questions, evaluation runner, scorer, charts, results and hand labels
graphrag/   settings, prompts, input texts, output (the index), cache (the model's replies during indexing)
kg/         RDF knowledge graph, entity resolution, SPARQL and graph analytics results
ontology/   OWL ontology and SHACL shapes
scripts/    data preparation, KG building, queries, graph analytics, diagrams and debugging
notes/      run log and query timings
```

## Data sources

Campus places and units from the official NTUST campus map; station data from the Taipei
YouBike 2.0 open data API; FAQ, fee and rule texts summarised from the official YouBike website;
screen messages and return problems from the Taipei City Department of Transportation FAQ.
Each input file names its source on its first line. Used for coursework.
