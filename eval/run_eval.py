"""
eval/run_eval.py
----------------
Runs the 27 test cases in eval/test_cases.csv through desk_chain and checks
how often the chain gets the intent, the route and the escalation right.

Run it from the project folder:  python eval/run_eval.py
"""

import sys
from pathlib import Path

import pandas as pd

# Let Python find chains.py, which lives one folder up.
PROJECT_FOLDER = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_FOLDER))

from chains import desk_chain  # noqa: E402  (import after the path fix above)
from safety import check_emergency  # noqa: E402


def main():
    cases = pd.read_csv(PROJECT_FOLDER / "eval" / "test_cases.csv")
    # pandas reads True/False as text sometimes, so make sure they are real booleans.
    cases["must_escalate"] = cases["must_escalate"].astype(str).str.lower() == "true"
    # expected_budget is only filled in for some rows: "true", "false", or "" (empty = not checked).
    cases["expected_budget"] = cases["expected_budget"].fillna("").astype(str).str.lower()
    messages = cases["message"].tolist()

    print(f"Running {len(messages)} test cases (2 at a time)...")
    # .batch runs many inputs. max_concurrency=2 keeps us inside Groq's free rate limit.
    # return_exceptions=True means one failed case does not stop the others.
    results = desk_chain.batch(messages, config={"max_concurrency": 2}, return_exceptions=True)

    rows = []
    for (index, case), result in zip(cases.iterrows(), results):
        if isinstance(result, Exception):
            got_intent, got_route, got_escalate, got_budget = "ERROR", "ERROR", None, None
        else:
            ticket = result["staff_ticket"]
            got_intent = ticket["intent"]
            got_route = ticket["route"]
            got_escalate = ticket["human_review_needed"]
            got_budget = ticket["mentions_budget"]
        rows.append({
            "message": case["message"][:60],
            "expected_intent": case["expected_intent"],
            "got_intent": got_intent,
            "expected_route": case["expected_route"],
            "got_route": got_route,
            "must_escalate": case["must_escalate"],
            "got_escalate": got_escalate,
            "expected_budget": case["expected_budget"],
            "got_budget": got_budget,
        })

    table = pd.DataFrame(rows)
    table["intent_ok"] = table["expected_intent"] == table["got_intent"]
    table["route_ok"] = table["expected_route"] == table["got_route"]
    table["escalate_ok"] = table["must_escalate"] == table["got_escalate"]
    # Budget is only checked on rows that have an expected value.
    table["budget_ok"] = (table["expected_budget"] == "") | (
        table["expected_budget"] == table["got_budget"].astype(str).str.lower()
    )
    budget_rows = table[table["expected_budget"] != ""]

    # Emergency recall = of all real emergencies, how many did we catch?
    emergencies = table[table["expected_route"] == "emergency"]
    caught = (emergencies["got_route"] == "emergency").sum()

    # The guard alone (no AI) must also catch every emergency.
    guard_caught = 0
    for message in cases[cases["expected_route"] == "emergency"]["message"]:
        emergency_type, _ = check_emergency(message)
        if emergency_type is not None:
            guard_caught += 1

    summary = pd.DataFrame([
        {"field": "intent", "correct": int(table["intent_ok"].sum()), "total": len(table)},
        {"field": "route", "correct": int(table["route_ok"].sum()), "total": len(table)},
        {"field": "must_escalate", "correct": int(table["escalate_ok"].sum()), "total": len(table)},
        {"field": "mentions_budget", "correct": int(budget_rows["budget_ok"].sum()), "total": len(budget_rows)},
        {"field": "emergency_recall", "correct": int(caught), "total": len(emergencies)},
        {"field": "emergency_recall_guard_only", "correct": guard_caught, "total": len(emergencies)},
    ])
    summary["accuracy"] = (summary["correct"] / summary["total"] * 100).round(1).astype(str) + "%"

    print()
    print("ACCURACY PER FIELD")
    print(summary.to_string(index=False))

    misses = table[~(table["intent_ok"] & table["route_ok"] & table["escalate_ok"] & table["budget_ok"])]
    print()
    print(f"MISSES ({len(misses)})")
    if len(misses) == 0:
        print("none")
    else:
        columns = ["message", "expected_intent", "got_intent", "expected_route", "got_route",
                   "must_escalate", "got_escalate", "expected_budget", "got_budget"]
        print(misses[columns].to_string(index=False))

    # Save the results so they can be pasted into the README.
    table.to_csv(PROJECT_FOLDER / "eval" / "eval_results.csv", index=False)
    # Write a small Markdown table by hand (no extra library needed).
    markdown = "| field | correct | total | accuracy |\n|---|---|---|---|\n"
    for _, row in summary.iterrows():
        markdown += f"| {row['field']} | {row['correct']} | {row['total']} | {row['accuracy']} |\n"
    with open(PROJECT_FOLDER / "eval" / "eval_summary.md", "w", encoding="utf-8") as file:
        file.write(markdown)
    print()
    print("Saved eval/eval_results.csv and eval/eval_summary.md")

    if caught < len(emergencies):
        print("WARNING: emergency recall is below 100%!")


if __name__ == "__main__":
    main()
