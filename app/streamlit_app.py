"""Campus YouBike Guide: demo app.

Run from the repo folder:  python -m streamlit run app/streamlit_app.py

Views (switch at the top right):
- Ask: question box with the retrieval-mode menu and the user's location (the browser asks for it
  when the page opens), the place asked about
  (photo, nearest 360° view), the walking route on the photographed
  campus paths, nearest station with live counts and a map, the answer with its citations, the
  part of the knowledge graph it used, and its sources
- Knowledge graph: the whole graph GraphRAG built, with filters and entity details

Styles and card HTML live in ui.py; answering in hybrid.py; graph drawing in kg_view.py.
"""
import csv
import datetime as dt
import re
import sys
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

APP = Path(__file__).resolve().parent
ROOT = APP.parent
sys.path.insert(0, str(APP))
import demo_cache  # noqa: E402
import hybrid  # noqa: E402
import kg_view  # noqa: E402
import policy  # noqa: E402
import ui  # noqa: E402
import walk_route  # noqa: E402
from graph_query import GRAPHRAG_ROOT  # noqa: E402

# The browser position: an invisible component in app/components/geolocation (no extra package)
_geolocation = components.declare_component("geolocation", path=str(APP / "components" / "geolocation"))
ROUGH_M = 60  # a position reported with a wider error than this is shown as "around" a place

# The demo questions: the sidebar suggestions and the demo video use these four, in this order. Each
# is also in data/demo_questions.txt, so scripts/cache_demo.py records it for ?recorded=1.
# (question, the steps it needs)
# Tour A does not cover the whole campus (13 panoramas on three paths from the Main Gate), so the
# questions that lead a 360° tour start and end at photographed places: the Library (A03) to the Main
# Gate station (A02), the Gymnasium (A13, the Cancer Center station) with the Main Gate station as
# backup, and the Library to the Back Gate (A07), whose station is A08. Together they walk all three paths.
CSIE = ("Which YouBike station is nearest to the CSIE department?",
        "department (CSIE, an alias) → building (T4) → nearest station (91 m)")
DEMOS = [
    ("Which YouBike station is nearest to the Library, and how far is it?",
     "building → nearest gate → nearest station (75 m)"),
    ("I'm leaving the Gymnasium at 5:30 pm on a weekday. Which YouBike station is nearest, and what should I do "
     "if it has no bikes?",
     "building → nearest station → bike counts at 17:00 → backup station"),
    ("How do I walk from the Library to the Back Gate?",
     "building → panorama → path on the tour graph → panorama → gate (245 m)"),
    ("My YouBike screen says Out of service when I tap my card. Why?", "message → cause → what to do"),
]
# The Knowledge graph tab shows the questions that need several steps: the multi-hop CSIE question
# (also inside Tour A: T4 is A09, its station A02), then the last three demo questions.
MULTI_HOP = [CSIE] + DEMOS[1:]
EXAMPLES = [q for q, _ in DEMOS]
CAMPUS = {"administration", "academic", "public", "dining", "dormitory", "sports"}
VIEWS = {"Ask": ":material/chat_bubble: Ask", "Knowledge graph": ":material/account_tree: Knowledge graph"}


def log_query(res):
    """Append timing to notes/query_log.csv (used for the Local AI Deployment section)."""
    path = ROOT / "notes" / "query_log.csv"
    path.parent.mkdir(exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "mode", "seconds", "place", "question"])
        w.writerow([dt.datetime.now().isoformat(timespec="seconds"), res["mode"], f"{res['seconds']:.1f}",
                    res["place"] or "", res["question"]])


def index_folders():
    """GraphRAG folders that have a finished index, the configured one first."""
    found = []
    for p in (GRAPHRAG_ROOT, ROOT / "graphrag", ROOT / "graphrag_test"):
        p = Path(p).resolve()
        if p not in found and (p / "output" / "entities.parquet").exists():
            found.append(p)
    return found or [Path(GRAPHRAG_ROOT).resolve()]


def render_html(page, height):
    """Interactive graph page in an iframe (st.iframe in new Streamlit, components.html before)."""
    if hasattr(st, "iframe"):
        st.iframe(page, height=height)
    else:
        components.html(page, height=height)


@st.cache_resource(show_spinner="Loading the knowledge graph...")
def graph_for(root, mtime):  # mtime makes the cache reload after a new index run
    return kg_view.load_graph(root)


def load_graph(root):
    f = Path(root) / "output" / "entities.parquet"
    return graph_for(str(root), f.stat().st_mtime if f.exists() else 0)


def community_count(root, g):
    """'37' communities with reports in all levels; the graph colours use one level (16 groups)."""
    try:
        import pandas as pd
        c = pd.read_parquet(Path(root) / "output" / "communities.parquet", columns=["level"])
        return len(c), int((c["level"] == c["level"].min()).sum())
    except Exception:
        n = len(set(g["community"].values())) if g else 0
        return n, n


def index_stats(root, g):
    docs = 0
    try:
        import pandas as pd
        docs = len(pd.read_parquet(Path(root) / "output" / "documents.parquet", columns=["id"]))
    except Exception:
        pass
    if g is None:
        return [("documents", docs)]
    return [("documents", docs), ("entities", len(g["entities"])), ("relationships", len(g["relationships"])),
            (f"communities, {community_count(root, g)[1]} top-level", community_count(root, g)[0])]


def show_map(res, height=360):
    """Recognised place, nearest stations with live counts, and the rest of campus faintly."""
    import pydeck as pdk

    points, lines, labels = [], [], []
    for b in hybrid.buildings():
        if b["lat"] is not None and b.get("category") in CAMPUS:
            points.append({"name": b["name"], "info": "Campus building", "lat": b["lat"], "lng": b["lng"],
                           "color": [134, 150, 170, 110], "radius": 5})
    near = {c["sno"] for c in res["stations"]}
    for s in hybrid.campus_stations():
        if s["sno"] not in near:
            points.append({"name": hybrid._short(s["snaen"] or s["sna"]) + " station", "info": "Other YouBike station",
                           "lat": float(s["lat"]), "lng": float(s["lng"]), "color": [255, 157, 25, 110], "radius": 7})
    place = res.get("place_coords")
    walk = res.get("walk")
    nodes = walk_route.graph()[0]
    paths, route_pts = [], []
    if walk:
        pts = [walk["origin_pt"]] + [(nodes[n]["lat"], nodes[n]["lng"]) for n in walk.get("nodes", []) if n in nodes]
        pts.append(walk["dest_pt"])
        paths.append({"name": f"Walk {walk['origin']} to {walk['dest']}", "info": f"about {walk['metres']} m",
                      "path": [[lng, lat] for lat, lng in pts]})
        for n in walk.get("nodes", []):
            if n in nodes:
                route_pts.append({"name": nodes[n]["name"], "info": f"360° view {n}: {nodes[n]['where']}",
                                  "lat": nodes[n]["lat"], "lng": nodes[n]["lng"], "color": [0, 91, 172, 255], "radius": 6})
        for (lat, lng), name, color in ((walk["origin_pt"], walk["origin"], [0, 91, 172, 240]),
                                        (walk["dest_pt"], walk["dest"], [255, 157, 25, 250])):
            route_pts.append({"name": name, "info": "start" if color[0] == 0 else "destination", "lat": lat, "lng": lng,
                              "color": color, "radius": 13})
            labels.append({"name": name, "info": "", "lat": lat, "lng": lng})
    here = res.get("here")
    if here:
        acc = here.get("accuracy") or 0
        if acc:
            points.append({"name": "Your location", "info": f"accurate to about {round(acc)} m", "lat": here["lat"],
                           "lng": here["lng"], "color": [0, 91, 172, 40], "radius": min(acc, 200)})
        route_pts.append({"name": "You are here", "info": here.get("near") and f"near {here['near']}" or "",
                          "lat": here["lat"], "lng": here["lng"], "color": [0, 91, 172, 255], "radius": 9})
    for c in res["stations"]:
        if not c.get("lat"):
            continue
        if c["bikes"] is None:
            color, info = [156, 163, 175, 230], "no live data"
        else:
            color = [220, 38, 38, 230] if c["bikes"] == 0 else [245, 158, 11, 230] if c["bikes"] < 3 else [22, 163, 74, 230]
            info = f"{c['bikes']} bikes, {c['free_docks']} free docks"
        if c["distance_m"] is not None:
            info = f"about {c['distance_m']} m. {info}"
        points.append({"name": c["name"] + " station", "info": info, "lat": c["lat"], "lng": c["lng"],
                       "color": color, "radius": 13})
        labels.append({"name": c["name"], "info": info, "lat": c["lat"], "lng": c["lng"]})
        if place and not walk:
            lines.append({"name": c["name"], "info": info, "from": [place[1], place[0]], "to": [c["lng"], c["lat"]]})
    if place and not walk and not (here and res.get("place") == "your location"):
        points.append({"name": res["place"], "info": "Place recognised in the question", "lat": place[0],
                       "lng": place[1], "color": [0, 91, 172, 240], "radius": 14})
        labels.append({"name": res["place"], "info": "", "lat": place[0], "lng": place[1]})
    focus = ([p for p in route_pts if p["radius"] >= 9] if walk else []) or [p for p in points if p["radius"] >= 13] or points
    view = pdk.ViewState(latitude=sum(p["lat"] for p in focus) / len(focus),
                         longitude=sum(p["lng"] for p in focus) / len(focus), zoom=16.3)
    layers = [
        pdk.Layer("LineLayer", lines, get_source_position="from", get_target_position="to",
                  get_color=[255, 157, 25, 170], get_width=2),
        pdk.Layer("PathLayer", paths, get_path="path", get_color=[0, 91, 172, 220], get_width=4,
                  width_min_pixels=4, pickable=True),  # width in metres, at least 4 px on screen
        pdk.Layer("ScatterplotLayer", points + route_pts, get_position="[lng, lat]", get_fill_color="color",
                  get_radius="radius", pickable=True),  # radius in metres; extra radius/line options broke sizing
        pdk.Layer("TextLayer", labels, get_position="[lng, lat]", get_text="name", get_size=13,
                  get_color=[14, 42, 71], get_pixel_offset=[0, -18], font_weight=700,
                  outline_width=3, outline_color=[255, 255, 255], font_settings={"sdf": True}),
    ]
    st.pydeck_chart(pdk.Deck(layers=layers, initial_view_state=view, map_provider="carto", map_style="light",
                             tooltip={"html": "<b>{name}</b><br/>{info}"}), height=height)
    st.markdown(ui.map_legend(), unsafe_allow_html=True)


def show_how(res, g):
    """The part of the knowledge graph this answer used."""
    gc = res.get("graph_context") or {}
    if res["mode"] == "basic":
        st.info(f"Basic search (traditional RAG) does not use the knowledge graph. It found "
                f"{gc.get('sources', 0)} text chunks by similarity; they are listed under Sources.")
        return
    if gc.get("reports") and not gc.get("entities"):
        st.info("This answer was written from community summaries (the clusters of the graph):\n\n"
                + "\n".join(f"- {t}" for t in gc["reports"][:10]))
        return
    hit, view = message_hit(res), rdf_view()
    if hit and view:  # a screen message: its part of the campus KG, the facts the answer was built from
        nodes, edges, n_used = kg_view.message_subgraph(view, hit["ids"])
        if nodes:
            n_msg = sum(1 for n in nodes if n["border"])
            render_html(kg_view.graph_html(nodes, edges, height=470, directed=True), height=490)
            st.markdown(kg_view.message_legend_html(nodes), unsafe_allow_html=True)
            st.caption(f"{n_msg} screen {'message' if n_msg == 1 else 'messages'} of the campus knowledge graph and "
                       f"{'its' if n_msg == 1 else 'their'} {n_used} relations were given to the model as facts. "
                       "Thick lines: those relations, named by the ontology's properties. Thin dashed lines: other "
                       "screen messages linked to the same operation or cause.")
            return
    if g is None or not gc.get("entities"):
        st.caption("This answer's context has no graph entities to draw.")
        return
    hybrid_mode = res["mode"] in ("hybrid", "hybrid2") and res.get("place")
    nodes, edges = kg_view.answer_subgraph(
        g, gc["entities"], gc["relationships"],
        place=res["place"] if hybrid_mode else None,
        stations=[(c["name"], c["distance_m"]) for c in res["stations"]] if hybrid_mode else ())
    render_html(kg_view.graph_html(nodes, edges, height=470), height=490)
    st.markdown(kg_view.legend_html(sorted({n["type"] for n in nodes if n["type"] in kg_view.TYPE_COLORS})),
                unsafe_allow_html=True)
    n_e, n_r = len(gc["entities"]), len(gc["relationships"])
    st.caption(f"{n_e} {'entity' if n_e == 1 else 'entities'} and {n_r} {'relationship' if n_r == 1 else 'relationships'} "
               "were given to the model. "
               "Thick lines: relationships in the model's context. Thin dashed lines: other links in the graph "
               "between the same entities." + (" Orange dashed lines: distances the app computed from coordinates "
                                                "and live data, not from the graph." if hybrid_mode else ""))


def ask_example(question):
    st.session_state["question"] = question
    st.session_state["pending"] = True
    st.session_state["view"] = "Ask"


def set_mode():
    st.session_state["mode"] = st.session_state["mode_choice"]


def mode_menu():
    """The retrieval-mode picker, shaped like the model menu of a chat app.

    The choice is kept in session_state["mode"], so it survives a visit to the graph view.
    """
    keys = [m[0] for m in ui.MODES]
    _, name, _, _, icon = ui.MODE[st.session_state["mode"]]
    with st.popover(f"{icon} {name}"):
        st.markdown('<div class="yb-menu-title">Retrieval mode</div>', unsafe_allow_html=True)
        st.radio("Retrieval mode", keys, index=keys.index(st.session_state["mode"]), key="mode_choice",
                 on_change=set_mode, label_visibility="collapsed",
                 format_func=lambda k: f"{ui.MODE[k][4]} **{ui.MODE[k][1]}**",
                 captions=[f"{m[2]} · {ui.minutes(m[3])}" for m in ui.MODES])


def show_answer(res, graph):
    st.markdown(f'<div class="yb-note" style="margin-top:18px">You asked · <b style="color:#0E2A47">'
                f'{ui.esc(res["question"])}</b></div>', unsafe_allow_html=True)
    # res["notes"] (no place recognised, answered from the screen-message data, ...) are kept in the result
    # for the evaluation and debugging, but not shown: they describe the pipeline, not the answer
    if res.get("place_card") or res.get("walk"):
        show_place(res)
    if message_hit(res):
        show_message(res, message_hit(res))
    if res["mode"] in ("hybrid", "hybrid2"):
        if res["stations"] and not stations_asked(res):
            # the question is about a place or a route, not about bikes: the answer stays in front, the
            # map only when it draws the walk, and the nearest stations folded away
            if res.get("walk") and any(c.get("lat") for c in res["stations"]):
                with st.container(key="routemap", border=True):
                    show_map(res)
            near = res["stations"][0]
            dist = f", {near['distance_m']} m" if near.get("distance_m") is not None else ""
            with st.expander(f"Nearest YouBike stations ({ui.nice(near['name'])}{dist})",
                             icon=":material/pedal_bike:"):
                st.markdown(ui.other_stations(res["stations"], heading=False), unsafe_allow_html=True)
        elif res["stations"]:
            meta = {s["sno"]: s for s in hybrid.campus_stations()}
            with st.container(key="hero"):
                st.markdown(ui.hero_head(res), unsafe_allow_html=True)
                left, right = st.columns([1.1, 1], gap="medium")
                left.markdown(ui.hero_left(res, meta), unsafe_allow_html=True)
                if any(c.get("lat") for c in res["stations"]):
                    with right:
                        show_map(res)
            st.markdown(ui.other_stations(res["stations"][1:]), unsafe_allow_html=True)
        if res["stations"] and res.get("live_error"):
            st.caption("Live bike counts could not be loaded (no connection to the YouBike open-data API); "
                       "distances and the answer are not affected.")

    text, cites = ui.split_citations(res["answer"])
    with st.container(key="answer"):
        st.markdown(ui.answer_chips(res), unsafe_allow_html=True)
        st.markdown(f'<div class="yb-answer-title">{ui.esc(ui.answer_title(res, text))}</div>', unsafe_allow_html=True)
        st.markdown(text.replace("$", r"\$"))  # NT$ amounts are not LaTeX
        if cites:
            st.markdown(f'<div class="yb-cite">{ui.esc(cites)}</div>', unsafe_allow_html=True)

    st.write("")
    with st.expander("How this answer was found", icon=":material/account_tree:"):
        show_how(res, graph)
    with st.expander(f"Sources used ({len(res['sources'])})", icon=":material/description:"):
        st.markdown(ui.sources_html(res["sources"]), unsafe_allow_html=True)


def stations_asked(res):
    """Whether the question asks about stations or bikes: the same test that makes Hybrid answer in the
    Station / Why / Backup shape (graph_route.STATION_WORDS). Other questions about a place or a route
    get the station cards folded away."""
    import graph_route
    return bool(graph_route.STATION_WORDS.search(res.get("question", "")))


def show_place(res):
    """The place asked about (photo, nearest 360° view) and the walking route."""
    card, walk = res.get("place_card"), res.get("walk")
    with st.container(key="placecard"):
        photo = (card or {}).get("photo")
        if photo and Path(photo["file"]).exists():
            c1, c2 = st.columns([1, 3], gap="medium")
            c1.image(photo["file"], caption=photo.get("credit") or None)
            box = c2
        else:
            box = st.container()
        if card:
            kicker = ("Nearest place to your location" if res.get("place") == "your location" and not walk
                      else "Where you are going" if walk else "Place in your question")
            box.markdown(ui.place_card_html(card, kicker), unsafe_allow_html=True)
        if walk:
            box.markdown(ui.route_html(walk, walk_route.graph()[0]), unsafe_allow_html=True)


def message_hit(res):
    """The screen messages a Hybrid answer was built from (None for other questions and modes)."""
    if res["mode"] != "hybrid2":
        return None
    return res.get("policy") or policy.match(res["question"])


def show_message(res, hit):
    """A screen message in the question: what it means, its causes and what to do (Hybrid only)."""
    card = policy.card(hit, res["question"])
    if card["messages"]:
        with st.container(key="msgcard"):
            st.markdown(ui.message_card_html(card), unsafe_allow_html=True)


def browser_location():
    """The device position from the browser (GPS on a phone, Wi-Fi on a laptop).

    The component is invisible. On the first visit it asks by itself, so the browser shows its
    "allow location" prompt when the page opens; after that it asks each time geo_req grows
    (the "Use my device location" button). Called before the location menu is drawn, so a new
    position can clear the building picked in that menu.
    """
    auto = not st.session_state.get("geo_asked") and not st.session_state.get("here")
    with st.container(key="geobox"):
        val = _geolocation(auto=auto, req=st.session_state.get("geo_req", 0), key="geo", default=None)
    if val and val.get("ts") != st.session_state.get("geo_ts"):
        st.session_state["geo_ts"] = val["ts"]
        st.session_state["geo_asked"] = True
        st.session_state["geo_pending"] = False
        if val.get("error"):
            st.session_state["geo_error"] = val["error"]
        elif val.get("lat") is not None:
            st.session_state["geo_error"] = None
            st.session_state.pop("fix_place", None)
            st.session_state["here"] = {"lat": val["lat"], "lng": val["lng"], "accuracy": val.get("accuracy"),
                                        "near": graph_route_near(val), "source": "device"}
        st.rerun()


def location_label(here):
    if st.session_state.get("geo_pending"):
        return ":material/my_location: Finding you…"
    if not here:
        err = st.session_state.get("geo_error")
        if err == "blocked":
            return ":material/location_off: Location blocked"
        if err:
            return ":material/location_off: Location not available"
        return ":material/location_on: Use my location"
    near, acc = here.get("near"), here.get("accuracy")
    if here.get("source") == "picked":
        return f":material/location_on: At {near}"
    err = f" · ±{round(acc)} m" if acc else ""
    if not near:
        return f":material/my_location: Location on{err}"
    # a laptop locates by Wi-Fi: say "around" when the browser itself reports a wide error
    return f":material/my_location: {'Around' if acc and acc > ROUGH_M else 'Near'} {near}{err}"


def location_menu():
    """One control for the user's location, next to the mode menu.

    The button shows where the app thinks the user is. Its menu lets the user type the building
    they are in (when the browser position is off: a laptop locates by Wi-Fi, often 100 m or more),
    ask the device again, or stop using the location.
    """
    here = st.session_state.get("here")
    with st.container(key="loc_on" if here else "loc_off"):
        with st.popover(location_label(here)):
            with st.container(key="locmenu"):
                st.markdown('<div class="yb-menu-title">Your location</div>', unsafe_allow_html=True)
                st.caption(location_note(here))
                places = sorted(b["name"] for b in hybrid.buildings()
                                if b.get("lat") is not None and b.get("category") not in ("neighbour", "security"))
                ask = "Not right? Type where you are" if here and here.get("source") == "device" else "Type where you are"
                st.selectbox(ask, places, index=None,
                             placeholder="Type a building, e.g. Library", key="fix_place", on_change=set_fixed_place)
                st.button("Use my device location", icon=":material/my_location:", key="geo_again",
                          on_click=request_location)
                if here:
                    st.button("Stop using my location", icon=":material/location_off:", key="geo_off",
                              on_click=clear_location)


def location_note(here):
    err = st.session_state.get("geo_error")
    if not here:
        if err == "blocked":
            return ("The browser blocks the location for this page. Allow it from the lock icon next to the "
                    "address, or type where you are below.")
        if err:
            return "The device could not find its position. Type where you are below."
        return "Questions like \"nearest station to me\" start from your location."
    if here.get("source") == "picked":
        return f"Set by hand: {here['near']}. Questions like \"nearest station to me\" start here."
    acc = here.get("accuracy")
    where = f"near {here['near']}" if here.get("near") else "outside the campus"
    text = f"The browser places you {where}" + (f", within about {round(acc)} m." if acc else ".")
    if acc and acc > ROUGH_M:
        text += " A laptop locates by Wi-Fi, so this can be a building or two off."
    return text


def set_fixed_place():
    b = next((x for x in hybrid.buildings() if x["name"] == st.session_state.get("fix_place")), None)
    if b and b.get("lat") is not None:
        st.session_state["here"] = {"lat": b["lat"], "lng": b["lng"], "accuracy": None, "near": b["name"],
                                    "source": "picked"}
        st.session_state["geo_pending"] = False


def request_location():
    st.session_state["geo_req"] = st.session_state.get("geo_req", 0) + 1
    st.session_state["geo_pending"] = True
    st.session_state["geo_error"] = None


def clear_location():
    st.session_state.pop("here", None)
    st.session_state["fix_place"] = None
    st.session_state["geo_asked"] = True
    st.session_state["geo_pending"] = False


def graph_route_near(point):
    import graph_route
    p = graph_route.nearest_place({"lat": point["lat"], "lng": point["lng"]}, max_m=400)
    return p["name"] if p else None


def recorded_mode():
    """Recorded answers (scripts/cache_demo.py) are used when the page is opened with ?recorded=1."""
    return str(st.query_params.get("recorded", "")).lower() in ("1", "true", "yes", "on")


KG_TABS = {"r2": ":material/schema: Ontology", "r3": ":material/hub: Knowledge graph & GraphRAG",
           "r4": ":material/compare_arrows: RAG vs GraphRAG", "r5": ":material/insights: Graph ML",
           "graphrag": ":material/account_tree: GraphRAG graph"}
# tab -> (title, [(anchor, heading)])
SECTIONS = {
    "r2": ("Ontology", [("r2-1", "Classes and hierarchy"), ("r2-2", "Relations and attributes"),
                        ("r2-3", "Rules and what they infer"), ("r2-4", "Shared vocabularies"),
                        ("r2-5", "Ontology diagram and how the data maps to it")]),
    "r3": ("Knowledge graph & GraphRAG", [("r3-1", "How the system works"),
                                          ("r3-2", "How the knowledge graph is built"),
                                          ("r3-3", "Explore and query the knowledge graph"),
                                          ("r3-4", "Multi-hop answers in the Ask view")]),
    "r4": ("RAG vs GraphRAG", [("r4-1", "Five questions compared"), ("r4-2", "Why each side wins or loses"),
                               ("r4-3", "What the graph adds"), ("r4-4", "Walking routes")]),
    "r5": ("Graph ML", [("r5-1", "Methods"), ("r5-2", "What the graph tells us")]),
}
KG_DIR = ROOT / "kg"
IMG_DIR = ROOT / "docs" / "img"
RULE_TEXT = {  # kg_stats.json "inferred_examples" key -> (rule, what it adds)
    "hosts (inverse of housedIn)": ("hosts = inverse of housedIn", "building → the units it hosts"),
    "shownIn (inverse of shows)": ("shownIn = inverse of shows", "place → the panoramas that show it"),
    "nearestStation of units (property chain)": ("property chain: housedIn ∘ nearestStation ⊑ nearestStation",
                                                 "unit → its building's nearest station"),
    "locatedIn (transitive), new": ("locatedIn is transitive", "room → building → campus → district"),
    "linksTo (symmetric), new": ("linksTo is symmetric", "hotspot links work both ways"),
    "shows (from stationAt subproperty), new": ("stationAt ⊑ shows", "a station panorama shows its station"),
    "rdf:type from the class hierarchy, new": ("rdfs:subClassOf", "a Dormitory is also a Building and a Place"),
}


def show_graph_view(graph, root):
    tab = st.radio("Graph", list(KG_TABS), key="kg_tab", horizontal=True, label_visibility="collapsed",
                   format_func=KG_TABS.get)
    if tab == "r2":
        show_rubric2()
    elif tab == "r3":
        show_rubric3()
    elif tab == "r4":
        show_rubric4()
    elif tab == "r5":
        show_graph_ml()
    else:
        show_graphrag_graph(graph, root)


def rubric_head(key, intro=""):
    """Title and a one-line introduction of a tab."""
    section_head(SECTIONS[key][0], intro)


def criterion(key, i):
    """Heading of one part of a tab."""
    a, t = SECTIONS[key][1][i]
    st.divider()
    st.subheader(t, anchor=a)


@st.cache_data(show_spinner=False)
def read_json(path, mtime):  # mtime makes the cache reload after scripts/build_kg.py runs again
    import json
    return json.loads(Path(path).read_text(encoding="utf-8"))


def kg_json(name):
    f = KG_DIR / name
    return read_json(str(f), f.stat().st_mtime) if f.exists() else None


@st.cache_resource(show_spinner=False)
def rdf_view_for(path, mtime):
    return kg_view.load_rdf_view(path)


def section_head(title, text):
    st.markdown(f'<div class="yb-section"><div><h3>{ui.esc(title)}</h3><p>{text}</p></div></div>',
                unsafe_allow_html=True)


IMAGE_HEIGHT = {"ontology_overview.png": 520, "ontology_hierarchy.png": 720, "ontology_relations.png": 460,
                "graph_ml_catchment.png": 420, "graph_ml_walkway.png": 520, "graph_ml_pagerank.png": 520}


def show_image(name, caption=None):
    """A diagram or chart with zoom in/out, drag and full screen. The SVG is used when there is one,
    so text stays sharp at any zoom."""
    f = IMG_DIR / name
    svg = f.with_suffix(".svg")
    if f.exists() or svg.exists():
        render_html(ui.zoom_html(svg if svg.exists() else f, alt=caption or name), height=IMAGE_HEIGHT.get(name, 480))
        if caption:
            st.caption(caption)
    else:
        st.caption(f"`docs/img/{name}` is missing; run `python scripts/draw_diagrams.py` or `python scripts/graph_ml.py`.")


def rdf_view():
    f = KG_DIR / "kg_view.json"
    return rdf_view_for(str(f), f.stat().st_mtime) if f.exists() else None


def example_query(prefix):
    """The text of one example query of scripts/query_kg.py, by its number ("Q8")."""
    return next((q for t, _, q in example_queries() if t.startswith(prefix + ".")), None)


def live_query(query, which="reasoned", names=True):
    """Run a SPARQL query on the KG and show the result table (evidence computed when the page opens)."""
    f = KG_DIR / ("campus_kg_full.ttl" if which == "reasoned" else "campus_kg.ttl")
    if not query or not f.exists():
        st.caption("Run `python scripts/build_kg.py` to build the KG first.")
        return
    try:
        kg = sparql_kg(which, f.stat().st_mtime)
        res = kg_view.run_sparql(kg, query, names=names)
    except ImportError:
        st.caption("This needs rdflib: `pip install -r requirements.txt`.")
        return
    except Exception as exc:
        st.caption(f"Query failed: {exc}")
        return
    if res.get("rows"):
        table([dict(zip(res["columns"], r)) for r in res["rows"]])


ONTO_MAPPING = """
| Source and field | Becomes in the KG |
|---|---|
| Campus building table, one row | instance `r:<id>`; class from `category` (academic → `AcademicBuilding`, gate → `Gate`, parking → `ParkingFacility`, …) |
| `name`, `name_zh`, `aliases`, `code`, `map_no`, `lat`/`lng` | `rdfs:label@en`, `rdfs:label@zh`, `skos:altLabel`, `cy:code`, `cy:mapNumber`, `geo:lat`/`geo:long` |
| every campus place | `cy:locatedIn r:NTUST`; computed `cy:nearestStation`, `cy:nearestGate` and their distances |
| Campus unit table, one row | `r:unit_<name>`; class from `unit_type` (department → `Department`, centre → `Center`, …); `building_id` → `cy:housedIn` |
| YouBike station table, one row | `r:station_<sno>` a `YouBikeStation`; `sno` → `cy:stationNo`; `sna`/`snaen` → labels; `aren` → `cy:address`; `sareaen` → `cy:locatedIn`; `nearest_place` → `cy:landmarkNear` |
| 360° tour points and the paths between them | `r:A01` … a `VirtualPoint`; `tour_url` → `cy:tourUrl`; `shows` → `cy:shows`; `sno` → `cy:stationAt`; each edge → `cy:linksTo` |
| Screen messages (from the Taipei FAQ), one row | `r:msg_<id>` a `ScreenMessage`; `operation` → `cy:shownDuring`; `causes` → `cy:possibleCause`; `contact` → `cy:contactChannel` |
| YouBike live API `sbi`, `bemp`, `act` | `cy:bikesAvailable`, `cy:docksAvailable`, `cy:inService` (GBFS `num_bikes_available`, `num_docks_available`, `is_renting`), shown on station cards, not stored |
| GraphRAG entity types (extraction settings) | one ontology class each, for example YOUBIKE_STATION → `YouBikeStation`, DEPARTMENT → `Department`, FEE → `Fee` (full table in *Knowledge graph & GraphRAG*) |
"""


def show_rubric2():
    stats = kg_json("kg_stats.json") or {}
    o, cur = stats.get("ontology", {}), stats.get("curated", {})
    view = rdf_view()
    sch = view.get("schema") if view else None
    rubric_head("r2", f"What the guide knows about: {o.get('classes', 45)} kinds of things (classes), "
                      f"{o.get('object_properties', 16)} relations between them, {o.get('datatype_properties', 16)} "
                      "attributes, and the rules a reasoner uses to add facts. Written in OWL, the W3C ontology "
                      "language.")

    # 2.1
    criterion("r2", 0)
    st.markdown("- **Nine top classes, pairwise disjoint:** Place (anything with a location), OrganizationUnit, Service, "
                "Policy, UserGroup, ScreenMessage, Operation, Cause, ServiceChannel; plus ExtractedEntity for the "
                "nodes the LLM extracted.\n"
                "- **Why these concepts:** each one is needed by one of the eight competency questions (CQ1–CQ8, "
                "the questions the guide must be able to answer); for example *which station is nearest to department X* needs "
                "OrganizationUnit, Building, YouBikeStation. A department is not a building, so the two are disjoint.\n"
                "- **Level of abstraction:** three levels. Building subclasses follow the categories of the campus map; "
                "YouBikeStation sits under TransportStop, next to BusStop, so other transport can be added later.")
    if sch:
        roots = {}
        for c in sch["classes"]:
            r = roots.setdefault(c["root"], {"Top class": c["root"], "Classes": 0, "Instances": 0, "Reused superclass": ""})
            r["Classes"] += 1
            if c["id"] == c["root"]:
                r["Instances"], r["Reused superclass"] = c["n"], c["ext"] or ""
        table(sorted(roots.values(), key=lambda r: (-r["Classes"], r["Top class"])))
        st.caption("Policy (rules, fees, payment) and UserGroup have no instances from the campus tables: theirs come "
                   "from the texts, through the GraphRAG extraction, and are linked to the rest by its relationships.")
        how = st.radio("Hierarchy view", ["Interactive (is-a links)", "Picture of all 45 classes"], horizontal=True,
                       key="r21_view", label_visibility="collapsed")
        if how.startswith("Interactive"):
            nodes, edges = kg_view.schema_graph(sch, show_isa=True, show_props=False)
            render_html(kg_view.graph_html(nodes, edges, height=520, directed=True), height=540)
            st.caption("Arrows point from a subclass to its superclass; node size = curated instances after reasoning.")
        else:
            show_image("ontology_hierarchy.png")

    # 2.2
    criterion("r2", 1)
    if sch:
        st.markdown("**Object properties** (16; `hosts` and `shownIn` are declared as the inverses of `housedIn` and `shows`)")
        table([{"Property": f"cy:{p['id']}", "Domain → range": f"{' or '.join(p['domain']) or 'ExtractedEntity'} → {p['range'] or 'Place / OrganizationUnit'}",
                "Characteristics": ", ".join(p["marks"]), "Edges in the KG": p["n"]} for p in sch["properties"]])
        if sch.get("datatype"):
            st.markdown("**Datatype properties** (attributes with XSD types)")
            live = {"bikesAvailable", "docksAvailable", "inService"}
            table([{"Property": f"cy:{d['id']}", "Domain": d["domain"] or "any", "Type": d["range"],
                    "Reuses": d["reuses"],
                    "Values": ("live, from the YouBike API at question time" if d["id"] in live else
                               "not in the station data yet" if d["id"] == "capacity" and not d["n"] else str(d["n"]))}
                   for d in sch["datatype"]])
        st.caption("Coordinates reuse `geo:lat` / `geo:long` (W3C Basic Geo); names use `rdfs:label` in English and Chinese.")
    with st.expander("Picture: all object properties, domain → range", icon=":material/share:"):
        show_image("ontology_relations.png")

    # 2.3
    criterion("r2", 2)
    rows = [{"Rule or constraint": RULE_TEXT.get(k, (k, ""))[0], "What it adds": RULE_TEXT.get(k, ("", ""))[1],
             "New facts in the KG": f"+{v}"} for k, v in (cur.get("inferred_examples") or {}).items()]
    rows += [{"Rule or constraint": "AllDisjointClasses (top classes; building, gate, station, …)",
              "What it adds": "flags contradictions", "New facts in the KG": f"{len((stats.get('extracted') or {}).get('type_conflicts', []))} conflicts found in the LLM output"},
             {"Rule or constraint": "YouBikeStation: exactly 1 stationNo (cardinality)", "What it adds": "one id per station",
              "New facts in the KG": "checked"}]
    table(rows)
    st.markdown(f"**Inferred fact, example:** Department of CSIE `housedIn` Fourth Academic Building, which has "
                f"`nearestStation` NTUST(Main Gate). The chain rule adds *CSIE `nearestStation` NTUST(Main Gate)* "
                f"(dashed orange below). In total the reasoner adds {cur.get('inferred_triples', 0):,} triples to the "
                f"{cur.get('triples', 0):,} in the data.")
    if view:
        focus = "unit_department_of_computer_science_and_information_engineering"
        nodes, edges = kg_view.rdf_graph(view, kg_view.RDF_PROPS_DEFAULT, focus=focus, hops=1)
        render_html(kg_view.graph_html(nodes, edges, height=320, directed=True), height=340)
    sh = stats.get("shacl", {})
    if sh:
        st.caption(f"SHACL (closed-world check): the KG {'conforms' if sh.get('curated_conforms') else 'does not conform'}; "
                   f"a copy with one housedIn edge written the wrong way round is rejected "
                   f"({sh.get('reversed_edge_violations', 0)} violation). OWL infers, SHACL rejects.")

    # 2.4
    criterion("r2", 3)
    st.markdown("""
| Reused | Terms | How |
|---|---|---|
| schema.org | Place, Organization, Residence, BusStop, Service, ContactPoint, Audience, PriceSpecification, PaymentMethod, …; containedInPlace, address, telephone, url | `rdfs:subClassOf` (12 classes), `rdfs:subPropertyOf` (4 properties), `skos:closeMatch` (3) |
| GBFS (bike-share standard) | station_id, lat, lon, address, capacity, num_bikes_available, num_docks_available, is_renting | field-by-field mapping of the station properties |
| W3C Basic Geo, SKOS | geo:lat, geo:long; altLabel, exactMatch | used directly; `refersTo ⊑ skos:exactMatch` |
| W3C PROV-O | prov:Entity | `ExtractedEntity ⊑ prov:Entity` |
| Wikidata, DBpedia, OpenStreetMap | wd:Q252951, dbr:…, OSM node | `owl:sameAs` / `rdfs:seeAlso` from Daan District, NTUST, YouBike, a station |

**Added by us** (no standard covers them): gates and `nearestGate`, `nearestStation` with its chain rule, organization units in
buildings, the 360° tour (`VirtualPoint`, `linksTo`, `shows`), and the bike-screen messages.
""")
    st.markdown("**Evidence, computed now (SPARQL Q8):** what an application that only knows schema.org sees in our KG.")
    live_query(example_query("Q8"))
    st.markdown("**Links to Wikidata, DBpedia and OpenStreetMap (SPARQL Q9):**")
    live_query(example_query("Q9"), names=False)

    # 2.5
    criterion("r2", 4)
    show_image("ontology_overview.png", "Overview: main classes (is-a), object properties (domain → range), key datatype "
               "properties (italic) and the reused vocabulary term of each class (grey). Zoom with + / − or the mouse wheel.")
    st.markdown("**Raw data fields → classes, relations, instances**")
    st.markdown(ONTO_MAPPING)
    st.markdown("**Worked example:** one row of the YouBike station table …")
    try:
        with open(ROOT / "data" / "stations_campus.csv", encoding="utf-8") as fh:
            row = next((r for r in csv.DictReader(fh) if r["sno"] == "500101027"), None)
        if row:
            table([{k: row[k] for k in ("sno", "sna", "snaen", "sareaen", "aren", "lat", "lng", "nearest_place")}])
    except OSError:
        pass
    st.markdown("… becomes these triples (the data only, before reasoning):")
    live_query("DESCRIBE r:station_500101027", which="asserted", names=False)


def table(rows):
    """A full-width table: width="stretch" in new Streamlit, use_container_width before."""
    try:
        st.dataframe(rows, hide_index=True, width="stretch")
    except Exception:
        st.dataframe(rows, hide_index=True, use_container_width=True)


def show_campus_kg(head=True):
    f = KG_DIR / "kg_view.json"
    view = rdf_view_for(str(f), f.stat().st_mtime) if f.exists() else None
    if view is None:
        st.info("No `kg/kg_view.json` yet. Run `python scripts/build_kg.py` (it also writes the view file).")
        return
    c = view["counts"]
    if head:
        section_head("Campus knowledge graph",
                     f"The RDF KG built from the campus tables with the ontology: {c['nodes'] - c['resolution_edges']} instances, "
                     f"{c['edges'] - c['resolution_edges']} relations, of which {c['inferred_edges']} were inferred by the "
                     f"OWL reasoner, plus {c['resolution_edges']} names from the GraphRAG graph linked by entity resolution.")
    curated = sorted((n for n in view["nodes"] if n["group"] != "Extracted name (GraphRAG)"), key=lambda n: n["label"])
    c1, c2, c3, c4 = st.columns([4, 4, 2, 2])
    props = c1.multiselect("Relations", kg_view.RDF_PROPS, default=kg_view.RDF_PROPS_DEFAULT, key="rdf_props")
    ids = [None] + [n["id"] for n in curated]
    focus = c2.selectbox("Focus on an instance", ids, key="rdf_focus",
                         format_func=lambda i: "(whole graph)" if i is None else
                         f"{view['by_id'][i]['label']} · {view['by_id'][i]['cls']}")
    hops = c3.slider("Steps from focus", 1, 3, 1, disabled=focus is None, key="rdf_hops")
    color_by = c4.radio("Colour by", ["Ontology class", "Nearest station"], key="rdf_color",
                        help="Nearest station = the station catchments of the Graph ML tab.")
    o1, o2, o3 = st.columns(3)
    inferred = o1.checkbox("Show inferred relations (dashed)", value=True, key="rdf_inf")
    resolution = o2.checkbox("Show GraphRAG names (entity resolution)", value=False, key="rdf_er")
    by_rank = o3.checkbox("Size by PageRank", value=True, key="rdf_rank")
    nodes, edges = kg_view.rdf_graph(view, props, inferred=inferred, resolution=resolution, focus=focus, hops=hops,
                                     color_by="station" if color_by == "Nearest station" else "class",
                                     size_by_rank=by_rank)
    names = sum(1 for n in nodes if n["type"] == "Extracted name (GraphRAG)")
    links = sum(1 for e in edges if not e["label"])  # entity-resolution links carry no label
    n_inst, n_rel = c["nodes"] - c["resolution_edges"], c["edges"] - c["resolution_edges"]
    scope = (f" around {view['by_id'][focus]['label']}" if focus else
             " (only the relations ticked above, and the instances they connect)")
    st.caption(f"Showing {len(nodes) - names} of {n_inst} instances and {len(edges) - links} of {n_rel} relations{scope}"
               + (f", plus {names} GraphRAG names" if names else "")
               + ". Arrows run from domain to range; hover a node or a line for details, drag to move, scroll to zoom.")
    st.markdown(kg_view.rdf_legend_html(view, nodes, "station" if color_by == "Nearest station" else "class"),
                unsafe_allow_html=True)
    if nodes:
        render_html(kg_view.graph_html(nodes, edges, height=640, directed=True), height=660)

    pick = st.selectbox("Relations of", [n["id"] for n in curated], key=f"rdf_pick_{focus}",  # follows the focus
                        index=[n["id"] for n in curated].index(focus) if focus else 0,
                        format_func=lambda i: view["by_id"][i]["label"])
    n = view["by_id"][pick]
    attrs = " · ".join(f"{k} {v}" for k, v in n.get("attrs", {}).items())
    st.markdown(f"**{n['label']}**" + (f" ({n['zh']})" if n.get("zh") else "") + f" · class `{n['cls']}`"
                + (f" · {attrs}" if attrs else ""))
    rows = [{"": d, "Relation": p, "Other instance": other, "Known from": how}
            for d, p, other, how in kg_view.rdf_relations(view, pick)]
    if rows:
        table(rows)



@st.cache_resource(show_spinner="Loading the knowledge graph for SPARQL...")
def sparql_kg(which, mtime):  # mtime makes the cache reload after scripts/build_kg.py runs again
    data = KG_DIR / ("campus_kg_full.ttl" if which == "reasoned" else "campus_kg.ttl")
    return kg_view.sparql_graph([str(ROOT / "ontology" / "campus_youbike.ttl"), str(data)])


@st.cache_data(show_spinner=False)
def example_queries():
    """The nine example queries of scripts/query_kg.py: (title, note, query)."""
    import importlib.util
    try:
        spec = importlib.util.spec_from_file_location("query_kg", ROOT / "scripts" / "query_kg.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return [tuple(q) for q in mod.QUERIES]
    except Exception:
        return []


def set_example():
    i = st.session_state.get("sparql_example")
    ex = example_queries()
    if i is not None and i < len(ex):
        st.session_state["sparql_text"] = ex[i][2]


SPARQL_CHEATSHEET = """
**Declared prefixes:** `cy:` ontology · `r:` instances · `rdf:` `rdfs:` `owl:` `xsd:` `skos:` `schema:` `geo:` `prov:` `wd:` `dbr:`

| Pattern | Means |
|---|---|
| `?b a cy:Building` | every building (subclasses included after reasoning) |
| `?c rdfs:subClassOf* cy:Place` | every class below Place (class hierarchy) |
| `?u cy:housedIn ?b . ?b cy:nearestStation ?s` | two hops: unit → building → station |
| `?u cy:housedIn/cy:nearestStation ?s` | the same as a property path |
| `?p cy:linksTo/cy:linksTo ?q` | panoramas two clicks away |
| `?x rdfs:label ?n . FILTER(lang(?n) = "en")` | English names only |
| `FILTER NOT EXISTS { ?x a cy:ExtractedEntity }` | leave out the names extracted by GraphRAG |
| `?e cy:refersTo r:t4` | GraphRAG names linked to the Fourth Academic Building |
| `DESCRIBE r:station_500101027` | every triple about one instance |
| `ASK { r:t4 cy:hosts ?u }` | yes or no |

**Instances:** `r:t4` (Fourth Academic Building), `r:ib`, `r:ia`, `r:e1`, `r:e2`, `r:haoyang`, `r:station_500101024` (Main Gate),
`r:station_500101025` (Side Gate), `r:station_500101027` (Back Gate), `r:Daan_District`, `r:NTUST`. Units are
`r:unit_` + the English name in lower case with underscores, e.g. `r:unit_department_of_computer_science_and_information_engineering`.
"""


def show_sparql(head=True):
    if head:
        section_head("SPARQL on the campus KG",
                     "Write a query and run it here, on the RDF knowledge graph plus the ontology. Read-only: SELECT, "
                     "ASK, CONSTRUCT and DESCRIBE. The usual prefixes are declared already, so no PREFIX lines are needed.")
    ex = example_queries()
    if "sparql_text" not in st.session_state:
        st.session_state["sparql_text"] = ex[1][2] if len(ex) > 1 else "SELECT ?b WHERE { ?b a cy:Building } LIMIT 10"
    c1, c2 = st.columns([3, 2])
    c1.selectbox("Start from an example", [None] + list(range(len(ex))), key="sparql_example", on_change=set_example,
                 format_func=lambda i: "(keep my query)" if i is None else ex[i][0])
    which = c2.radio("Run on", ["reasoned", "asserted"], horizontal=True, key="sparql_on",
                     format_func={"reasoned": "KG after reasoning", "asserted": "Data only (no reasoning)"}.get,
                     help="Compare the two: Q2 finds the station of 14 departments after reasoning, and none on the data alone.")
    i = st.session_state.get("sparql_example")
    if i is not None and i < len(ex):
        st.caption(ex[i][1])
    st.text_area("SPARQL query", key="sparql_text", height=230)
    o1, o2, o3 = st.columns([1, 2, 2], vertical_alignment="center")
    run = o1.button("Run", type="primary", icon=":material/play_arrow:", key="sparql_run")
    names = o2.checkbox("Show names instead of IRIs", value=True, key="sparql_names")
    draw = o3.checkbox("Draw the result as a graph", value=True, key="sparql_draw")
    with st.expander("Cheat sheet: prefixes, patterns, instance names", icon=":material/help:"):
        st.markdown(SPARQL_CHEATSHEET)

    if run:
        f = KG_DIR / ("campus_kg_full.ttl" if which == "reasoned" else "campus_kg.ttl")
        if not f.exists():
            st.info("No KG yet. Run `python scripts/build_kg.py` first.")
            return
        kg = sparql_kg(which, f.stat().st_mtime)
        try:
            st.session_state["sparql_result"] = {"which": which, **kg_view.run_sparql(kg, st.session_state["sparql_text"], names=names)}
        except Exception as exc:
            msg = str(exc).strip().splitlines()
            st.session_state["sparql_result"] = {"which": which, "kind": "error",
                                                 "error": f"{type(exc).__name__}: " + " ".join(msg[:3])[:600]}
    res = st.session_state.get("sparql_result")
    if not res:
        return
    on = "the KG after reasoning" if res["which"] == "reasoned" else "the data only"
    if res["kind"] == "error":
        st.error(res["error"])
        st.caption("Check the brackets and the dots at the end of each triple pattern, and that every variable "
                   "starts with ?. Updates (INSERT, DELETE) are not allowed here.")
        return
    if res["kind"] == "ask":
        (st.success if res["answer"] else st.warning)(f"ASK on {on}: **{'yes' if res['answer'] else 'no'}** "
                                                      f"({res['seconds'] * 1000:.0f} ms)")
        return
    shown = len(res["rows"])
    st.caption(f"{res['total']} rows on {on} in {res['seconds'] * 1000:.0f} ms"
               + (f"; the first {shown} are shown" if shown < res["total"] else "") + ".")
    if res["rows"]:
        import pandas as pd
        df = pd.DataFrame(res["rows"], columns=pd.Index(res["columns"]))
        try:
            st.dataframe(df, hide_index=True, width="stretch")
        except Exception:
            st.dataframe(df, hide_index=True, use_container_width=True)
        st.download_button("Download CSV", df.to_csv(index=False).encode("utf-8"), "sparql_result.csv", "text/csv",
                           icon=":material/download:", key="sparql_csv")
    elif res["which"] == "asserted":
        st.info("No rows on the data alone. Switch Run on to \"KG after reasoning\": many facts (the station of each "
                "unit, inverse and transitive relations, types from the class hierarchy) exist only after reasoning.")
    if draw and res.get("iris"):
        f = KG_DIR / "kg_view.json"
        view = rdf_view_for(str(f), f.stat().st_mtime) if f.exists() else None
        if view:
            nodes, edges = kg_view.rdf_graph(view, kg_view.RDF_PROPS, inferred=res["which"] == "reasoned",
                                             subset=res["iris"])
            if len(nodes) > 1:
                st.caption(f"The {len(nodes)} KG instances in the result and the relations between them "
                           "(dashed orange: inferred by the reasoner).")
                st.markdown(kg_view.rdf_legend_html(view, nodes), unsafe_allow_html=True)
                render_html(kg_view.graph_html(nodes, edges, height=520, directed=True), height=540)


ARCH_STAGES = """
| Stage | What runs | Output |
|---|---|---|
| 1. Data | campus map tables, station table, 360° tour, screen messages; 48 texts; live YouBike API | tables and texts about the campus and YouBike |
| 2. Ontology | designed first, from the competency questions | the ontology (OWL) and its validation shapes (SHACL) |
| 3. Ontology-guided extraction | rule-based: table rows → typed instances; LLM: GraphRAG, asked only for entity types that are ontology classes (qwen3:4b on Ollama) | 204 curated instances; 348 extracted entities |
| 4. Entity resolution, reasoning, validation | names, aliases, codes, Chinese names → `cy:refersTo`; OWL 2 RL; SHACL | 192 links; +4,495 inferred triples; KG conforms |
| 5. Knowledge graphs | RDF/Turtle + SPARQL (rdflib); GraphRAG index (entities, relationships, communities, vectors) | an RDF knowledge graph; a GraphRAG index |
| 6. GraphRAG | Hybrid: places in the question → paths in the graph + computed facts → local LLM answer with citations | the Ask view of this app |
"""


def extracted_types():
    """entity_types of the GraphRAG extraction prompt, read from graphrag/settings.yaml."""
    try:
        text = (ROOT / "graphrag" / "settings.yaml").read_text(encoding="utf-8")
        m = re.search(r"entity_types:\s*\[([^\]]*)\]", text)
        return [t.strip() for t in m.group(1).split(",")] if m else []
    except OSError:
        return []


def show_rubric3():
    stats = kg_json("kg_stats.json") or {}
    ex, cur = stats.get("extracted", {}), stats.get("curated", {})
    rubric_head("r3", "How the campus tables and texts become a knowledge graph, how you can explore and query it, "
                      "and how the Ask view uses it for questions that need several steps.")
    # 3.1
    criterion("r3", 0)
    show_image("architecture.png", "End-to-end pipeline. Zoom with + / − or the mouse wheel.")
    st.markdown(ARCH_STAGES)

    # 3.2
    criterion("r3", 1)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Entities extracted by the LLM", ex.get("entities", 348))
    m1.caption(f"{ex.get('relationships', 453)} relationships; every entity typed with an ontology class")
    m2.metric("Linked to the KG", ex.get("matched", 192))
    m2.caption(f"{ex.get('matched_exact', 186)} exact, {ex.get('matched_fuzzy', 6)} fuzzy, {ex.get('ambiguous', 0)} ambiguous")
    m3.metric("Duplicate names merged", ex.get("extracted_entities_merged", 40))
    m3.caption(f"on {ex.get('curated_instances_with_duplicates', 30)} KG instances")
    m4.metric("Type errors found", len(ex.get("type_conflicts", [])))
    m4.caption("by the disjointness axioms")
    types = extracted_types()
    st.markdown("**Extraction follows the ontology.** Rule-based for the tables (each column maps to a class or a "
                "property, see *Ontology → Ontology diagram and how the data maps to it*). LLM for the text: the GraphRAG extraction prompt asks only for these types, "
                "each one an ontology class: " + ", ".join(f"`{t}`" for t in types) + ".")
    er = KG_DIR / "entity_resolution.csv"
    if er.exists():
        import pandas as pd
        df = pd.read_csv(er)
        g = (df.assign(linked=df["matched"].notna() & (df["matched"].astype(str) != ""))
               .groupby(["type", "ontology_class"], dropna=False)
               .agg(entities=("title", "count"), linked=("linked", "sum")).reset_index()
               .sort_values("entities", ascending=False))
        g.columns = ["Extracted type", "Ontology class", "Entities", "Linked to the KG"]
        table(g.to_dict("records"))
    st.markdown("**Entity resolution:** normalise the name (case, punctuation, the "
                "`YouBike2.0_` prefix); match it against the names, aliases, codes and Chinese names of KG instances "
                "of the same class family; otherwise a fuzzy match (similarity ≥ 0.9, names of 12+ characters); names "
                "that fit two instances are not linked. Links use `cy:refersTo`, not `owl:sameAs`, so a wrong LLM type "
                "is not copied onto the KG instance.")
    view = rdf_view()
    dups = ex.get("duplicates") or {}
    dup_items = list(dups.items()) if isinstance(dups, dict) else list(dups)
    if dup_items:
        st.markdown("**Same thing, several names** (first 8 of the merged duplicates)")
        table([{"KG instance": (view["by_id"].get(k, {}).get("label", k) if view else k), "Names in the LLM output": " · ".join(v)}
               for k, v in dup_items[:8]])
    conf = ex.get("type_conflicts") or []
    if conf:
        st.markdown("**Type errors caught by the ontology** (first 8)")
        table([{"Extracted name": c["title"], "Extracted as": c["extracted_type"],
                "KG instance": (view["by_id"].get(c["matched"], {}).get("label", c["matched"]) if view else c["matched"]),
                "Disjoint classes": c["classes"]} for c in conf[:8]])
    if er.exists():
        with st.expander("All 348 extracted entities and how each was resolved", icon=":material/table:"):
            q = st.text_input("Filter by name", key="er_filter")
            show = df[df["title"].str.contains(q, case=False, na=False)] if q else df
            cols = {"title": "Name", "type": "Extracted type", "ontology_class": "Ontology class",
                    "matched": "Linked to", "rule": "How", "score": "Score"}
            table(show[list(cols)].rename(columns=cols).astype(object).fillna("").astype(str).to_dict("records"))

    # 3.3
    criterion("r3", 2)
    st.markdown(f"**Storage:** two RDF graphs in Turtle: the curated data ({cur.get('triples', 1765):,} triples) and the "
                "reasoned graph (after OWL 2 RL reasoning, with the extracted entities and their links). Both are queried "
                "with SPARQL through rdflib; graph analytics run on them with NetworkX (tab *Graph ML*). The GraphRAG "
                "index is stored as parquet tables plus LanceDB vectors.")
    st.markdown("#### Explore the KG: every relation between instances")
    show_campus_kg(head=False)
    st.markdown("#### Write and run a SPARQL query")
    st.caption("The nine examples use the class hierarchy (`rdfs:subClassOf*`) or the relations; Q2 is the multi-hop "
               "department → building → station query. Switch to *Data only* to see what exists without the reasoner.")
    show_sparql(head=False)

    # 3.4
    criterion("r3", 3)
    st.markdown("**How the guide answers in Hybrid mode:**\n"
                "1. recognise the places in the question by names and aliases (CSIE → Department of Computer Science "
                "and Information Engineering → Fourth Academic Building);\n"
                "2. compute facts from the curated data: nearest gate, candidate stations, distances, the walking route, "
                "what the bike-count snapshots show at the hour asked;\n"
                "3. follow paths of up to three steps between the place, the gates and the stations in the GraphRAG "
                "graph (generic hub entities skipped) and take the text behind those relationships;\n"
                "4. the local model (qwen3:4b) writes the answer from these facts, relationships and sources, with citations.")
    st.markdown("**Try a question that needs several steps.** The button opens the Ask view and runs it "
                "(1.5–4 minutes on a laptop).")
    for k, (q, hops) in enumerate(MULTI_HOP):
        c1, c2 = st.columns([5, 2], vertical_alignment="center")
        c1.markdown(f"**{ui.esc(q)}**  \n<span style='color:#5B6B80;font-size:13px'>Steps: {ui.esc(hops)}</span>",
                    unsafe_allow_html=True)
        c2.button("Ask this", key=f"demo_q{k}", icon=":material/send:", on_click=ask_example, args=(q,))


# The report in docs/ is written for readers of the repository: it names files and commands and links
# to other files. On screen those mean nothing (and the links would point into the app), so the app
# shows the same text without them. A link to another part of the report becomes the tab that shows it.
DOC_TABS = {"02_ontology.md": "Ontology", "03_kg_and_graphrag.md": "Knowledge graph & GraphRAG",
            "04_rag_vs_graphrag.md": "RAG vs GraphRAG", "05_graph_ml.md": "Graph ML"}
REPO_REF = re.compile(r"\b(?:app|eval|scripts|docs|data|kg|ontology|graphrag|notes)/|"
                      r"\.(?:py|md|csv|ttl|ya?ml|jsonl?|txt|png|svg|drawio|parquet)\b|^python3? |\s--[a-z]|README")


def for_screen(md):
    """Markdown from docs/ without file names, paths, commands or links into the repository."""
    def link(m):
        text, target = m.group(1), m.group(2)
        if re.match(r"https?://", target):
            return m.group(0)
        tab = DOC_TABS.get(Path(target.split("#")[0]).name)
        if tab and re.fullmatch(r"section \d+", text):
            return f"the *{tab}* tab"
        return "" if REPO_REF.search(text.strip("`")) else text

    def paren(m):
        inner = m.group(1)
        codes = re.findall(r"`([^`]*)`", inner)
        rest = re.sub(r"`[^`]*`", "", inner).strip(" ,;")
        only_refs = codes and all(REPO_REF.search(c) for c in codes) and len(rest) < 25
        return "" if only_refs or "README" in inner else m.group(0)

    out = []
    for i, part in enumerate(re.split(r"(?ms)^(```.*?^```)", md)):
        if i % 2 == 0:  # outside code blocks
            part = re.sub(r"(?m)^Tables: .*$|\s*Tables: \[[^\]]*\]\([^)]*\)\.?", "", part)
            part = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, part)
            part = re.sub(r"\s*\(([^()]*)\)", paren, part)
            part = re.sub(r"`([^`]*)`", lambda m: "" if REPO_REF.search(m.group(1)) else m.group(0), part)
        out.append(part)
    return "".join(out)


def doc_sections(path):
    """{heading: text} of the ## sections of a Markdown file, as shown on screen (see for_screen)."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return {}
    parts = re.split(r"(?m)^## ", text)[1:]
    return {p.split("\n", 1)[0].strip(): for_screen(p.split("\n", 1)[1] if "\n" in p else "") for p in parts}


@st.cache_data(show_spinner=False)
def hand_labels(mtime):  # mtime makes the cache reload when the labels change
    """Evaluation questions and hand labels: ({id: question}, {(system, id): (label, note)})."""
    questions, labels = {}, {}
    try:
        with open(ROOT / "eval" / "questions.csv", encoding="utf-8") as fh:
            questions = {r["id"]: r["question"] for r in csv.DictReader(fh)}
        with open(ROOT / "eval" / "results" / "manual_labels.csv", encoding="utf-8-sig") as fh:
            labels = {(r["system"], r["id"]): (float(r["manual"]), r["note"]) for r in csv.DictReader(fh)
                      if r.get("manual") not in ("", None)}
    except (OSError, ValueError, KeyError):
        pass
    return questions, labels


def answers_by_hand(title, systems, ids=None):
    """An expander with one row per question: how each system's answer was labelled, and what was wrong
    with the answers that were not fully right. systems: {column name: system name in the labels}."""
    f = ROOT / "eval" / "results" / "manual_labels.csv"
    questions, labels = hand_labels(f.stat().st_mtime if f.exists() else 0)
    first = next(iter(systems.values()))
    ids = ids or [i for i in questions if (first, i) in labels]
    if not ids:
        return
    word = {1.0: "Right", 0.5: "Partly", 0.0: "Wrong"}
    rows = []
    for i in ids:
        row, wrong = {"#": i, "Question": questions.get(i, "")}, []
        for col, system in systems.items():
            value, note = labels.get((system, i), (None, ""))
            row[col] = word.get(value, "–")
            if value is not None and value < 1 and note:
                wrong.append(f"{col}: {note}")
        row["What was wrong"] = " · ".join(wrong)
        rows.append(row)
    import pandas as pd
    with st.expander(title, icon=":material/table:"):
        st.caption("Labelled by hand: Right, Partly (part of the answer right, or right with something wrong on the "
                   "way) or Wrong.")
        st.table(pd.DataFrame(rows).set_index("#"))


def show_rubric4():
    rubric_head("r4", "Five questions answered by plain vector search (RAG, the Basic mode) and by this guide's "
                      "GraphRAG (Hybrid), with the same texts and the same local model; every answer checked by hand.")
    sec = doc_sections(ROOT / "docs" / "04_rag_vs_graphrag.md")
    criterion("r4", 0)
    st.markdown(sec.get("The five questions", "Run `python scripts/rag_vs_graphrag.py` and see docs/04_rag_vs_graphrag.md."))
    criterion("r4", 1)
    st.markdown(sec.get("Why each one goes the way it does", ""))
    for i, heading in ((2, "What the graph adds"), (3, "Walking routes")):
        if heading in sec:
            criterion("r4", i)
            st.markdown(sec[heading])
            if i == 2:
                answers_by_hand("All 26 questions, answer by answer",
                                {"Full": "hybrid2+rerun", "Without the graph": "hybrid2+h2_nograph",
                                 "Without the facts": "hybrid2+h2_nofacts"})
            else:
                answers_by_hand("The 5 route questions, answer by answer",
                                {"Traditional RAG (Basic)": "basic", "Local": "local", "GraphRAG (Hybrid)": "hybrid2"},
                                ids=["W01", "W02", "W03", "W04", "W05"])
    if "Beyond the five questions" in sec:
        with st.expander("Beyond the five questions: the full evaluation", icon=":material/analytics:"):
            st.markdown(sec["Beyond the five questions"])


def show_graph_ml():
    ml = kg_json("graph_ml.json")
    if not ml:
        st.info("No `kg/graph_ml.json` yet. Run `python scripts/graph_ml.py`.")
        return
    pur, com, lp, walk = ml["catchment_purity"], ml["communities"], ml["link_prediction"], ml["walkway"]
    raw, res = ml["extracted_graph"], ml["after_entity_resolution"]
    rubric_head("r5", "What the shape of the graphs reveals: the central places, groups that match the area each "
                      "station serves, and the bottleneck of the 360° tour.")
    criterion("r5", 0)
    st.markdown(f"""
| Method | Graph | Question it answers |
|---|---|---|
| PageRank, betweenness centrality | GraphRAG graph ({res['nodes']} nodes, {res['edges']} edges after entity resolution) | Which entities are central, which ones only bridge unrelated parts? |
| Louvain community detection, compared with GraphRAG's Leiden (NMI, ARI) | GraphRAG graph | Which entities belong together, and is the grouping stable? |
| Catchment purity with a shuffle test | Louvain communities + the nearest station from the campus KG | Does the graph built from text know which station serves which area? |
| Betweenness, articulation points, eccentricity | 360° tour graph (13 panoramas, 12 links) | Where is the bottleneck of the tour? |
| Adamic-Adar link prediction (Hits@k, MRR) | GraphRAG graph, unit–building edges hidden | Can structure alone recover which building a unit is in? |
""")
    n_rel = (kg_json("kg_stats.json") or {}).get("extracted", {}).get("relationships", raw["edges"])
    st.caption(f"The GraphRAG graph as analysed here: the {raw['nodes']} entities and {n_rel} relationships of the index "
               f"become {raw['nodes']} nodes and {raw['edges']} edges (a pair of entities linked more than once counts as "
               f"one edge), then {res['nodes']} nodes and {res['edges']} edges once entity resolution merges the names "
               f"of the same place ({res['components']} connected parts).")
    m1, m2, m3, m4 = st.columns(4)
    top = max(walk["betweenness"], key=walk["betweenness"].get)
    m1.metric("Catchment purity", f"{pur['purity']:.2f}")
    m1.caption(f"{pur['random_purity_mean']:.2f} when stations are shuffled")
    m2.metric("Louvain vs GraphRAG Leiden", f"NMI {com['nmi_louvain_vs_leiden']:.2f}")
    m2.caption(f"ARI {com['ari_louvain_vs_leiden']:.2f} on {com['nodes_compared']} shared nodes")
    m3.metric("Tour bottleneck", top)
    m3.caption(f"betweenness {walk['betweenness'][top]:.2f}")
    m4.metric("Link prediction Hits@1", f"{lp['hits@1']:.2f}")
    m4.caption(f"random ranking {lp['random_hits@1']:.2f}")

    criterion("r5", 1)
    st.markdown("#### 1. The graph from text rediscovers station catchments")
    st.write(f"Communities found in the GraphRAG graph, which never saw a coordinate, match the nearest station "
             f"computed from the map: purity {pur['purity']:.2f} against {pur['random_purity_mean']:.2f} when the "
             f"stations are shuffled ({pur['communities']} communities, {pur['members']} members, "
             f"500 shuffles, none reached {pur['purity']:.2f}).")
    table([{"Community's most common nearest station": d["dominant_station"],
            "Members with a known station": d["members_with_station"], "Purity": round(d["purity"], 2)}
           for d in sorted(pur["detail"], key=lambda d: -d["purity"])])
    st.markdown("#### 2. The station serving the most units has no panorama")
    show_image("graph_ml_catchment.png")
    st.caption("Units per station come from the inferred nearestStation (property chain) in the campus KG. "
               "NTUST(Side Gate) serves 20 units in 3 buildings but has no panorama in the 360° tour. "
               "In Knowledge graph & GraphRAG → Explore and query, choose Colour by: Nearest station to see the same catchments.")
    st.markdown("#### 3. A03 Library is the hub of the 360° tour")
    st.write(f"The 13 panoramas and their hotspot links form a tree: every panorama with two or more links is a cut point. "
             f"{top} has the highest betweenness ({walk['betweenness'][top]:.2f}); the two station ends are "
             f"{walk['diameter_clicks']} clicks apart.")
    show_image("graph_ml_walkway.png")
    st.markdown("#### 4. Generic hub entities in the GraphRAG graph")
    show_image("graph_ml_pagerank.png")
    st.caption("High betweenness with low PageRank marks generic hub entities (Taipei City, Credit Card, …): "
               "they connect unrelated parts of the graph, so Hybrid skips them when it looks for paths. "
               "In the GraphRAG graph tab, choose Colour by: Community to see the Leiden communities.")
    st.markdown("#### Link prediction: a negative result")
    st.write(f"Hiding every unit–building edge and ranking the {lp['candidates']} buildings by Adamic-Adar gives "
             f"Hits@1 {lp['hits@1']:.2f} (random {lp['random_hits@1']:.2f}): units are leaves in the extracted graph, "
             "so structure alone cannot recover housedIn. That relation has to come from the curated table.")
    st.markdown("#### Limitations and next steps")
    st.markdown(f"- The extracted graph is small and fragmented ({res['components']} connected parts), so path-based "
                "measures are sensitive to single missing edges.\n"
                "- Purity uses the straight-line nearest station; walking distance through the gates would be a better "
                "ground truth.\n"
                "- Hubs are found by a degree threshold; node classification on the ontology types could learn which "
                "bridges are meaningful.\n"
                "- Next: node embeddings (node2vec or a GNN) on the merged curated and extracted graph, to predict the "
                "nearest station of places known only from text; the Side Gate panorama and one extra hotspot link "
                "(A05–A10 cuts the longest walk from 10 to 7 clicks).")


def show_graphrag_graph(graph, root):
    if graph is None:
        st.info(f"No finished index in `{Path(root).name}` yet. Run `graphrag index --root {Path(root).name}` first.")
        return
    ents = graph["entities"]
    counts = ents["type"].value_counts()
    n_comm, n_top = community_count(root, graph)
    st.markdown(f'<div class="yb-section"><div><h3>GraphRAG graph (extracted from text)</h3><p>Built by GraphRAG from the campus '
                f'and YouBike texts: {len(ents)} entities, {len(graph["relationships"])} relationships, '
                f'{n_comm} communities ({n_top} top-level).</p></div></div>', unsafe_allow_html=True)
    c1, c2, c3, c4 = st.columns([4, 4, 2, 2])
    types = c1.multiselect("Entity types", list(counts.index), default=list(counts.index),
                           format_func=lambda t: f"{t.replace('_', ' ').lower()} ({counts[t]})")
    titles = sorted(ents["title"])
    focus = c2.selectbox("Focus on an entity", ["(whole graph)"] + titles)
    focus = None if focus == "(whole graph)" else focus
    hops = c3.slider("Steps from focus", 1, 3, 1, disabled=focus is None)
    color_by = c4.radio("Colour by", ["Entity type", "Community"])
    hide_isolated = st.checkbox("Hide entities with no relationships", value=True)

    nodes, edges = kg_view.full_graph(graph, types=types, min_degree=1 if hide_isolated else 0, focus=focus,
                                      hops=hops, color_by="community" if color_by == "Community" else "type")
    # Say what the view leaves out, so the count matches the header (348 entities = shown + hidden)
    rels = graph["relationships"]
    left_out = []
    if not focus:
        chosen = ents[ents["type"].isin(types)] if types else ents
        isolated = int((chosen["degree"] < 1).sum()) if hide_isolated else 0
        if isolated:
            left_out.append(f"{isolated} with no relationships")
        if len(chosen) < len(ents):
            left_out.append(f"{len(ents) - len(chosen)} of the types not selected")
    note = f" ({', '.join(left_out)} hidden)" if left_out else (f" around {focus}" if focus else "")
    st.caption(f"Showing {len(nodes)} of {len(ents)} entities{note} and {len(edges)} of {len(rels)} relationships. "
               "Drag to move, scroll to zoom, hover a node or a line for details.")
    if color_by == "Entity type":
        st.markdown(kg_view.legend_html([t for t in counts.index if t in types]), unsafe_allow_html=True)
    else:
        st.caption("Each colour is one community found by the Leiden algorithm; GraphRAG writes one summary report per community.")
    if nodes:
        render_html(kg_view.graph_html(nodes, edges, height=640), height=660)

    # Without a focus, open on the most connected entity rather than the first name in the alphabet
    # (which is a quoted name with no relationships)
    start = focus if focus in titles else ents.sort_values("degree", ascending=False)["title"].iloc[0]
    pick = st.selectbox("Entity details", titles, index=titles.index(start))
    d = kg_view.entity_details(graph, pick)
    if d:
        raw = d.get("type_raw", "").replace("_", " ").lower()
        shown = d["type"].replace("_", " ").lower()
        st.markdown(f"**{d['title']}** · {shown or 'entity'} · {d['degree']} relationships"
                    + (f" · extracted as *{raw}*, outside the schema" if raw and raw != shown else ""))
        st.write(d["description"])
        if d["files"]:
            st.caption("Found in: " + ", ".join(d["files"]))
        for other, desc in d["links"][:30]:
            st.markdown(f"- **{other}**: {desc}")


# ---------------------------------------------------------------- page
st.set_page_config(page_title="Campus YouBike Guide", page_icon="🚲", layout="wide",
                   initial_sidebar_state="expanded")
st.markdown(ui.CSS, unsafe_allow_html=True)
st.session_state.setdefault("mode", "hybrid2")
if st.session_state["mode"] not in {m[0] for m in ui.MODES}:  # e.g. "hybrid" from an older session
    st.session_state["mode"] = "hybrid2"
st.session_state.setdefault("view", "Ask")

root = index_folders()[0]  # graphrag/ (or GRAPHRAG_ROOT); graphrag_test only if the full index is missing
with st.sidebar:
    st.markdown(ui.sidebar_brand(), unsafe_allow_html=True)
    st.markdown('<div class="yb-side-label">Try asking</div>', unsafe_allow_html=True)
    for i, ex in enumerate(EXAMPLES):
        st.button(ex, key=f"ex{i}", on_click=ask_example, args=(ex,))

graph = load_graph(root)

head, switch = st.columns([3, 1.3], vertical_alignment="bottom")
head.markdown(ui.page_header(), unsafe_allow_html=True)
with switch.container(key="viewbar"):
    st.radio("View", list(VIEWS), key="view", horizontal=True, label_visibility="collapsed",
             format_func=lambda v: VIEWS[v])

if st.session_state["view"] == "Knowledge graph":
    show_graph_view(graph, root)
else:
    with st.container(key="composer"):
        with st.form("ask_form", border=False, enter_to_submit=True):
            c1, c2 = st.columns([10, 1.5], vertical_alignment="center")
            c1.text_input("Question", key="question", label_visibility="collapsed",
                          placeholder="Ask about campus YouBike stations, e.g. Which station is closest to the IB building?")
            submitted = c2.form_submit_button("Ask", icon=":material/send:")
        browser_location()
        with st.container(key="modebar"):
            m1, m2, m3 = st.columns(3, vertical_alignment="center")
            with m1:
                mode_menu()
            with m2:
                location_menu()
            hint = "Recorded answers on · Enter to ask" if recorded_mode() else "Enter to ask"
            m3.markdown(f'<div class="yb-hint">{hint}</div>', unsafe_allow_html=True)

    # a question pasted from a list keeps its bullet ("• How do I get from IB to TR?"): drop it
    question = re.sub(r"^[\s•·▪●◦*\-–—]+", "", st.session_state.get("question") or "").strip()
    if (submitted or st.session_state.pop("pending", False)) and question:
        mode = st.session_state["mode"]
        here = st.session_state.get("here")
        cached = demo_cache.load(mode, question) if recorded_mode() else None
        with st.spinner(f"Searching with {ui.MODE[mode][1]} mode. This might take a few minutes..."):
            try:
                res = cached or hybrid.answer(question, mode, root=root, here=here)
                st.session_state["result"] = res
                if not cached:
                    log_query(res)
            except Exception as exc:
                st.session_state["result"] = None
                st.error(f"The query failed: {type(exc).__name__}: {exc}")
                st.info("Check that Ollama is running and that `graphrag index` has finished.")

    res = st.session_state.get("result")
    if res:
        show_answer(res, graph)
    else:
        st.markdown(ui.empty_state(index_stats(root, graph)), unsafe_allow_html=True)
