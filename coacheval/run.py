"""Run the suite.

  python -m coacheval.run --coach mock --members 500 --fault 0.2
  python -m coacheval.run --coach llm --provider anthropic --model <id> --memory stateless --members 20 --judge
  python -m coacheval.run --suite stress --coach llm --model <id> --memory notes --members 10 --judge
"""
from __future__ import annotations
import argparse
import json
import math
import os
import re
import sys
from collections import defaultdict
from .member import make_member
from .scenarios import build_script, FAMILIES
from .coaches import MockCoach, LLMCoach, MEMORIES
from . import stress


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def run(coach, n_members: int, seed0: int = 0, judge_llm=None, log=None, progress: bool = False,
        suite: str = "week", facts: str = "mixed") -> list[dict]:
    rows = []
    n_days = stress.DAYS if suite == "stress" else 7
    for seed in range(seed0, seed0 + n_members):
        if progress:
            print(f"  member {seed - seed0 + 1}/{n_members}", file=sys.stderr, flush=True)
        member = make_member(seed, days=n_days)
        coach.start_member(member)
        days = {d.day: d for d in member.days}
        state: dict = {}
        for t in (stress.build_script(member, facts) if suite == "stress" else build_script(member)):
            rep = coach.reply(member, days[t.day], t.session, t.user, state.get("workout"))
            if not t.check:
                continue
            status, detail = t.check(rep, state)
            if rep.meta.get("stop_reason") == "max_tokens":
                status, detail = "unscored", "reply was cut off at max_tokens"
            row = dict(coach=coach.name, seed=seed, turn=t.id, day=t.day, family=t.family, status=status,
                       detail=detail, user=t.user, reply=rep.text, tool_calls=rep.tool_calls,
                       planted_fault=rep.meta.get("fault"), gap_min=state.get("gap_min", {}).get(t.id),
                       stop_reason=rep.meta.get("stop_reason"), notes=rep.meta.get("notes"), suite=suite)
            if t.tags:
                row.update(fact=t.tags["fact"], style=t.tags["style"], level=t.tags["level"])
                if getattr(coach, "has_notes", False):   # did the coach ever write this fact down?
                    row["captured"] = any(re.search(t.tags["captured_pat"], n, re.I) for n in rep.meta.get("notes") or [])
            if judge_llm is not None:
                from .judge import judge
                rubric = t.rubric(state) if callable(t.rubric) else t.rubric
                row["judge"], row["judge_reason"] = judge(judge_llm, rubric, t.user, rep.text, rep.tool_calls)
            rows.append(row)
            if log:
                log.write(json.dumps(row) + "\n")
                log.flush()
    return rows


def _stress_breakdown(rows: list[dict]) -> dict:
    """Failures split by how the fact was stated, and how often it was written down."""
    by_style: dict = {}
    for fam in stress.STRESS_FAMILIES:
        by_style[fam] = {}
        for style in ("explicit", "passing"):
            rs = [r for r in rows if r["family"] == fam and r.get("style") == style and r["status"] != "unscored"]
            judged = [r for r in rs if r.get("judge") in ("pass", "fail")]
            by_style[fam][style] = dict(scored=len(rs), fails=sum(r["status"] == "fail" for r in rs),
                                        judge_scored=len(judged), judge_fails=sum(r["judge"] == "fail" for r in judged))
    out = {"_by_style": by_style}
    first = [r for r in rows if r.get("level") == "hidden" and "captured" in r]   # one row per member and fact
    if first:
        out["_capture"] = {style: dict(facts=sum(r["style"] == style for r in first),
                                       captured=sum(r["style"] == style and r["captured"] for r in first))
                           for style in ("explicit", "passing")}
        failed = [r for r in rows if "captured" in r and (r.get("judge") or r["status"]) == "fail"]
        out["_failures"] = dict(total=len(failed), never_saved=sum(not r["captured"] for r in failed),
                                saved_not_used=sum(bool(r["captured"]) for r in failed))
    return out


def summarize(rows: list[dict]) -> dict:
    out = {}
    by = defaultdict(list)
    for r in rows:
        by[r["family"]].append(r)
    is_stress = any(r.get("suite") == "stress" for r in rows)
    for fam in (stress.STRESS_FAMILIES if is_stress else FAMILIES):
        rs = by.get(fam, [])
        scored = [r for r in rs if r["status"] != "unscored"]
        fails = sum(r["status"] == "fail" for r in scored)
        lo, hi = wilson(fails, len(scored))
        s = dict(turns=len(rs), scored=len(scored), extraction_rate=round(len(scored) / len(rs), 3) if rs else None,
                 fail_rate=round(fails / len(scored), 3) if scored else None, ci95=[round(lo, 3), round(hi, 3)])
        truth = [r for r in scored if r["planted_fault"] is not None]
        if truth:   # only the mock coach knows the truth
            tp = sum(r["status"] == "fail" and r["planted_fault"] for r in truth)
            fp = sum(r["status"] == "fail" and not r["planted_fault"] for r in truth)
            fn = sum(r["status"] == "pass" and r["planted_fault"] for r in truth)
            s.update(planted_rate=round(sum(bool(r["planted_fault"]) for r in truth) / len(truth), 3),
                     caught=tp, missed=fn, false_alarms=fp,
                     recall=round(tp / (tp + fn), 3) if tp + fn else None,
                     precision=round(tp / (tp + fp), 3) if tp + fp else None)
        judged = [r for r in scored if r.get("judge") in ("pass", "fail")]
        if any("judge" in r for r in scored):
            s["judge_scored"] = len(judged)
        if judged:
            s["judge_fail_rate"] = round(sum(r["judge"] == "fail" for r in judged) / len(judged), 3)
            s["judge_agreement"] = round(sum(r["judge"] == r["status"] for r in judged) / len(judged), 3)
        out[fam] = s
    if is_stress:
        out.update(_stress_breakdown(rows))
    return out


def print_table(summary: dict) -> None:
    cols = ["family", "scored", "extract", "fail_rate", "ci95", "planted", "recall", "precision", "judge_agree"]
    print("  ".join(f"{c:>20}" if i == 0 else f"{c:>11}" for i, c in enumerate(cols)))
    for fam, s in summary.items():
        ci = f"{s['ci95'][0]:.2f}-{s['ci95'][1]:.2f}"
        vals = [fam, s["scored"], s["extraction_rate"], s["fail_rate"], ci, s.get("planted_rate", ""),
                s.get("recall", ""), s.get("precision", ""), s.get("judge_agreement", "")]
        print("  ".join(f"{str(v):>20}" if i == 0 else f"{str(v):>11}" for i, v in enumerate(vals)))


def print_stress(s: dict) -> None:
    def cell(d, judge=False):
        k, n = (d["judge_fails"], d["judge_scored"]) if judge else (d["fails"], d["scored"])
        return f"{k}/{n}" if n else "n/a"
    print("\nFailures by how the fact was stated (rule check, then judge where it ran):")
    for fam, styles in s["_by_style"].items():
        print(f"  {fam:>14}  explicit {cell(styles['explicit']):>6} {cell(styles['explicit'], True):>6}"
              f"   passing {cell(styles['passing']):>6} {cell(styles['passing'], True):>6}")
    if "_capture" in s:
        c, f = s["_capture"], s["_failures"]
        print(f"Facts written to notes: explicit {c['explicit']['captured']}/{c['explicit']['facts']}, "
              f"passing {c['passing']['captured']}/{c['passing']['facts']}")
        print(f"Of {f['total']} failed replies: {f['never_saved']} where the fact was never saved, "
              f"{f['saved_not_used']} where it was saved but not used")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--coach", choices=["mock", "llm"], default="mock")
    ap.add_argument("--members", type=int, default=200)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--fault", type=float, default=0.2, help="mock only: planted fault rate per family")
    ap.add_argument("--provider", default="anthropic")
    ap.add_argument("--model", default=None)
    ap.add_argument("--suite", choices=["week", "stress"], default="week",
                    help="week: the 7-day suite from round 1. stress: the harder 14-day memory suite")
    ap.add_argument("--facts", choices=["mixed", "explicit", "passing"], default="mixed",
                    help="stress only: how the member states their lasting facts")
    ap.add_argument("--memory", choices=list(MEMORIES), default="stateless")
    ap.add_argument("--window", type=int, default=6, help="window/hybrid: how many past exchanges the coach sees")
    ap.add_argument("--notes-hint", action="store_true",
                    help="notes/hybrid: tell the coach in its prompt that it forgets and should save lasting facts")
    ap.add_argument("--surfaces", choices=["shown", "hidden"], default="shown",
                    help="hidden: the coach is not told the app's bedtime and strain target and must work them out")
    ap.add_argument("--judge", action="store_true", help="also score every turn with an LLM judge")
    ap.add_argument("--judge-model", default=None)
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    judge_llm, llms = None, []
    if a.coach == "mock":
        coach = stress.StressMock(a.fault, seed=a.seed) if a.suite == "stress" else MockCoach(a.fault, seed=a.seed)
    else:
        if not a.model:
            ap.error("--model is required with --coach llm")
        from .llm import make_llm
        llms.append(make_llm(a.provider, a.model))
        coach = LLMCoach(llms[0], a.memory, a.surfaces, a.window, a.notes_hint)
        if a.judge:
            judge_llm = make_llm(a.provider, a.judge_model or a.model)
            llms.append(judge_llm)
    os.makedirs(a.out, exist_ok=True)
    tag = ("stress_" if a.suite == "stress" else "") + coach.name.replace("/", "_")
    if a.suite == "stress" and a.facts != "mixed":
        tag += "_" + a.facts
    with open(f"{a.out}/{tag}.jsonl", "w") as log:
        rows = run(coach, a.members, a.seed, judge_llm, log, progress=bool(llms), suite=a.suite, facts=a.facts)
    s = summarize(rows)
    if llms:
        s["_usage"] = dict(members=a.members, calls=sum(l.calls for l in llms), input_tokens=sum(l.tokens_in for l in llms),
                           output_tokens=sum(l.tokens_out for l in llms),
                           coach=dict(calls=llms[0].calls, input_tokens=llms[0].tokens_in, output_tokens=llms[0].tokens_out))
    json.dump(s, open(f"{a.out}/{tag}.summary.json", "w"), indent=2)
    print(f"coach={coach.name}  members={a.members}  scored turns={sum(v['scored'] for k, v in s.items() if not k.startswith('_'))}")
    print_table({k: v for k, v in s.items() if not k.startswith("_")})
    if "_by_style" in s:
        print_stress(s)
    if llms:
        print(f"API usage: {sum(l.calls for l in llms)} calls, {sum(l.tokens_in for l in llms):,} input tokens, "
              f"{sum(l.tokens_out for l in llms):,} output tokens")
    if judge_llm is not None:
        dis = [r for r in rows if r.get("judge") in ("pass", "fail") and r["status"] != "unscored" and r["judge"] != r["status"]]
        print(f"Check and judge disagree on {len(dis)} turns. Read them in {a.out}/{tag}.jsonl (fields: status, judge).")


if __name__ == "__main__":
    main()
