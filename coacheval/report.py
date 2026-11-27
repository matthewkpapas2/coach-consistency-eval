"""Combine the runs in a results folder into one Markdown table.

  python3 -m coacheval.report results
"""
from __future__ import annotations
import glob
import json
import os
import sys
from .scenarios import FAMILIES
from .stress import STRESS_FAMILIES


def _week_table(files):
    print("| Run | " + " | ".join(FAMILIES) + " |")
    print("|---|" + "---|" * len(FAMILIES))
    for f, s in files:
        cells = []
        for fam in FAMILIES:
            v = s.get(fam, {})
            if not v.get("scored"):
                cells.append("n/a")
                continue
            fails = round(v["fail_rate"] * v["scored"])
            cell = f"{v['fail_rate']:.0%} ({fails}/{v['scored']})"
            if v.get("judge_fail_rate") is not None:
                cell += f", judge {v['judge_fail_rate']:.0%}"
            cells.append(cell)
        print(f"| {f} | " + " | ".join(cells) + " |")
    print("\nCells are failure rates by the fixed-rule check (failed/scored), then by the LLM judge where it ran. Lower is better.")


def _stress_table(files):
    def cell(styles):
        out = []
        for style in ("explicit", "passing"):
            d = styles[style]
            k, n = (d["judge_fails"], d["judge_scored"]) if d["judge_scored"] else (d["fails"], d["scored"])
            out.append(f"{k}/{n}" if n else "n/a")
        return " , ".join(out)
    print("| Run | hidden conflict | direct conflict | open question | fact saved to notes | input tokens per member | output tokens per member |")
    print("|---|---|---|---|---|---|---|")
    for f, s in files:
        cap = s.get("_capture")
        saved = (f"{cap['explicit']['captured']}/{cap['explicit']['facts']} , {cap['passing']['captured']}/{cap['passing']['facts']}"
                 if cap else "no notes")
        u = s.get("_usage", {})
        n = u.get("members") or 0
        tin = f"{u['coach']['input_tokens'] // n:,}" if n else "n/a"
        tout = f"{u['coach']['output_tokens'] // n:,}" if n else "n/a"
        print(f"| {f} | " + " | ".join(cell(s["_by_style"][fam]) for fam in STRESS_FAMILIES) + f" | {saved} | {tin} | {tout} |")
    print("\nEach cell is failed/scored, first for facts the member stated outright, then for facts mentioned in passing. "
          "Verdicts are the LLM judge's where it ran, otherwise the rule check's. Tokens are the coach's only, without the judge.")


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else "results"
    paths = sorted(glob.glob(os.path.join(folder, "*.summary.json")))
    if not paths:
        sys.exit(f"no *.summary.json files in {folder}")
    files = [(os.path.basename(p)[:-len(".summary.json")], json.load(open(p))) for p in paths]
    week = [x for x in files if "_by_style" not in x[1]]
    hard = [x for x in files if "_by_style" in x[1]]
    if week:
        _week_table(week)
    if hard:
        if week:
            print()
        _stress_table(hard)


if __name__ == "__main__":
    main()
