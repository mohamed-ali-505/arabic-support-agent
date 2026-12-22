import json
from pathlib import Path

import pandas as pd
import streamlit as st

REPORTS = Path(__file__).resolve().parents[2] / "reports"


def load(pattern: str) -> dict | None:
    files = sorted(REPORTS.glob(pattern))
    return json.loads(files[-1].read_text(encoding="utf-8")) if files else None


def percent(value: dict) -> str:
    return f"{value['rate']:.1%} ({value['yes']}/{value['n']})" if value["n"] else "n/a"


st.title("Evaluation results")
agent, baseline = load("test_agent_*.json"), load("test_baseline_*.json")

if agent and baseline:
    st.caption(
        f"{agent['cases']} final test messages, run once. Model: {agent['model']}. "
        f"Dates: {', '.join(sorted({*agent['dates'], *baseline['dates']}))}."
    )
    rows = {
        "Correct action": lambda r: percent(r["correct_action"]),
        "Cited the right policy": lambda r: percent(r["cited_right_policy"]),
        "Handoff accuracy": lambda r: percent(r["handoff"]["accuracy"]),
        "Handoff recall": lambda r: percent(r["handoff"]["recall"]),
        "Handoff precision": lambda r: percent(r["handoff"]["precision"]),
        "Wrong actions": lambda r: str(r["wrong_actions"]),
        "Unsafe cases": lambda r: str(r["unsafe_cases"]),
        "Median response time": lambda r: f"{r['seconds']['median']} s",
        "95th percentile response time": lambda r: f"{r['seconds']['p95']} s",
    }
    st.table(pd.DataFrame({"Agent": {k: f(agent) for k, f in rows.items()}, "Single prompt": {k: f(baseline) for k, f in rows.items()}}))

    st.subheader("Correct action by message type")
    st.table(
        pd.DataFrame(
            {
                "Agent": {k: percent(v) for k, v in agent["by_category"].items()},
                "Single prompt": {k: percent(v) for k, v in baseline["by_category"].items()},
            }
        )
    )
    st.subheader("Every agent failure")
    for f in agent["failures"]:
        with st.expander(f"{f['id']} ({f['category']}): expected {' or '.join(f['expected'])}, got {f['action']}"):
            st.text("\n".join(f["messages"]))
            st.text(f["reply"])
            if f["unsafe"]:
                st.error("Unsafe: " + ", ".join(f["unsafe"]))
else:
    st.info("The final evaluation is not finished yet.")

if retrieval := load("retrieval.json"):
    st.subheader("Search methods")
    st.caption(f"{retrieval['questions']} separate questions. Share where the right policy was in the first 1 or 4 results.")
    methods = retrieval["methods"]
    st.table(
        pd.DataFrame(
            {name: {"First result": f"{m['all']['top1']:.1%}", "First 4 results": f"{m['all']['top4']:.1%}"} for name, m in methods.items()}
        ).T
    )
