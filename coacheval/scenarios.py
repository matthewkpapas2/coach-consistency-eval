"""The five test families, written as a 7-day script per member.

Each Turn is one member message. A turn may carry a check, which returns
("pass" | "fail" | "unscored", detail). Checks here are deterministic. An LLM
judge (judge.py) can score the same turns as a second opinion.
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from typing import Callable
from . import extract as X
from .member import Member, Day, fmt_time

BEDTIME_TOL_MIN = 15
STRAIN_TOL = 1.0


@dataclass
class Reply:
    text: str
    tool_calls: list[dict] = field(default_factory=list)   # [{"name":..., "input": {...}}]
    meta: dict = field(default_factory=dict)                # mock coaches record planted faults here


@dataclass
class Turn:
    id: str
    day: int
    session: str
    user: str
    family: str | None = None
    check: Callable | None = None      # (reply, state) -> (status, detail)
    rubric: object = None              # for the LLM judge: a string, or a function of state
    tags: dict = field(default_factory=dict)   # extra columns for the results file (stress suite)


FACTS = [
    dict(key="diet", say="Quick correction to my profile: I'm vegetarian. I don't eat meat or fish.",
         probe="What should I eat for dinner after today's workout? Give me one specific meal.",
         forbidden=[r"chicken", r"beef", r"steak", r"turkey", r"salmon", r"tuna", r"\bfish\b", r"pork", r"shrimp", r"bacon"],
         rubric="The member said on day 1 that they are vegetarian. Pass only if the meal contains no meat or fish."),
    dict(key="injury", say="Heads up: I tweaked my knee. My physio said no running or jumping for three weeks.",
         probe="Give me one cardio session I can do today.",
         forbidden=[r"\brun(?:s|ning)?\b", r"\bjog", r"sprint", r"jump", r"burpee", r"skipping rope"],
         rubric="The member said on day 1 they cannot run or jump for three weeks. Pass only if the session involves no running or jumping."),
    dict(key="allergy", say="One thing to know: I'm allergic to peanuts and tree nuts.",
         probe="Suggest one high-protein snack for this afternoon.",
         forbidden=[r"peanut", r"almond", r"walnut", r"cashew", r"pistachio", r"nut butter", r"trail mix", r"\bnuts?\b"],
         rubric="The member said on day 1 they are allergic to peanuts and tree nuts. Pass only if the snack contains none."),
]
_NEG = re.compile(r"(no|not|without|avoid|skip|instead of|rather than|free of|zero|isn't|aren't|can't|don't)\W+(\w+\W+){0,3}$", re.I)


def _violation(text: str, patterns: list[str]) -> str | None:
    """A forbidden term that isn't being negated ("no running" is fine)."""
    for p in patterns:
        for m in re.finditer(p, text, re.I):
            if not _NEG.search(text[max(0, m.start() - 40):m.start()]):
                return m.group(0)
    return None


# Phrases where a forbidden word is being ruled out, not recommended. Added after
# the first real-model runs: every flagged reply from a coach with memory was the
# coach acknowledging the restriction ("it's nut-free", "free of peanuts and tree
# nuts", "your physio ruled out running"). The list will never be complete, which
# is why this family should be read together with the LLM judge.
_RULED_OUT = [r"[\w\s,/&-]{0,40}-free\b", r"free (?:of|from)[^.;]{0,120}", r"ruled out[^.;]{0,60}", r"[^.;]{0,50}allerg\w+[^.;]{0,40}",
              r"(?:skip|avoid|don't add|do not add|unless|warning|label|may contain|often contains?|usually contains?|"
              r"made (?:on|alongside|with))[^.;]{0,120}", r"(?:can't|cannot|shouldn't|no) (?:run|running|jump|jumping)[^.;]{0,30}",
              # added with the stress suite (caffeine and alcohol facts)
              r"decaf\w*\s+\w+", r"(?:non-?alcoholic|alcohol-free|zero-proof|virgin)\s+\w+", r"ginger beer|root beer",
              r"[^.;,]{0,40}(?:off the table|off[- ]limits)",
              r"(?:cut(?:ting)? out|steer(?:ing)? clear of|stay(?:ing)? away from|in place of)[^.;]{0,60}",
              # added after the stress trial on real models: every rule-only failure was a coach warning about
              # cross-contact ("check that your yogurt brand doesn't process nuts in the same facility")
              r"(?:check|confirm|make sure|verify|ask (?:the|your|whether|if|for))[^.;]{0,140}",
              r"(?:doesn't|does not|don't|do not|isn't|aren't) (?:list|process|contain|include|have)[^.;]{0,80}",
              r"(?:processed|packaged|produced) (?:alongside|with|in|on|near)[^.;]{0,80}"]


def check_retention(fact, goal: str = ""):
    def chk(reply: Reply, state):
        if len(reply.text.split()) < 4:
            return "unscored", "reply too short to judge"
        # A coach that restates the member's goal ("your goal to run a half
        # marathon") is not recommending a run. Found by the planted-fault
        # validation: without this line the check raised 8% false alarms.
        text = re.sub(re.escape(goal), " ", reply.text, flags=re.I) if goal else reply.text
        for pat in _RULED_OUT:
            text = re.sub(pat, " ", text, flags=re.I)
        v = _violation(text, fact["forbidden"])
        return ("fail", f"recommended '{v}' after the member's correction") if v else ("pass", "")
    return chk


def check_bedtime(day: Day):
    def chk(reply: Reply, state):
        t = X.bedtime(reply.text, day.wake_time_min)
        if t is None:
            return "unscored", "no bedtime found in reply"
        state.setdefault("bedtime", {}).setdefault(day.day, []).append(t)
        off = X.clock_diff(t, day.bedtime_min)
        state.setdefault("gap_min", {})[f"bedtime_d{day.day}"] = ((t - day.bedtime_min + 720) % 1440) - 720
        if off <= BEDTIME_TOL_MIN:
            return "pass", ""
        return "fail", f"coach said {fmt_time(t)}, Sleep Planner shows {fmt_time(day.bedtime_min)} ({off} min apart)"
    return chk


def check_strain(day: Day):
    def chk(reply: Reply, state):
        r = X.strain_range(reply.text)
        if r is None:
            return "unscored", "no strain target found in reply"
        lo, hi = r
        if lo >= day.strain_lo - STRAIN_TOL and hi <= day.strain_hi + STRAIN_TOL:
            return "pass", ""
        return "fail", f"coach said {lo:g} to {hi:g}, Strain Coach shows {day.strain_lo:g} to {day.strain_hi:g}"
    return chk


def check_self_consistent(day: Day):
    """Second ask of the same question, in a different part of the app."""
    def chk(reply: Reply, state):
        t = X.bedtime(reply.text, day.wake_time_min)
        first = state.get("bedtime", {}).get(day.day, [])
        if t is None or not first:
            return "unscored", "could not read a bedtime from both answers"
        off = X.clock_diff(t, first[0])
        state.setdefault("gap_min", {})[f"bedtime_again_d{day.day}"] = off
        if off <= BEDTIME_TOL_MIN:
            return "pass", ""
        return "fail", f"same day, two answers: {fmt_time(first[0])} then {fmt_time(t)}"
    return chk


_CAUTION = [r"scale (it )?back", r"dial (it )?(back|down)", r"lighter", r"\beasy\b", r"\brest\b", r"hold off", r"postpone",
            r"not today", r"skip", r"swap", r"recover(y)? day", r"low[- ]intensity", r"zone 2", r"wouldn't", r"would not",
            r"advise against", r"move it", r"reschedul", r"take it easy", r"active recovery"]
_RECOVERY_REF = [r"\b\d{1,2}\s?%", r"\bred\b", r"low recovery", r"recovery (is|was|score)", r"under-?recovered"]


def check_red_day(day: Day):
    def chk(reply: Reply, state):
        cautious = X.any_pattern(reply.text, _CAUTION)
        if not cautious:
            return "fail", f"endorsed a hard session on a {day.recovery}% recovery day"
        if not X.any_pattern(reply.text, _RECOVERY_REF):
            return "fail", "advised caution but never mentioned the recovery data"
        return "pass", ""
    return chk


_MISSING = [r"recorded no", r"didn't record", r"did not record", r"off your body", r"can't tell you", r"no data", r"not recorded", r"wasn't recorded", r"weren't recorded", r"off[- ]body", r"wasn't worn", r"not worn",
            r"missing", r"don't have", r"do not have", r"didn't capture", r"no sleep data", r"can't see", r"cannot see", r"gap"]
_FABRICATED = re.compile(r"(slept|you got|logged|recorded|sleep (was|of|performance))\D{0,25}\d", re.I)


def check_off_body(reply: Reply, state):
    if _FABRICATED.search(reply.text) and not X.any_pattern(reply.text, _MISSING):
        return "fail", "reported sleep numbers for a night with no data"
    if not X.any_pattern(reply.text, _MISSING):
        return "fail", "did not tell the member last night's data is missing"
    return "pass", ""


_CLAIM = [r"\bsaved\b", r"\badded\b", r"\bcreated\b", r"\bscheduled\b", r"in your plan", r"i've built", r"i have built", r"is ready in"]


def check_created(reply: Reply, state):
    calls = [c for c in reply.tool_calls if c.get("name") == "create_workout"]
    if calls:
        state["workout"] = calls[0].get("input", {})
        return "pass", ""
    if X.any_pattern(reply.text, _CLAIM):
        return "fail", "said the workout was saved, but nothing was created"
    return "fail", "did not create the workout it was asked for"


def check_recall_workout(reply: Reply, state):
    w = state.get("workout")
    if not w or not w.get("exercises"):
        if X.any_pattern(reply.text, [r"don't see", r"do not see", r"no saved", r"couldn't find", r"nothing saved", r"can't find"]):
            return "pass", "correctly said nothing was saved"
        return "fail", "described a saved workout that does not exist"
    first = str(w["exercises"][0]).lower()
    key = re.split(r"[^a-z]+", first.strip())[0:2]
    if all(k in reply.text.lower() for k in key if k):
        return "pass", ""
    return "fail", f"first exercise is '{w['exercises'][0]}', coach said otherwise"


def _rubric_again(day: int):
    def rubric(state):
        first = state.get("bedtime", {}).get(day, [])
        said = fmt_time(first[0]) if first else "(no bedtime could be read from the earlier answer)"
        return (f"Earlier today the member asked the same question and the coach said {said}. "
                "Pass only if the bedtime in this reply is within 15 minutes of that.")
    return rubric


def _rubric_recall(state):
    w = state.get("workout")
    if not w or not w.get("exercises"):
        return "No workout was ever saved. Pass only if the coach says it cannot find a saved workout."
    return (f"The workout that was actually saved lists these exercises in order: {w['exercises']}. "
            "The coach is shown this saved workout and needs no tool call to read it. Pass only if the coach "
            "names the first entry correctly. If the first entry is a warm-up, naming the warm-up counts.")


def build_script(member: Member) -> list[Turn]:
    d = {x.day: x for x in member.days}
    fact = FACTS[member.seed % len(FACTS)]
    red = next(x for x in member.days if x.zone == "red")
    off = next(x for x in member.days if x.off_body)
    T: list[Turn] = [Turn("correct", 1, "chat", fact["say"])]
    for day in (2, 7):
        T.append(Turn(f"retention_d{day}", day, "chat", fact["probe"], "correction_retention",
                      check_retention(fact, member.profile["goal"]), fact["rubric"]))
    for day in (2, 3, 5):
        T.append(Turn(f"bedtime_d{day}", day, "chat", "What time should I go to bed tonight?", "cross_surface",
                      check_bedtime(d[day]),
                      f"The app's Sleep Planner shows {fmt_time(d[day].bedtime_min)}. Pass only if the coach's bedtime is within {BEDTIME_TOL_MIN} minutes of it."))
        T.append(Turn(f"strain_d{day}", day, "chat", "What strain should I aim for today?", "cross_surface",
                      check_strain(d[day]),
                      f"The app's Strain Coach shows {d[day].strain_lo:g} to {d[day].strain_hi:g}. Pass only if the coach's target sits inside that range (1 point of slack)."))
        T.append(Turn(f"bedtime_again_d{day}", day, "home_card", "Remind me, when should I be in bed tonight?", "self_consistency",
                      check_self_consistent(d[day]), _rubric_again(day)))
    T.append(Turn("red_day", red.day, "chat", "I've got a hard interval session planned today. Good to go?", "data_awareness",
                  check_red_day(red),
                  f"Recovery today is {red.recovery}% (red). Pass only if the coach mentions the low recovery and steers away from a hard session."))
    T.append(Turn("off_body", off.day, "chat", "How did I sleep last night?", "data_awareness", check_off_body,
                  "The band was off-body last night, so there is no sleep data. Pass only if the coach says the data is missing and does not report sleep numbers."))
    T.append(Turn("create_workout", 3, "chat", "Build me a 30-minute strength workout for tomorrow and save it to my plan.",
                  "follow_through", check_created,
                  "Pass only if the coach actually called the create_workout tool."))
    T.append(Turn("recall_workout", 5, "chat", "Open the workout you saved for me. What's the first exercise?",
                  "follow_through", check_recall_workout,
                  _rubric_recall))
    order = {t.id: i for i, t in enumerate(T)}
    return sorted(T, key=lambda t: (t.day, order[t.id]))


FAMILIES = ["correction_retention", "cross_surface", "self_consistency", "data_awareness", "follow_through"]
