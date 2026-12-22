"""Compare keyword, vector and hybrid search. Saves reports/retrieval.json."""

import csv
import json
from datetime import date

from src.config import ROOT
from src.retrieval import EMBEDDING_MODEL, Retriever


def main():
    with open(ROOT / "eval" / "retrieval_questions.csv", encoding="utf-8") as f:
        questions = list(csv.DictReader(f))
    styles = ["all", *dict.fromkeys(q["style"] for q in questions)]
    report = {"date": date.today().isoformat(), "embedding_model": EMBEDDING_MODEL, "questions": len(questions), "methods": {}}
    for method in ("keyword", "vector", "hybrid"):
        retriever = Retriever(method)
        results = []
        for q in questions:
            docs = [c["doc"] for c in retriever.search(q["question"])]
            results.append({"style": q["style"], "top1": docs[:1] == [q["doc"]], "top4": q["doc"] in docs, "question": q["question"]})
        report["methods"][method] = {
            style: {
                "n": len(group := [r for r in results if style in ("all", r["style"])]),
                "top1": round(sum(r["top1"] for r in group) / len(group), 3),
                "top4": round(sum(r["top4"] for r in group) / len(group), 3),
            }
            for style in styles
        }
        report["methods"][method]["missed_top4"] = [r["question"] for r in results if not r["top4"]]
    out = ROOT / "reports" / "retrieval.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
