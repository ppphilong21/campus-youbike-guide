"""The five questions of the RAG vs GraphRAG comparison (rubric section 4), with both answers in full.

Basic = traditional RAG (vector search over text chunks); Hybrid = this project's GraphRAG
(graph route, mode "hybrid2"). Answers and hand labels come from the evaluation runs
(eval/results/main.jsonl, route.jsonl, manual_labels.csv). Writes eval/results/rag_vs_graphrag_5.md.
Usage:  python scripts/rag_vs_graphrag.py
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "eval" / "results"
IDS = ["M01", "S02", "R07", "M03", "M04"]
LABEL = {"1": "right", "0.5": "partly right", "0": "wrong"}


def main():
    q = {r["id"]: r for r in csv.DictReader(open(ROOT / "eval" / "questions.csv", encoding="utf-8"))}
    lab = {(r["system"], r["id"]): r for r in csv.DictReader(open(RES / "manual_labels.csv", encoding="utf-8"))}
    ans = {}
    for name in ("main.jsonl", "route.jsonl"):
        for line in open(RES / name, encoding="utf-8"):
            d = json.loads(line)
            ans[(d["mode"], d["id"])] = d
    out = ["# RAG vs GraphRAG: the five questions in full", "",
           "Basic = traditional RAG (vector search over text chunks). Hybrid = this project's GraphRAG "
           "(graph route over the GraphRAG knowledge graph plus computed facts). Same local model "
           "(qwen3:4b-instruct) for both. Labels were given by hand (`eval/results/manual_labels.csv`).", ""]
    for i in IDS:
        out += [f"## {i} ({q[i]['type']}): {q[i]['question']}", "", f"**Reference:** {q[i]['reference_answer']}", ""]
        for mode, name in (("basic", "Basic (vector RAG)"), ("hybrid2", "Hybrid (GraphRAG, graph route)")):
            d, l = ans[(mode, i)], lab[(mode, i)]
            note = f" ({l['note']})" if l["note"] else ""
            out += [f"**{name}**: {LABEL[l['manual']]}{note}, {d['seconds']:.0f} s", "", "> " + d["answer"].strip().replace("\n", "\n> "), ""]
    (RES / "rag_vs_graphrag_5.md").write_text("\n".join(out), encoding="utf-8")
    print("wrote", RES / "rag_vs_graphrag_5.md")


if __name__ == "__main__":
    sys.exit(main())
