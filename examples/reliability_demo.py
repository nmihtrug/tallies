"""tallies.reliability on a task that has nothing to do with spreadsheets: routing support tickets.

Three noisy "model" answers per ticket are voted on; a ticket whose votes split goes to a judge; a low
judge confidence means abstain (send to a human). Then the logged decisions are replayed under a stricter
policy without calling any model.

Run: python examples/reliability_demo.py
"""

from tallies.reliability import AbstainPolicy, Candidate, finalize, replay, vote

# What three sampled model calls answered for each ticket (stand-ins for real LLM outputs).
TICKETS = {
    "T1: my card was charged twice": ["billing", "billing", "Billing "],
    "T2: the app crashes on login": ["tech", "tech", "account"],
    "T3: please change my address": ["account", "billing", "tech"],
}
# What a judge (e.g. a decision model) said for split tickets: (chosen label, probability).
JUDGE = {"T3: please change my address": ("account", 0.42)}


def main() -> None:
    policy = AbstainPolicy()
    records = []
    for ticket, answers in TICKETS.items():
        rec = {"question": ticket, "answer_type": "name", "gates": [], "final": {},
               "candidates": [{"value": a, "source": f"sample_{i}", "weight": 1.0} for i, a in enumerate(answers)]}
        res = vote([Candidate(a, f"sample_{i}") for i, a in enumerate(answers)], "name",
                   policy.threshold("vote_share"))
        if res.split and ticket in JUDGE:
            label, p = JUDGE[ticket]
            rec["gates"].append({"gate": "judge", "p": p, "decision": label, "value": label})
        rec["final"] = finalize(rec, policy)
        records.append(rec)
        f = rec["final"]
        shown = "abstain -> human" if f["abstained"] else f"{f['value'].strip()} (confidence {f['confidence']:.2f})"
        print(f"{ticket:<34} votes={answers}  ->  {shown}")

    strict = AbstainPolicy({"vote_share": 0.9})
    print("\nReplayed with vote_share >= 0.9 (no model calls):")
    for r in replay(records, strict):
        f = r["final"]
        print(f"{r['question']:<34} ->  {'abstain' if f['abstained'] else f['value'].strip()}")


if __name__ == "__main__":
    main()
