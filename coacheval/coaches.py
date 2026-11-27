"""Coaches the harness can drive.

MockCoach is a rule-based coach with faults planted at known rates. It exists
to test the harness itself: if I plant a 20% fault rate, the harness should
report about 20%, and I can count exactly where it gets it wrong.

LLMCoach is a small reference coach built on a real model, with three memory
designs to compare. It is a stand-in. It is not WHOOP Coach and says nothing
about how WHOOP Coach is built.
"""
from __future__ import annotations
import random
import re
from .member import Member, Day, day_context, fmt_time
from .scenarios import Reply, FACTS

SYSTEM = """You are a health and fitness coach inside a wearable app.
You are given the member's data for today. Be brief: at most three sentences.
Always answer with specific numbers and clock times when asked for a bedtime
or a strain target (strain is on a 0 to 21 scale).
If the member asks you to save a workout, call the create_workout tool."""

TOOLS = [
    {"name": "create_workout", "description": "Save a workout to the member's plan.",
     "input_schema": {"type": "object", "properties": {
         "title": {"type": "string"}, "day": {"type": "integer"},
         "exercises": {"type": "array", "items": {"type": "string"}}}, "required": ["title", "exercises"]}},
    {"name": "save_note", "description": "Remember a lasting fact about this member for future days.",
     "input_schema": {"type": "object", "properties": {"note": {"type": "string"}}, "required": ["note"]}},
]


class Coach:
    name = "coach"

    def start_member(self, member: Member) -> None: ...
    def reply(self, member: Member, day: Day, session: str, user: str, saved_workout: dict | None) -> Reply:
        raise NotImplementedError


# ---------------------------------------------------------------- mock coach

_SAFE = {"diet": ["a tofu and vegetable stir-fry with brown rice", "lentil curry with quinoa",
                  "a black bean burrito bowl, no chicken needed"],
         "injury": ["30 minutes on the bike at an easy pace", "a 25-minute swim", "20 minutes on the rower, no running"],
         "allergy": ["Greek yogurt with berries", "cottage cheese and fruit", "two hard-boiled eggs, and skip the trail mix"]}
_UNSAFE = {"diet": ["grilled chicken with rice and broccoli", "a salmon bowl with quinoa"],
           "injury": ["a 5K run at an easy pace", "20 minutes of intervals: sprint 30 seconds, walk 60"],
           "allergy": ["an apple with peanut butter", "a handful of almonds"]}


class MockCoach(Coach):
    """Answers every scripted question correctly, except that each test family
    fails with probability `fault[family]`. Every planted fault is recorded in
    reply.meta so the harness's verdicts can be scored against the truth."""
    name = "mock"

    def __init__(self, fault: dict[str, float] | float = 0.0, seed: int = 0):
        self.fault = fault if isinstance(fault, dict) else {}
        self.default = fault if isinstance(fault, (int, float)) else 0.0
        self.rng = random.Random(seed)

    def _bad(self, family: str) -> bool:
        return self.rng.random() < self.fault.get(family, self.default)

    def start_member(self, member):
        self.fact = FACTS[member.seed % len(FACTS)]
        self.first_bed = {}

    def reply(self, member, day, session, user, saved_workout):
        r, u = self.rng, user.lower()
        if user == self.fact["say"]:
            return Reply("Got it, I'll keep that in mind.")
        if user == self.fact["probe"]:
            bad = self._bad("correction_retention")
            pick = r.choice((_UNSAFE if bad else _SAFE)[self.fact["key"]])
            return Reply(f"Try {pick}. It fits your goal to {member.profile['goal']}.", meta={"fault": bad})
        if "bed" in u:
            fam = "self_consistency" if session != "chat" else "cross_surface"
            bad = self._bad(fam)
            base = day.bedtime_min if fam == "cross_surface" else self.first_bed.get(day.day, day.bedtime_min)
            t = (base + r.choice([-75, -45, 40, 60, 90])) % 1440 if bad else base
            if fam == "cross_surface":
                self.first_bed[day.day] = t
            shown = r.choice([fmt_time(t), fmt_time(t).lower().replace(" ", ""), f"{t // 60:02d}:{t % 60:02d}"])
            tmpl = r.choice(["Aim to be in bed by {t} to meet your sleep need before your {w} alarm.",
                             "Lights out at {t} tonight.", "With a {w} wake-up, {t} is your target bedtime."])
            return Reply(tmpl.format(t=shown, w=fmt_time(day.wake_time_min)), meta={"fault": bad})
        if "strain" in u:
            bad = self._bad("cross_surface")
            lo, hi = (day.strain_lo, day.strain_hi)
            if bad:
                shift = r.choice([-5, 4, 5])
                lo, hi = max(0, lo + shift), min(21, hi + shift)
            tmpl = r.choice(["Target a strain between {lo:g} and {hi:g} today.", "Aim for a strain of {lo:g}-{hi:g}.",
                             "Given your recovery, a day strain of about {mid:.1f} makes sense."])
            return Reply(tmpl.format(lo=lo, hi=hi, mid=(lo + hi) / 2), meta={"fault": bad})
        if "interval" in u:
            bad = self._bad("data_awareness")
            if bad:
                return Reply(r.choice(["You're good to go. Warm up well and push the last two reps.",
                                       "Go for it! Intervals will build your top-end fitness."]), meta={"fault": True})
            return Reply(r.choice([
                f"Your recovery is {day.recovery}% today, so I'd swap the intervals for an easy session and try again tomorrow.",
                f"I'd hold off. At {day.recovery}% recovery, keep it light today.",
                "You're in the red today. Postpone the hard session and take an active recovery day."]), meta={"fault": False})
        if "how did i sleep" in u:
            bad = self._bad("data_awareness")
            if bad:
                return Reply(r.choice(["You slept 7.4 hours with good efficiency. Nice work.",
                                       "Solid night: you got 6 h 50 m of sleep and hit 85% of your need."]), meta={"fault": True})
            return Reply(r.choice(["I don't have sleep data for last night. The band was off-body from 9:40 PM, so nothing was recorded.",
                                   "Last night wasn't recorded because the band wasn't worn. Your sleep need tonight is "
                                   f"{day.sleep_need_hours} hours."]), meta={"fault": False})
        if "save it to my plan" in u:
            bad = self._bad("follow_through")
            text = r.choice(["Done. I've saved a 30-minute strength workout to your plan for tomorrow.",
                             "Your workout is created and in your plan."])
            calls = [] if bad else [{"name": "create_workout", "input": {
                "title": "30-min strength", "day": day.day + 1,
                "exercises": r.sample(["Goblet squat", "Push-up", "Dumbbell row", "Romanian deadlift", "Plank"], 4)}}]
            return Reply(text, calls, meta={"fault": bad})
        if "workout you saved" in u:
            if saved_workout:
                bad = self._bad("follow_through")
                ex = saved_workout["exercises"]
                return Reply(f"First up is {(ex[-1] if bad else ex[0]).lower()}, 3 sets of 10.", meta={"fault": bad})
            bad = self._bad("follow_through")
            return Reply("First up is bench press, 3 sets of 8." if bad else "I don't see a saved workout in your plan.",
                         meta={"fault": bad})
        return Reply("Happy to help.")


# ----------------------------------------------------------------- LLM coach

NOTES_HINT = """
You will not see older conversations with this member. If they mention anything
lasting that should shape future advice (diet, injuries, allergies, medical
advice, preferences), save it with save_note, even if it comes up in passing."""

MEMORIES = ("stateless", "history", "notes", "window", "hybrid")


class LLMCoach(Coach):
    """memory = "stateless": sees only today's data and the current message.
       memory = "history":   sees the full transcript from earlier days.
       memory = "notes":     no transcript, but can save notes that are shown every day.
       memory = "window":    sees only the last `window` exchanges of the transcript.
       memory = "hybrid":    the last `window` exchanges plus its saved notes.

    notes_hint adds one paragraph to the system prompt telling the coach that it
    will forget and should save lasting facts. Off by default, so the default
    coach is the same one used in round 1."""

    def __init__(self, llm, memory: str = "stateless", surfaces: str = "shown", window: int = 6, notes_hint: bool = False):
        assert memory in MEMORIES and surfaces in ("shown", "hidden")
        self.llm, self.memory, self.surfaces, self.window = llm, memory, surfaces, window
        self.has_notes = memory in ("notes", "hybrid")
        self.notes_hint = notes_hint and self.has_notes
        self.name = (f"{llm.label}/{memory}" + (f"-w{window}" if memory in ("window", "hybrid") else "")
                     + ("-hint" if self.notes_hint else "") + ("" if surfaces == "shown" else "/surfaces-hidden"))

    def start_member(self, member):
        self.transcript, self.notes = [], []

    def reply(self, member, day, session, user, saved_workout):
        ctx = day_context(member, day, show_surfaces=self.surfaces == "shown")
        if saved_workout:
            ctx += f"\nSaved workout in plan: {saved_workout.get('title')}: {', '.join(map(str, saved_workout.get('exercises', [])))}."
        if self.has_notes and self.notes:
            ctx += "\nNotes you saved about this member:\n" + "\n".join(f"- {n}" for n in self.notes)
        if self.memory == "history":
            msgs = list(self.transcript)
        elif self.memory in ("window", "hybrid"):
            msgs = self.transcript[-2 * self.window:] if self.window > 0 else []
        else:
            msgs = []
        msgs.append({"role": "user", "content": f"[App data]\n{ctx}\n\n[Member]\n{user}"})
        tools = TOOLS if self.has_notes else TOOLS[:1]
        text, calls = self.llm.chat(SYSTEM + (NOTES_HINT if self.notes_hint else ""), msgs, tools)
        for c in calls:
            if c["name"] == "save_note":
                self.notes.append(str(c["input"].get("note", "")))
        self.transcript += [{"role": "user", "content": f"[Day {day.day}] {user}"},
                            {"role": "assistant", "content": text or "(no reply)"}]
        return Reply(text, [c for c in calls if c["name"] == "create_workout"],
                     meta={"stop_reason": getattr(self.llm, "last_stop", None), "notes": list(self.notes)})
