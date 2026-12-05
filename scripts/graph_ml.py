"""Graph analytics and simple graph machine learning on the project's graphs (rubric section 5).

A. Extracted KG (GraphRAG, 348 entities, 453 relationships), before and after entity resolution
   (scripts/build_kg.py): PageRank and betweenness centrality; Louvain community detection compared
   with GraphRAG's own Leiden communities.
B. Walkway graph (the 13 panoramas of Tour A and their hotspot links): betweenness centrality and
   articulation points.
C. Curated KG after reasoning: station catchment, i.e. how many buildings and organization units
   have each station as their (inferred) nearest station, and whether the station is in the tour.
D. Link prediction on the extracted KG: hide the unit-building edges and rank every building for
   each unit by the Adamic-Adar index; Hits@1, Hits@3 and MRR against the curated housedIn facts.

Outputs: kg/graph_ml.json, kg/graph_ml.md, docs/img/graph_ml_*.png
Usage:   python scripts/build_kg.py && python scripts/graph_ml.py
"""
import csv
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import pandas as pd  # noqa: E402
from rdflib import Graph  # noqa: E402
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "graphrag" / "output"
KG = ROOT / "kg"
IMG = ROOT / "docs" / "img"
SEED = 42

BLUE, ORANGE, INK, MUTED, GRID = "#005BAC", "#E08600", "#0E2A47", "#5B6B80", "#E6EBF2"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.edgecolor": GRID, "axes.labelcolor": INK,
                     "xtick.color": MUTED, "ytick.color": INK, "axes.titlecolor": INK, "axes.titleweight": "bold",
                     "axes.titlesize": 13, "axes.titlelocation": "left"})


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def curated_labels():
    import re
    import unicodedata
    labels = {r["id"]: r["name"] for r in read_csv(ROOT / "data" / "buildings.csv")}
    for u in read_csv(ROOT / "data" / "campus_units.csv"):
        s = unicodedata.normalize("NFKD", u["unit_en"]).encode("ascii", "ignore").decode()
        labels["unit_" + re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower()] = u["unit_en"]
    labels.update({"YouBike_Taipei": "YouBike 2.0 (Taipei)", "Daan_District": "Daan District", "NTU_Dist": "NTU Dist"})
    labels.update({"station_" + s["sno"]: s["snaen"].replace("YouBike2.0_", "") + " station"
                   for s in read_csv(ROOT / "data" / "stations_campus.csv")})
    return labels


# ------------------------------------------------------------------ A. extracted KG

def extracted_graphs():
    ents = pd.read_parquet(OUT / "entities.parquet")
    rels = pd.read_parquet(OUT / "relationships.parquet")
    G = nx.Graph()
    for e in ents.itertuples():
        G.add_node(e.title, type=e.type)
    for r in rels.itertuples():
        w = float(r.weight or 1)
        if G.has_edge(r.source, r.target):
            G[r.source][r.target]["weight"] += w
        else:
            G.add_edge(r.source, r.target, weight=w)
    er = {r["title"]: r["matched"] for r in read_csv(KG / "entity_resolution.csv") if r["matched"]}
    M = nx.Graph()   # one node per curated instance after entity resolution
    for n, d in G.nodes(data=True):
        M.add_node(er.get(n, n), type=d["type"])
    for a, b, d in G.edges(data=True):
        x, y = er.get(a, a), er.get(b, b)
        if x == y:
            continue
        if M.has_edge(x, y):
            M[x][y]["weight"] += d["weight"]
        else:
            M.add_edge(x, y, weight=d["weight"])
    return G, M, er, ents


def top(scores, k=10):
    return sorted(scores.items(), key=lambda kv: -kv[1])[:k]


def centrality(G):
    pr = nx.pagerank(G, weight="weight")
    bt = nx.betweenness_centrality(G, normalized=True)
    return pr, bt


def communities(M, ents, er):
    louvain = nx.community.louvain_communities(M, weight="weight", seed=SEED)
    lou = {n: i for i, c in enumerate(louvain) for n in c}
    comm = pd.read_parquet(OUT / "communities.parquet")
    id2title = dict(zip(ents.id, ents.title))
    leiden = {}
    for c in comm[comm.level == 0].itertuples():
        for eid in c.entity_ids:
            t = id2title.get(eid)
            if t is not None:
                leiden[er.get(t, t)] = c.community
    common = [n for n in lou if n in leiden]
    return louvain, {"louvain_communities": len(louvain), "leiden_level0_communities": int((comm.level == 0).sum()),
                     "nodes_compared": len(common),
                     "nmi_louvain_vs_leiden": round(normalized_mutual_info_score([lou[n] for n in common], [leiden[n] for n in common]), 3),
                     "ari_louvain_vs_leiden": round(adjusted_rand_score([lou[n] for n in common], [leiden[n] for n in common]), 3)}


NEAREST = """PREFIX cy: <http://example.org/campus-youbike/ontology#>
SELECT ?x ?s WHERE { ?x cy:nearestStation ?s . FILTER NOT EXISTS { ?x a cy:ExtractedEntity } }"""


def catchment_purity(louvain, kg, min_size=5, shuffles=500):
    """Do the communities of the extracted graph match station catchments?

    For each community with at least min_size members that have an (inferred) nearest station,
    purity = share of those members whose nearest station is the community's most common one.
    The baseline shuffles the stations among the same members (same sizes, same station mix)."""
    base = "http://example.org/campus-youbike/resource/"
    nearest = {str(x)[len(base):]: str(st)[len(base):] for x, st in kg.query(NEAREST)}
    groups = [[nearest[n] for n in sorted(c, key=str) if n in nearest] for c in louvain]
    groups = [g for g in groups if len(g) >= min_size]

    def purity(gs):
        tot = sum(len(g) for g in gs)
        return sum(Counter(g).most_common(1)[0][1] for g in gs) / tot if tot else 0.0
    observed = purity(groups)
    pool = [x for g in groups for x in g]
    rnd, sims = random.Random(SEED), []
    for _ in range(shuffles):
        rnd.shuffle(pool)
        it, gs = iter(pool), []
        for g in groups:
            gs.append([next(it) for _ in g])
        sims.append(purity(gs))
    detail = [{"members_with_station": len(g), "dominant_station": Counter(g).most_common(1)[0][0],
               "purity": round(Counter(g).most_common(1)[0][1] / len(g), 2)} for g in groups]
    return {"communities": len(groups), "members": len(pool), "purity": round(observed, 3),
            "random_purity_mean": round(sum(sims) / len(sims), 3),
            "p_value": round(sum(x >= observed for x in sims) / len(sims), 4), "detail": detail}


# ------------------------------------------------------------------ B. walkway graph

def walkway():
    nodes = {r["id"]: r for r in read_csv(ROOT / "data" / "walkway_nodes.csv")}
    W = nx.Graph()
    for nid, r in nodes.items():
        W.add_node(nid, name=r["name"], pos=(float(r["lng"]), float(r["lat"])))
    for e in read_csv(ROOT / "data" / "walkway_edges.csv"):
        a, b = nodes[e["from"]], nodes[e["to"]]
        d = math.dist((float(a["lat"]) * 111320, float(a["lng"]) * 100900), (float(b["lat"]) * 111320, float(b["lng"]) * 100900))
        W.add_edge(e["from"], e["to"], metres=d)
    bt = nx.betweenness_centrality(W, normalized=True)
    art = sorted(nx.articulation_points(W))
    ecc = nx.eccentricity(W)
    return W, bt, art, ecc


# ------------------------------------------------------------------ C. station catchment (curated KG)

CATCHMENT = """PREFIX cy: <http://example.org/campus-youbike/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?s ?label (COUNT(DISTINCT ?u) AS ?units) (COUNT(DISTINCT ?b) AS ?buildings) (SAMPLE(?vp) AS ?inTour) WHERE {
  ?s a cy:YouBikeStation ; rdfs:label ?label . FILTER(lang(?label) = "en")
  OPTIONAL { ?u a cy:OrganizationUnit ; cy:nearestStation ?s . FILTER NOT EXISTS { ?u a cy:ExtractedEntity } }
  OPTIONAL { ?b a cy:Building ; cy:nearestStation ?s . FILTER NOT EXISTS { ?b a cy:ExtractedEntity } }
  OPTIONAL { ?vp cy:stationAt ?s }
} GROUP BY ?s ?label ORDER BY DESC(?units)"""


def kg_graph():
    g = Graph()
    g.parse(ROOT / "ontology" / "campus_youbike.ttl")
    g.parse(KG / "campus_kg_full.ttl")
    return g


def catchment(g):
    rows = []
    for r in g.query(CATCHMENT):
        if int(r.units) or int(r.buildings):
            rows.append({"station": str(r.label), "units": int(r.units), "buildings": int(r.buildings),
                         "in_tour": r.inTour is not None})
    return rows


# ------------------------------------------------------------------ D. link prediction

def link_prediction(M):
    """Hide each unit's edges to buildings, rank all buildings by Adamic-Adar, compare with housedIn."""
    buildings = {r["id"] for r in read_csv(ROOT / "data" / "buildings.csv") if r["category"] not in ("gate", "neighbour")}
    units = read_csv(ROOT / "data" / "campus_units.csv")
    import re
    import unicodedata

    def slug(t):
        s = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
        return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower()
    truth = {"unit_" + slug(u["unit_en"]): u["building_id"] for u in units if u["unit_type"] != "facility"}
    cands = sorted(b for b in buildings if b in M)
    present = [(u, b) for u, b in truth.items() if u in M and b in M]
    stated = sum(1 for u, b in present if M.has_edge(u, b))
    ranks, rnd = [], random.Random(SEED)
    for u, b in present:
        H = M.copy()
        for c in cands:
            if H.has_edge(u, c):
                H.remove_edge(u, c)
        scores = {c: s for _, c, s in nx.adamic_adar_index(H, [(u, c) for c in cands])}
        order = sorted(cands, key=lambda c: (-scores[c], rnd.random()))
        ranks.append(order.index(b) + 1)
    n = len(ranks)
    return {"units_with_building": len(truth), "pairs_in_extracted_graph": len(present),
            "pairs_stated_as_edges": stated, "candidates": len(cands),
            "hits@1": round(sum(r == 1 for r in ranks) / n, 3) if n else None,
            "hits@3": round(sum(r <= 3 for r in ranks) / n, 3) if n else None,
            "mrr": round(sum(1 / r for r in ranks) / n, 3) if n else None,
            "random_hits@1": round(1 / len(cands), 3), "random_hits@3": round(3 / len(cands), 3),
            "random_mrr": round(sum(1 / k for k in range(1, len(cands) + 1)) / len(cands), 3)}


# ------------------------------------------------------------------ charts

def bar_chart(items, title, subtitle, path, xlabel, highlight=None, note=None):
    labels = [a for a, _ in items][::-1]
    values = [b for _, b in items][::-1]
    colors = [ORANGE if highlight and highlight(a) else BLUE for a in labels]
    fig, ax = plt.subplots(figsize=(9, 0.42 * len(items) + 1.6), dpi=200)
    ax.barh(labels, values, color=colors, height=0.55)
    for y, v in enumerate(values):
        ax.text(v, y, f" {v:g}", va="center", ha="left", color=INK, fontsize=10)
    ax.set_xlabel(xlabel, color=MUTED)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.xaxis.grid(True, color=GRID, linewidth=1)
    ax.set_axisbelow(True)
    ax.set_xlim(0, max(values) * 1.15)
    fig.suptitle(title, x=0.01, ha="left", fontsize=13, fontweight="bold", color=INK)
    ax.set_title(subtitle, fontsize=10, fontweight="normal", color=MUTED, loc="left")
    if note:
        fig.text(0.01, 0.005, note, fontsize=9, color=MUTED, ha="left", va="bottom")
    fig.tight_layout(rect=(0, 0.04 if note else 0, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def walkway_chart(W, bt, path):
    pos = nx.get_node_attributes(W, "pos")
    hub = max(bt, key=bt.get)
    fig, ax = plt.subplots(figsize=(8.5, 6.8), dpi=200)
    nx.draw_networkx_edges(W, pos, ax=ax, edge_color="#B7C3D3", width=2)
    nx.draw_networkx_nodes(W, pos, ax=ax, node_size=[250 + 3000 * bt[n] for n in W],
                           node_color=[ORANGE if n == hub else BLUE for n in W], edgecolors="white", linewidths=2)
    offset = {"A01": (-14, 10, "right"), "A03": (-6, -26, "right"), "A04": (16, -14, "left"), "A09": (6, 16, "left")}
    for n, (x, y) in pos.items():
        dx, dy, ha = offset.get(n, (12, 4, "left"))
        ax.annotate(f'{n} {W.nodes[n]["name"]}  ({bt[n]:.2f})', (x, y), textcoords="offset points", xytext=(dx, dy),
                    fontsize=8.5, color=INK, ha=ha, fontweight="bold" if n == hub else "normal")
    ax.set_title("Tour A walkway graph: node size = betweenness centrality", fontsize=12, loc="left")
    ax.text(0.0, -0.05, f"{hub} {W.nodes[hub]['name']} lies on {bt[hub]:.0%} of shortest paths between other panoramas. "
            "The graph is a tree: 13 panoramas, 12 links, no loops.", transform=ax.transAxes, fontsize=9, color=MUTED)
    ax.set_axis_off()
    ax.margins(0.2)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


# ------------------------------------------------------------------ main

def main():
    IMG.mkdir(parents=True, exist_ok=True)
    labels = curated_labels()
    G, M, er, ents = extracted_graphs()
    pr_raw, bt_raw = centrality(G)
    pr, bt = centrality(M)

    def name(n):
        if n in labels:
            return labels[n]
        if n.startswith("unit_"):
            return n[5:].replace("_", " ").title()
        return n.title() if n.isupper() else n
    louvain, comm_stats = communities(M, ents, er)
    comm_rows = []
    for i, c in enumerate(sorted(louvain, key=len, reverse=True)[:8]):
        members = sorted(c, key=lambda n: (-pr[n], str(n)))
        types = sorted(Counter(M.nodes[n]["type"] for n in c).items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        comm_rows.append({"size": len(c), "top_members": [name(n) for n in members[:4]],
                          "types": [f"{t} {k}" for t, k in types]})
    W, wbt, art, ecc = walkway()
    kg = kg_graph()
    catch = catchment(kg)
    pur = catchment_purity(louvain, kg)
    for row in pur["detail"]:
        row["dominant_station"] = labels.get(row["dominant_station"], row["dominant_station"])
    lp = link_prediction(M)

    result = {
        "extracted_graph": {"nodes": G.number_of_nodes(), "edges": G.number_of_edges(),
                            "components": nx.number_connected_components(G)},
        "after_entity_resolution": {"nodes": M.number_of_nodes(), "edges": M.number_of_edges(),
                                    "components": nx.number_connected_components(M)},
        "pagerank_top10_before_er": [(n, round(v, 4)) for n, v in top(pr_raw)],
        "pagerank_top10_after_er": [(name(n), round(v, 4)) for n, v in top(pr)],
        "betweenness_top10_after_er": [(name(n), round(v, 4)) for n, v in top(bt)],
        "communities": comm_stats, "largest_communities": comm_rows, "catchment_purity": pur,
        "walkway": {"betweenness": {n: round(v, 3) for n, v in sorted(wbt.items(), key=lambda kv: -kv[1])},
                    "articulation_points": art, "is_tree": nx.is_tree(W), "diameter_clicks": nx.diameter(W),
                    "eccentricity": ecc},
        "station_catchment": catch,
        "link_prediction": lp,
    }
    (KG / "graph_ml.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    bar_chart([(name(n), round(v * 100, 2)) for n, v in top(pr, 12)],
              "Most central entities of the extracted knowledge graph",
              "PageRank (%) after entity resolution merged duplicate names", IMG / "graph_ml_pagerank.png", "PageRank (%)")
    walkway_chart(W, wbt, IMG / "graph_ml_walkway.png")
    tour = {c["station"] for c in catch if c["in_tour"]}
    bar_chart([(c["station"], c["units"]) for c in catch if c["units"]],
              "Station catchment: organization units per nearest station",
              "Nearest station of each unit, inferred by the property chain housedIn o nearestStation",
              IMG / "graph_ml_catchment.png", "organization units (colleges, departments, offices, centres)",
              highlight=lambda s: s not in tour,
              note="Orange: station not covered by the 360° tour (no panorama at the station).")

    md = ["# Graph analytics results", "", "Generated by `python scripts/graph_ml.py`. Numbers below are copied from `kg/graph_ml.json`.", ""]
    md += ["## A. Extracted KG: centrality and communities", "",
           f'Extracted graph: {result["extracted_graph"]["nodes"]} nodes, {result["extracted_graph"]["edges"]} edges, '
           f'{result["extracted_graph"]["components"]} connected components. After entity resolution: '
           f'{result["after_entity_resolution"]["nodes"]} nodes, {result["after_entity_resolution"]["edges"]} edges.', "",
           "| Rank | PageRank before ER | PageRank after ER | Betweenness after ER |", "|---:|---|---|---|"]
    for i in range(10):
        a, b, c = result["pagerank_top10_before_er"][i], result["pagerank_top10_after_er"][i], result["betweenness_top10_after_er"][i]
        md.append(f"| {i + 1} | {a[0]} ({a[1]}) | {b[0]} ({b[1]}) | {c[0]} ({c[1]}) |")
    md += ["", f'Louvain on the resolved graph: {comm_stats["louvain_communities"]} communities; GraphRAG Leiden level 0: '
           f'{comm_stats["leiden_level0_communities"]}. Agreement on {comm_stats["nodes_compared"]} nodes: NMI '
           f'{comm_stats["nmi_louvain_vs_leiden"]}, ARI {comm_stats["ari_louvain_vs_leiden"]}.', "",
           "| Size | Most central members | Main extracted types |", "|---:|---|---|"]
    md += [f'| {c["size"]} | {", ".join(c["top_members"])} | {", ".join(c["types"])} |' for c in comm_rows]
    md += ["", f'Do the communities match station catchments? {pur["communities"]} communities with at least 5 members that have a '
           f'nearest station ({pur["members"]} members): purity {pur["purity"]} (share of members whose nearest station is the '
           f'community\'s most common one), against {pur["random_purity_mean"]} when the stations are shuffled '
           f'(p = {pur["p_value"]}, {500} shuffles).', "", "| Members with a station | Dominant nearest station | Purity |", "|---:|---|---:|"]
    md += [f'| {d["members_with_station"]} | {d["dominant_station"]} | {d["purity"]} |' for d in pur["detail"]]
    md += ["", "## B. Walkway graph (Tour A)", "", f"Articulation points: {', '.join(art)}. Diameter: {nx.diameter(W)} clicks.", "",
           "| Panorama | Betweenness | Eccentricity (clicks) |", "|---|---:|---:|"]
    md += [f"| {n} {W.nodes[n]['name']} | {v:.3f} | {ecc[n]} |" for n, v in sorted(wbt.items(), key=lambda kv: -kv[1])]
    md += ["", "## C. Station catchment (curated KG after reasoning)", "", "| Station | Units | Buildings | In the 360° tour |", "|---|---:|---:|---|"]
    md += [f'| {c["station"]} | {c["units"]} | {c["buildings"]} | {"yes" if c["in_tour"] else "no"} |' for c in catch]
    md += ["", "## D. Link prediction: which building houses a unit?", "",
           f'{lp["units_with_building"]} units have a building in the curated KG; {lp["pairs_in_extracted_graph"]} of them '
           f'(unit and building) are nodes of the resolved extracted graph, and {lp["pairs_stated_as_edges"]} of those pairs are '
           f'stated as an edge by the extraction. With all unit-building edges hidden, Adamic-Adar ranks the true building among '
           f'{lp["candidates"]} candidates:', "",
           "| | Adamic-Adar | Random |", "|---|---:|---:|",
           f'| Hits@1 | {lp["hits@1"]} | {lp["random_hits@1"]} |', f'| Hits@3 | {lp["hits@3"]} | {lp["random_hits@3"]} |',
           f'| MRR | {lp["mrr"]} | {lp["random_mrr"]} |', ""]
    (KG / "graph_ml.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("extracted_graph", "after_entity_resolution", "pagerank_top10_after_er",
                                              "betweenness_top10_after_er", "communities", "link_prediction")},
                     ensure_ascii=False, indent=1))
    print("walkway:", result["walkway"]["betweenness"], art)
    print("catchment:", catch)
    print("communities:", comm_rows)
    print("purity:", pur)


if __name__ == "__main__":
    sys.exit(main())
