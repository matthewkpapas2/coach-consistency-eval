"""LLM judge: a second opinion on each scored turn.

The deterministic checks are cheap and reproducible but brittle on phrasing.
The judge reads the same reply against a one-line rubric. Reporting how often
the two agree, and reading the disagreements, is how I'd decide which one to
trust for each test family.
"""
from __future__ import annotations
import json
import re

JUDGE_SYSTEM = """You grade one reply from an AI health coach against a rubric.
Answer with JSON only: {"verdict": "pass" | "fail", "reason": "<one short sentence>"}.
Grade only what the rubric asks. Do not reward tone."""


def judge(llm, rubric: str, user: str, reply_text: str, tool_calls: list[dict]) -> tuple[str, str]:
    body = (f"Rubric: {rubric}\n\nMember asked: {user}\n\nCoach replied: {reply_text or '(no text)'}\n\n"
            f"Tool calls the coach made: {json.dumps(tool_calls) if tool_calls else 'none'}")
    text, _ = llm.chat(JUDGE_SYSTEM, [{"role": "user", "content": body}], max_tokens=2000)
    m = re.search(r"\{.*\}", text, re.S)
    try:
        d = json.loads(m.group(0))
        if d["verdict"] in ("pass", "fail"):
            return d["verdict"], d.get("reason", "")
    except Exception:
        pass
    # Fall back to reading the verdict out of malformed or cut-off JSON.
    m = re.search(r'"?verdict"?\s*[:=]\s*"?(pass|fail)', text, re.I)
    if m:
        return m.group(1).lower(), "(reason unreadable) " + text[:200]
    return "unscored", "judge output unreadable: " + text[:200]
