"""Basic EDA of the project's data (rubric section 1): sizes, distributions, coverage.

Writes kg/dataset_stats.json and prints a summary.  Usage: python scripts/dataset_stats.py
"""
import csv
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    d = ROOT / "data"
    buildings, units, stations = read(d / "buildings.csv"), read(d / "campus_units.csv"), read(d / "stations_campus.csv")
    docs = sorted((ROOT / "graphrag" / "input").glob("*.txt"))
    groups = Counter(p.stem.split("_")[0] if not p.stem.startswith("faq") else "faq" for p in docs)
    words = [len(p.read_text(encoding="utf-8").split()) for p in docs]
    out = {
        "places": {"rows": len(buildings), "by_category": Counter(b["category"] for b in buildings).most_common(),
                   "with_coordinates": sum(1 for b in buildings if b["lat"]),
                   "with_chinese_name": sum(1 for b in buildings if b["name_zh"]),
                   "aliases_total": sum(len([a for a in b["aliases"].split("|") if a]) for b in buildings),
                   "coord_source": Counter(b["coord_source"].split(" (")[0] for b in buildings).most_common()},
        "units": {"rows": len(units), "by_type": Counter(u["unit_type"] for u in units).most_common(),
                  "buildings_used": len({u["building_id"] for u in units}),
                  "top_buildings": Counter(u["building_id"] for u in units).most_common(5)},
        "stations": {"rows": len(stations), "by_area": Counter(s["sareaen"] for s in stations).most_common(),
                     "distance_to_nearest_campus_place_m": {
                         "min": min(int(s["nearest_place_m"]) for s in stations),
                         "median": statistics.median(int(s["nearest_place_m"]) for s in stations),
                         "max": max(int(s["nearest_place_m"]) for s in stations)}},
        "walkway": {"panoramas": len(read(d / "walkway_nodes.csv")), "links": len(read(d / "walkway_edges.csv"))},
        "screen_messages": len(read(d / "screen_messages.csv")),
        "photos": len(read(d / "place_photos.csv")),
        "corpus": {"files": len(docs), "by_group": groups.most_common(), "words_total": sum(words),
                   "words_median": statistics.median(words), "words_max": max(words)},
    }
    snap = d / "raw" / "snapshots.csv"
    if snap.exists():
        s = pd.read_csv(snap)
        out["snapshots"] = {"rows": len(s), "stations": int(s["sno"].nunique()), "from": s["time"].min(), "to": s["time"].max(),
                            "times": int(s["time"].nunique()), "share_inactive": round(float((s["act"] != 1).mean()), 4)}
    graph = ROOT / "graphrag" / "output"
    if (graph / "entities.parquet").exists():
        e = pd.read_parquet(graph / "entities.parquet")
        r = pd.read_parquet(graph / "relationships.parquet")
        t = pd.read_parquet(graph / "text_units.parquet")
        out["graphrag_index"] = {"documents": len(pd.read_parquet(graph / "documents.parquet")), "text_units": len(t),
                                 "tokens_per_text_unit_median": int(t["n_tokens"].median()),
                                 "entities": len(e), "relationships": len(r),
                                 "entity_types": e["type"].value_counts().to_dict(),
                                 "communities": len(pd.read_parquet(graph / "communities.parquet"))}
    q = read(ROOT / "eval" / "questions.csv")
    out["evaluation_questions"] = {"rows": len(q), "by_type": Counter(x["type"] for x in q).most_common()}
    (ROOT / "kg").mkdir(exist_ok=True)
    (ROOT / "kg" / "dataset_stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    sys.exit(main())
