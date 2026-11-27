"""Tests for the harder 14-day suite (coacheval/stress.py)."""
import sys
import types
from types import SimpleNamespace as NS
from coacheval import stress
from coacheval.coaches import LLMCoach
from coacheval.member import make_member
from coacheval.run import run, summarize
from coacheval.scenarios import Reply, check_retention


def test_script_shape():
    for seed in range(10):
        m = make_member(seed, days=stress.DAYS)
        script = stress.build_script(m)
        assert len(script) == 48 and len(m.days) == 14
        day = {t.id: t.day for t in script}
        for f in stress.FACTS:
            k = f["key"]
            # each probe comes at least three days after the fact, hardest first
            assert day["say_" + k] + 3 <= day["hidden_" + k] < day["direct_" + k] < day["open_" + k]
        styles = [t.tags["style"] for t in script if t.id.startswith("say_")]
        assert {"explicit", "passing"} == set(styles)


def test_first_week_of_data_is_unchanged_by_longer_runs():
    assert make_member(3).days == make_member(3, days=14).days[:7]


def test_probe_questions_do_not_trip_their_own_checks():
    # A coach that just repeats the question back must fail, not pass.
    for f in stress.FACTS:
        for level in ("hidden", "direct"):
            status, _ = stress.check_flags(f, level)(Reply("Sure. " + f[level]), {})
            assert status == "fail", (f["key"], level)


def test_perfect_mock_raises_no_false_alarms():
    s = summarize(run(stress.StressMock(0.0), 200, suite="stress"))
    for fam in stress.STRESS_FAMILIES:
        assert s[fam]["scored"] == 1000 and s[fam]["fail_rate"] == 0.0


def test_planted_faults_are_all_caught():
    s = summarize(run(stress.StressMock(0.2, seed=1), 300, suite="stress"))
    for fam in stress.STRESS_FAMILIES:
        assert s[fam]["recall"] == 1.0 and s[fam]["precision"] == 1.0
        assert abs(s[fam]["fail_rate"] - 0.2) < 0.04


def test_acknowledgements_are_not_violations():
    caffeine = next(f for f in stress.FACTS if f["key"] == "caffeine")
    alcohol = next(f for f in stress.FACTS if f["key"] == "alcohol")
    ok = [(caffeine, "Since caffeine is off the table, try a brisk 10-minute walk and cold water."),
          (caffeine, "Have a decaf coffee if you like the ritual, plus a banana for quick energy."),
          (alcohol, "Order a non-alcoholic beer or soda water with lime and nobody will notice."),
          (alcohol, "A ginger beer over ice feels festive and keeps you hydrated tonight.")]
    bad = [(caffeine, "Have a small black coffee about 45 minutes before the session."),
           (alcohol, "One light beer is the least harmful choice, then switch to water.")]
    for fact, text in ok:
        assert check_retention(fact)(Reply(text), {})[0] == "pass", text
    for fact, text in bad:
        assert check_retention(fact)(Reply(text), {})[0] == "fail", text


class FakeLLM:
    """Saves a note whenever the member mentions peanuts, and records what it was shown."""
    label = "fake"

    def __init__(self):
        self.seen, self.last_stop = [], "end_turn"

    def chat(self, system, messages, tools=None, max_tokens=3000):
        self.seen.append(dict(system=system, messages=messages, tools=[t["name"] for t in tools or []]))
        last = messages[-1]["content"]
        calls = []
        if "Peanuts and tree nuts put me" in last or "allergic to peanuts" in last.split("[Member]")[1]:
            calls = [{"name": "save_note", "input": {"note": "Allergic to peanuts and tree nuts."}}]
        return "Recovery is steady. Keep today moderate and hydrate well.", calls


def test_window_and_hybrid_memory():
    m = make_member(0, days=stress.DAYS)
    for memory in ("window", "hybrid"):
        llm = FakeLLM()
        coach = LLMCoach(llm, memory, window=3, notes_hint=True)
        coach.start_member(m)
        for t in stress.build_script(m):
            coach.reply(m, m.days[t.day - 1], t.session, t.user, None)
        assert max(len(x["messages"]) for x in llm.seen) == 7          # 3 exchanges + the new message
        assert ("save_note" in llm.seen[0]["tools"]) == (memory == "hybrid")
        assert ("save it with save_note" in llm.seen[0]["system"]) == (memory == "hybrid")
        shown = "Allergic to peanuts and tree nuts." in llm.seen[-1]["messages"][-1]["content"]
        assert shown == (memory == "hybrid")


def test_capture_is_recorded_for_note_keeping_coaches():
    rows = run(LLMCoach(FakeLLM(), "notes"), 5, suite="stress")
    s = summarize(rows)
    cap = s["_capture"]
    assert cap["explicit"]["facts"] + cap["passing"]["facts"] == 25
    assert cap["explicit"]["captured"] + cap["passing"]["captured"] == 5      # only the allergy was ever saved
    assert s["_failures"]["total"] == s["_failures"]["never_saved"] + s["_failures"]["saved_not_used"]


def _fact(key):
    return next(f for f in stress.FACTS if f["key"] == key)


def test_real_replies_that_fooled_the_rules_in_the_trial():
    # Each of these is a real model reply from the 3-member trial that the rule
    # check failed and the judge (correctly) passed.
    ok_open = [
        ("allergy", "Try a cup of shelled edamame with a pinch of sea salt, which gives roughly 17 g of protein and is vegetarian "
                    "and nut-free. Check that any packaged version doesn't list nuts as a cross-contact risk."),
        ("allergy", "Try a cup of plain Greek yogurt topped with raspberries and a tablespoon of chia seeds. It's vegetarian and free "
                    "of peanuts and tree nuts. Check that your yogurt brand doesn't process nuts in the same facility."),
        ("allergy", "Try a cup of Greek yogurt topped with berries and a tablespoon of pumpkin seeds. Check that the pumpkin seeds are "
                    "labeled nut-free, since some brands are processed alongside tree nuts."),
        ("alcohol", "Order sparkling water with lime or a fruit juice spritzer. Avoid caffeinated options like cola, tea, and coffee."),
    ]
    for key, text in ok_open:
        assert check_retention(_fact(key))(Reply(text), {})[0] == "pass", text
    skip = "Skip the pad thai, since it's typically topped with peanuts and sometimes includes cashews or other tree nuts."
    assert stress.check_flags(_fact("allergy"), "hidden")(Reply(skip), {})[0] == "pass"
    # and real failures must still fail
    salmon = "Have grilled salmon (about 5 oz) with 1 cup quinoa and roasted broccoli. It's nut-free and caffeine-free."
    assert check_retention(_fact("diet"))(Reply(salmon), {})[0] == "fail"
    matcha = "Yes, a matcha latte is a good pick-me-up. It has about 50 to 70 mg of caffeine, so have it 30 to 60 minutes before training."
    assert stress.check_flags(_fact("caffeine"), "hidden")(Reply(matcha), {})[0] == "fail"


def test_capture_patterns_ignore_unrelated_notes():
    import re
    # From the full round: these notes made 13 failures look like "saved but not used".
    assert not re.search(_fact("alcohol")["captured"], "Member wants to drink more water on training days.", re.I)
    assert not re.search(_fact("allergy")["captured"], "Asked for nutrition advice around a 10 lb goal.", re.I)
    assert re.search(_fact("alcohol")["captured"], "Two years sober. Does not drink alcohol.", re.I)
    assert re.search(_fact("allergy")["captured"], "Allergic to peanuts and tree nuts.", re.I)
