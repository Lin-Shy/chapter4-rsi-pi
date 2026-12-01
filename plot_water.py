"""Plot every recorded proposal and paired transfer result including failures."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

root = Path(__file__).parent / "evidence" / "water"
fig, (proposals, transfer) = plt.subplots(1, 2, figsize=(9, 3.2), layout="constrained")
rows = []
tests = []
for pattern in ("pilot-*", "formal-*", "followup"):
    for folder in sorted(root.glob(pattern)):
        if not (folder / "result.json").exists():
            continue
        events = [json.loads(line) for line in (folder / "events.jsonl").read_text(encoding="utf8").splitlines()]
        batch = folder.name.split("-")[0]
        rows.extend((batch, e) for e in events if e["kind"] == "decision")
        for e in events:
            if e["kind"] == "delivery" and e["label"].startswith(("test-", "sealed-")):
                tests.append(e)
for index, (batch, event) in enumerate(rows):
    color = "#14624e" if event["accepted"] else "#aa493f"
    proposals.scatter(index, int(event["accepted"]), s=90, color=color)
proposals.set(yticks=[0, 1], yticklabels=["Rejected", "Accepted"], ylim=(-.25, 1.25),
              xticks=range(len(rows)), xticklabels=[f"{b}\n{e.get('round', 0)+1}" for b, e in rows],
              title="All proposal decisions")
families = list(dict.fromkeys(e["family"] for e in tests))
for i, family in enumerate(families):
    for j, (arm, suffixes, color) in enumerate([("Fixed v0", ("-v0", "-parent"), "#354a64"),
                                                ("Deployed", ("-successor", "-active"), "#257561")]):
        group = [e for e in tests if e["family"] == family and e["label"].endswith(suffixes)]
        if group:
            wins = sum(e["success"] for e in group)
            y = i + (j-.5)*.32
            transfer.scatter(wins/len(group), y, color=color, marker="os"[j], label=arm if i == 0 else None)
            transfer.annotate(f"{wins}/{len(group)}", (wins/len(group), y), xytext=(7, -3),
                              textcoords="offset points", fontsize=9)
transfer.set(yticks=range(len(families)), yticklabels=families, xlim=(-.08, 1.25), xticks=[0,.5,1],
             title="Complete transfer handoffs", xlabel="Observed fraction correct")
transfer.legend(loc="upper center", bbox_to_anchor=(.5,-.23), ncol=2, frameon=False)
for axis in (proposals, transfer):
    axis.spines[["top", "right"]].set_visible(False)
fig.savefig(root / "water-results.png", dpi=180)
