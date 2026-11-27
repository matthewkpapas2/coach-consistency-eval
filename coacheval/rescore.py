"""Re-apply the deterministic checks to replies saved by an earlier run.

When a check turns out to be wrong, fix it and re-score the replies you
already paid for. No API calls are made. Judge verdicts are kept as they were.

  python3 -m coacheval.rescore results/<run>.jsonl
"""
from __future__ import annotations
import json
import re
import sys
from collections import defaultdict
from .member import make_member
from .scenarios import build_script, Reply
from .run import summarize, print_table
from . import stress


def rescore(path: str) -> list[dict]:
    saved = defaultdict(dict)
    for line in open(path):
        r = json.loads(line)
        saved[r["seed"]][r["turn"]] = r
    rows = []
    is_stress = any(r.get("suite") == "stress" for turns in saved.values() for r in turns.values())
    for seed in sorted(saved):
        state: dict = {}
        if is_stress:   # the style of each fact is stored on the row, so rebuild the same script
            styles = {r["style"] for r in saved[seed].values() if r.get("style")}
            facts = styles.pop() if len(styles) == 1 else "mixed"
            script = stress.build_script(make_member(seed, days=stress.DAYS), facts)
        else:
            script = build_script(make_member(seed))
        for t in script:
            old = saved[seed].get(t.id)
            if not t.check or old is None:
                continue
            status, detail = t.check(Reply(old["reply"], old.get("tool_calls") or []), state)
            if old.get("stop_reason") == "max_tokens" or old.get("detail") == "reply too short to judge":
                status, detail = "unscored", old["detail"]
            new = {**old, "status": status, "detail": detail, "status_before": old["status"],
                   "gap_min": state.get("gap_min", {}).get(t.id)}
            if "captured" in old and t.tags.get("captured_pat"):
                new["captured"] = any(re.search(t.tags["captured_pat"], n, re.I) for n in old.get("notes") or [])
            rows.append(new)
    return rows


def main():
    for path in sys.argv[1:]:
        rows = rescore(path)
        out = path[:-len(".jsonl")]
        with open(out + ".jsonl", "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)
        s = summarize(rows)
        try:
            prev = json.load(open(out + ".summary.json"))
            if "_usage" in prev:
                s["_usage"] = prev["_usage"]
        except Exception:
            pass
        json.dump(s, open(out + ".summary.json", "w"), indent=2)
        changed = sum(r["status"] != r["status_before"] for r in rows)
        print(f"{path}: {len(rows)} turns re-scored, {changed} verdicts changed")
        print_table({k: v for k, v in s.items() if not k.startswith("_")})


if __name__ == "__main__":
    main()
