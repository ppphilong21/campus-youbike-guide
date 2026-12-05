# 2. Ontology and conceptual modeling

File: [`ontology/campus_youbike.ttl`](../ontology/campus_youbike.ttl) (OWL 2, Turtle) and
[`ontology/shapes.ttl`](../ontology/shapes.ttl) (SHACL). Namespace `cy:` =
`http://example.org/campus-youbike/ontology#`. Size: 45 classes, 16 object properties, 16 datatype
properties, 369 triples.

The ontology was designed before the KG was built, from the competency questions in
[section 1](01_problem_and_data.md) (Noy and McGuinness, *Ontology Development 101*): every class
and relation below is needed by at least one question.

![Ontology overview](img/ontology_overview.png)

One-page view of the ontology: the main classes with their is-a links, the object properties
(domain → range) with their characteristics, the key datatype properties, and the reused vocabulary
term for each class. Editable version: [`diagrams/ontology_overview.drawio`](diagrams/ontology_overview.drawio).

## Core concepts and class hierarchy

![Class hierarchy](img/ontology_hierarchy.png)

Nine top classes, pairwise disjoint (`owl:AllDisjointClasses`), plus `ExtractedEntity` for the
nodes the LLM extracted (section 3), which is kept outside the disjointness axiom on purpose: an
extracted node may carry a wrong type, and that is what the axiom is used to detect.

| Top class | Why it exists | Subclasses |
|---|---|---|
| `Place` | Anything a rider walks to or from | `Campus`, `District`, `Road`, `Gate`, `Landmark` (`NeighbourPlace`), `Room`, `Building` (`AcademicBuilding`, `AdministrationBuilding`, `ResearchBuilding`, `PublicBuilding`, `Dormitory`), `Facility` (`SportsFacility`, `ParkingFacility`, `DiningFacility`, `SecurityPost`, `ServiceFacility`), `TransportStop` (`YouBikeStation`, `BusStop`), `VirtualPoint` |
| `OrganizationUnit` | Students ask about departments, not buildings ("near CSIE") | `AcademicUnit` (`College`, `Department`, `GraduateInstitute`, `Program`), `AdministrativeUnit` (`Office`, `Center`, `Association`) |
| `Service` | The YouBike system and its functions | (instances) |
| `Policy` | Rules, fees and payment | `Rule`, `Fee`, `PaymentMethod` |
| `ScreenMessage`, `Operation`, `Cause`, `ServiceChannel` | What a message on the bike's screen means, when it appears, why, and whom to call | (instances) |
| `UserGroup` | Rules differ for members, one-time users, foreign visitors | (instances) |

A second set of disjoint classes inside `Place`: `Building`, `Gate`, `YouBikeStation`, `BusStop`,
`VirtualPoint`, `Road`, `District`, `Campus`.

**Level of abstraction.** Building subclasses follow the categories of the official campus map, so
every map entry has exactly one class. We did not model floors or rooms in detail (no question needs
them), and we kept `Facility` separate from `Building` because a cafeteria or a parking lot can sit
inside or beside a building. `VirtualPoint` is a `Place` because each panorama is taken at one spot
on a path; this is what lets the 360° tour become a walkway graph.

## Relations and properties

![Object properties](img/ontology_relations.png)

| Object property | Domain → range | Characteristics | Source of the facts |
|---|---|---|---|
| `locatedIn` | Place → Place | transitive; ⊑ `schema:containedInPlace` | campus map, station district |
| `housedIn` | OrganizationUnit → Building | inverse `hosts` | map legend |
| `nearestStation` | Place ∪ OrganizationUnit → YouBikeStation | property chain `housedIn ∘ nearestStation` | computed from coordinates |
| `nearestGate` | Place → Gate | | computed from coordinates |
| `landmarkNear` | YouBikeStation → Place | | nearest campus place of each station |
| `partOfSystem` | YouBikeStation → Service | | |
| `linksTo` | VirtualPoint → VirtualPoint | symmetric | iStaging hotspots |
| `shows` | VirtualPoint → Place | inverse `shownIn` | where each panorama stands |
| `stationAt` | VirtualPoint → YouBikeStation | ⊑ `shows` | panoramas taken at a station |
| `shownDuring` | ScreenMessage → Operation | | Taipei DOT FAQ |
| `possibleCause` | ScreenMessage → Cause | | Taipei DOT FAQ |
| `contactChannel` | ScreenMessage → ServiceChannel | | Taipei DOT FAQ |
| `refersTo` | ExtractedEntity → (curated instance) | ⊑ `skos:exactMatch` | entity resolution |
| `relatedTo` | ExtractedEntity → ExtractedEntity | symmetric | GraphRAG relationships |

`Policy` (rules, fees, payment) and `UserGroup` have no curated table: their instances come from the
extraction (types RULE, FEE, PAYMENT_METHOD, USER_GROUP), and they are connected by the extracted
`relatedTo` relationships. A typed property such as "rule applies to user group" was left out
because the text yields only three such relationships.

| Datatype property | Type | Meaning, and the field it comes from (GBFS name) |
|---|---|---|
| `geo:lat`, `geo:long` (reused) | `xsd:decimal` | coordinates (GBFS `lat`, `lon`) |
| `rdfs:label` (`@en`, `@zh`), `skos:altLabel` (reused) | string | names and aliases |
| `cy:code` | `xsd:string` | building code (IB, T4, …) |
| `cy:mapNumber` | `xsd:integer` | number on the campus map |
| `cy:stationNo` | `xsd:string` | YouBike `sno` (GBFS `station_id`), exactly one per station |
| `cy:address` | `xsd:string` | YouBike `aren` (GBFS `address`) |
| `cy:capacity` | `xsd:nonNegativeInteger` | YouBike `tot` (GBFS `capacity`); empty in our station extract, so not stored yet |
| `cy:bikesAvailable`, `cy:docksAvailable` | `xsd:nonNegativeInteger` | live, not stored: YouBike `sbi`, `bemp` (GBFS `num_bikes_available`, `num_docks_available`) |
| `cy:inService` | `xsd:boolean` | live, not stored: YouBike `act` (GBFS `is_renting`, `is_returning`) |
| `cy:distanceToNearestStation`, `cy:distanceToNearestGate` | `xsd:integer` | metres, straight line |
| `cy:tourUrl` | `xsd:anyURI` | iStaging link `?index=N` |
| `cy:meaning`, `cy:whatToDo` | string | screen message explanation |
| `cy:phone` | string | customer service number |
| `cy:extractedType`, `cy:degree` | string, integer | provenance of extracted entities |

## Rules, constraints and inference

| # | Axiom | Kind | Effect in the KG (`python scripts/build_kg.py`) |
|---|---|---|---|
| R1 | `linksTo` is `owl:SymmetricProperty` | symmetric | each hotspot is stored once; the reasoner adds the 12 reverse links, so routes work both ways |
| R2 | `hosts owl:inverseOf housedIn` (and `shownIn` of `shows`) | inverse | 73 `hosts` and 34 `shownIn` facts added |
| R3 | `locatedIn` is `owl:TransitiveProperty` | transitive | 67 new facts, e.g. every building `locatedIn` Daan District (building → campus → district) |
| R4 | `nearestStation owl:propertyChainAxiom (housedIn nearestStation)` | property chain | 73 organization units get their nearest station |
| R5 | `owl:AllDisjointClasses` (top classes; and Building, Gate, YouBikeStation, …) | disjointness | finds 33 extraction errors (section 3) |
| R6 | `YouBikeStation ⊑ (stationNo exactly 1 xsd:string)` | qualified cardinality | checked closed-world by SHACL |
| S1–S5 | SHACL shapes: one station number (pattern `5001` + 5 digits) and one lat/long near Taipei per station; exactly one `housedIn` building per unit; every panorama has a tour link and at least one hotspot; every screen message has an operation, a meaning and two labels | constraints | curated KG conforms; a copy with one edge written the wrong way round fails |

The reasoner (OWL 2 RL, `owlrl`) adds 4,495 triples to the 1,765 asserted ones, including 322 new
class memberships from the hierarchy.

**Example of a new fact inferred from the rules.**

```
asserted:  r:unit_department_of_mechanical_engineering  cy:housedIn       r:e1 .
asserted:  r:e1   cy:nearestStation  r:station_500101024 .     # NTUST(Main Gate), 157 m, computed
rule R4:   housedIn ∘ nearestStation ⊑ nearestStation
inferred:  r:unit_department_of_mechanical_engineering  cy:nearestStation  r:station_500101024 .
also:      r:e1 cy:hosts r:unit_department_of_mechanical_engineering .        (R2)
           r:e1 cy:locatedIn r:Daan_District .                                 (R3, via r:NTUST)
           r:e1 a cy:Building , cy:Place .                                     (subclass of AcademicBuilding)
```

No document states "the Department of Mechanical Engineering should use the Main Gate station"; the
fact exists only after the rule joins the map legend with the computed distances. It answers CQ1.

**Example of a constraint catching an error.** In a copy of the KG, the edge
`unit_department_of_mechanical_engineering cy:housedIn e1` is replaced by `e1 cy:housedIn
unit_department_of_mechanical_engineering`. RDFS alone would quietly infer that the building is an
organization unit; the SHACL shape reports "An organization unit is housed in exactly one building
(is the edge reversed?)" ([`kg/shacl_report.txt`](../kg/shacl_report.txt)).

## Reuse and alignment

**Why reuse.** Three reasons, each tested in the KG:

1. **Other tools understand our data.** An application that knows schema.org but not our
   ontology still finds our buildings, stations and departments (query Q8 below).
2. **Our data joins open data.** Station fields line up with the open bike-share standard (GBFS),
   and our district, university and bike system are linked to Wikidata and DBpedia (query Q9).
3. **We design only what is new.** We did not reinvent coordinates, labels, places or
   organisations; our own classes cover only what no standard describes: the campus layer
   (gates, units, nearest station), the 360° tour and the on-bike screen messages.

**What we reused, and how** (all in [`ontology/campus_youbike.ttl`](../ontology/campus_youbike.ttl),
except the instance links, which `scripts/build_kg.py` adds):

| Vocabulary | Reused terms | How |
|---|---|---|
| schema.org | `Place`, `Organization`, `Residence`, `SportsActivityLocation`, `ParkingFacility`, `FoodEstablishment`, `BusStop`, `Service`, `ContactPoint`, `Audience`, `PriceSpecification`, `PaymentMethod` | `rdfs:subClassOf`: 12 of our 45 classes have a schema.org superclass, and the other place and unit classes inherit one through `Place` and `OrganizationUnit` |
| schema.org | `containedInPlace`, `address`, `telephone`, `url` | `rdfs:subPropertyOf` for `locatedIn`, `address`, `phone`, `tourUrl` |
| schema.org | `CollegeOrUniversity`, `AdministrativeArea`, `LandmarksOrHistoricalBuildings` | `skos:closeMatch` for `Campus`, `District`, `Landmark` (close in meaning, but not a strict subclass) |
| W3C Basic Geo (WGS84) | `geo:lat`, `geo:long` | used directly for every place and station |
| SKOS, RDFS | `rdfs:label` (`@en`, `@zh`), `skos:altLabel`, `skos:exactMatch` | names in two languages and 298 aliases; `refersTo` ⊑ `skos:exactMatch` |
| W3C PROV-O | `prov:Entity` | `ExtractedEntity` ⊑ `prov:Entity`: an LLM-extracted node is a derived artefact, kept apart from the curated facts |
| GBFS v2.3 (MobilityData) | station fields `station_id`, `lat`, `lon`, `address`, `capacity`, `num_bikes_available`, `num_docks_available`, `is_renting`, `is_returning` | field-by-field mapping in the datatype table above. GBFS defines JSON field names but no RDF IRIs, so the mapping is written in `rdfs:comment` and here |
| OpenStreetMap | tag `amenity=bicycle_rental`; node IRIs | `YouBikeStation skos:closeMatch` the tag; `rdfs:seeAlso` from a station to its OSM node (1 of 17 stations so far: NTUST(Back Gate)) |
| Wikidata, DBpedia | `wd:Q252951`; `dbr:Daan_District,_Taipei`, `dbr:National_Taiwan_University_of_Science_and_Technology`, `dbr:YouBike` | `owl:sameAs` from our instances for Daan District, NTUST and the YouBike system |

**What we added** (no existing vocabulary covers these):

| New terms | Why |
|---|---|
| `Gate`, `nearestGate`, `nearestStation` (with its property chain), `landmarkNear`, `distanceToNearestStation` | the campus layer: which exit and which station serve a place. GBFS knows stations but not campuses; schema.org knows places but not "nearest station" |
| `OrganizationUnit` subclasses, `housedIn` / `hosts` | students ask about departments ("near CSIE"), and the map legend places units in buildings |
| `VirtualPoint`, `linksTo`, `shows`, `stationAt`, `tourUrl` | the iStaging 360° tour as a walkway graph |
| `ScreenMessage`, `Operation`, `Cause`, `ServiceChannel` and their properties | messages on the YouBike 2.0 screen (Taipei DOT FAQ) |
| `ExtractedEntity`, `refersTo`, `relatedTo`, `extractedType` | linking the LLM-extracted graph to the curated KG |

**Evidence that the alignment works.** No instance in our data is typed with a schema.org class;
the reasoner derives these types from the `rdfs:subClassOf` links (query Q8 in
[`kg/query_results.md`](../kg/query_results.md)):

| schema.org class | Curated instances |
|---|---:|
| `schema:Place` | 100 |
| `schema:Organization` | 73 |
| `schema:Residence` | 9 |
| `schema:SportsActivityLocation` | 7 |
| `schema:ParkingFacility` | 6 |
| `schema:FoodEstablishment` | 4 |
| `schema:BusStop` | 2 |
| `schema:ContactPoint`, `schema:Service` | 1 each |

Query Q9 lists the five links from curated instances to Wikidata, DBpedia and OpenStreetMap.

## Ontology diagram and ontology-to-KG mapping

Diagrams, each with an editable draw.io file in [`docs/diagrams/`](diagrams):

| Diagram | Shows | Files |
|---|---|---|
| Overview (top of this page) | main classes, is-a, object properties, key datatype properties, reused terms | `img/ontology_overview.png`, `diagrams/ontology_overview.drawio` |
| [Class hierarchy](img/ontology_hierarchy.png) | all 45 classes and their schema.org superclasses | `img/ontology_hierarchy.png`, `diagrams/ontology_hierarchy.drawio` |
| [Object properties](img/ontology_relations.png) | all 16 object properties, domain → range, with their characteristics | `img/ontology_relations.png`, `diagrams/ontology_relations.drawio` |

The hierarchy and property diagrams are drawn from the Turtle file itself (`python scripts/draw_diagrams.py`),
so they always match the ontology; `python scripts/make_drawio.py` converts them to draw.io.

**Curated data → ontology** (`scripts/build_kg.py`):

| Data file and field | Becomes |
|---|---|
| `buildings.csv` row | instance `r:<id>`, class from `category` (academic → `AcademicBuilding`, gate → `Gate`, parking → `ParkingFacility`, neighbour → `NeighbourPlace`, …; shuttle stops → `BusStop`) |
| `name`, `name_zh`, `aliases`, `code`, `map_no`, `lat`/`lng`, `description` | `rdfs:label@en`, `rdfs:label@zh`, `skos:altLabel`, `cy:code`, `cy:mapNumber`, `geo:lat`/`geo:long`, `rdfs:comment` |
| (every campus place) | `cy:locatedIn r:NTUST`; computed `cy:nearestStation`, `cy:nearestGate` and distances |
| `campus_units.csv` row | `r:unit_<name>`, class from `unit_type` (department → `Department`, centre → `Center`, …); `building_id` → `cy:housedIn`; rooms → `Room` + `cy:locatedIn` |
| `stations_campus.csv` row | `r:station_<sno>` a `YouBikeStation`; `sno` → `cy:stationNo`; `sna`/`snaen` → labels; `aren` → `cy:address`; `sareaen` → `cy:locatedIn` district; `nearest_place` → `cy:landmarkNear` |
| `walkway_nodes.csv` / `walkway_edges.csv` | `r:A01` … a `VirtualPoint`; `tour_url` → `cy:tourUrl`; `shows` → `cy:shows`; `sno` → `cy:stationAt`; each edge → `cy:linksTo` |
| `screen_messages.csv` | `r:msg_<id>` a `ScreenMessage`; `operation` → `cy:shownDuring`; `causes` → `cy:possibleCause`; `contact` → `cy:contactChannel`; `meaning`, `what_to_do` |
| YouBike live API `sbi`, `bemp`, `act` | `cy:bikesAvailable`, `cy:docksAvailable`, `cy:inService` at question time (shown on station cards, not stored) |

**Worked example: one row of `data/stations_campus.csv` becomes one instance.**

```
sno=500101027, sna=YouBike2.0_臺灣科技大學後門, snaen=YouBike2.0_NTUST(Back Gate),
sareaen=Daan Dist., aren=Aly. 68， Ln. 41， Sec. 4， Keelung Rd., lat=25.011820, lng=121.541650,
nearest_place=Haoyang Experimental Building
```

```turtle
r:station_500101027 a cy:YouBikeStation ;                       # class from the file
    cy:stationNo "500101027" ;                                  # sno       (GBFS station_id)
    rdfs:label "NTUST(Back Gate)"@en , "臺灣科技大學後門"@zh ;   # snaen, sna (prefix removed)
    cy:address "Aly. 68， Ln. 41， Sec. 4， Keelung Rd."@en ;      # aren      (GBFS address)
    geo:lat 25.011820 ; geo:long 121.541650 ;                   # lat, lng  (GBFS lat, lon)
    cy:locatedIn r:Daan_District ;                              # sareaen -> district instance
    cy:landmarkNear r:haoyang ;                                 # nearest_place -> place instance
    cy:partOfSystem r:YouBike_Taipei ;                          # every station
    rdfs:seeAlso <https://www.openstreetmap.org/node/8256951697> .   # OSM node (alignment)
```

After reasoning, the same station is also a `cy:TransportStop`, a `cy:Place` and a `schema:Place`,
and it is `cy:locatedIn` Daan District, which `owl:sameAs` `wd:Q252951`.

**GraphRAG entity types → ontology classes** (the extraction prompt's `entity_types` in
`graphrag/settings.yaml`; stray types the 4B model invented are mapped too):

| Extracted type | Class | Extracted type | Class |
|---|---|---|---|
| YOUBIKE_STATION, YOBIKE_STATION | `YouBikeStation` | DEPARTMENT | `Department` |
| BUILDING | `Building` | OFFICE | `Office` |
| DORMITORY | `Dormitory` | PROGRAM | `Program` |
| GATE | `Gate` | SERVICE, BICYCLE | `Service` |
| ROAD | `Road` | RULE, LIMIT | `Rule` |
| DISTRICT | `District` | FEE, FEES | `Fee` |
| LANDMARK | `Landmark` | PAYMENT_METHOD | `PaymentMethod` |
| FACILITY | `Facility` | USER_GROUP | `UserGroup` |
| PARKING | `ParkingFacility` | BUS_STOP | `BusStop` |
| SECURITY_POST | `SecurityPost` | | |
