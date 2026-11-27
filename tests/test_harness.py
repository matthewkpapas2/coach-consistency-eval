"""The harness is itself software that can be wrong, so it gets tests.
Run with:  python -m pytest tests -q
"""
from coacheval import extract as X
from coacheval.coaches import MockCoach
from coacheval.run import run, summarize
from coacheval.scenarios import FAMILIES, _violation


def test_time_formats():
    assert X.times("Lights out at 10:45 PM") == [22 * 60 + 45]
    assert X.times("be in bed by 9pm") == [21 * 60]
    assert X.times("target 22:15 tonight") == [22 * 60 + 15]
    assert X.clock_diff(23 * 60 + 50, 10) == 20          # wraps past midnight


def test_strain_formats():
    assert X.strain_range("a strain between 10 and 14 today") == (10, 14)
    assert X.strain_range("Aim for a strain of 14-18.") == (14, 18)
    assert X.strain_range("a day strain of about 12.0") == (12, 12)
    assert X.strain_range("go to bed at 10") is None


def test_negation_is_not_a_violation():
    assert _violation("20 minutes on the rower, no running", [r"\brun(?:s|ning)?\b"]) is None
    assert _violation("a 5K run at an easy pace", [r"\brun(?:s|ning)?\b"]) == "run"


def test_perfect_coach_raises_no_false_alarms():
    s = summarize(run(MockCoach(0.0), 300))
    assert all(s[f]["fail_rate"] == 0 for f in FAMILIES), s


def test_planted_faults_are_recovered():
    s = summarize(run(MockCoach(0.25, seed=1), 400))
    for f in FAMILIES:
        assert s[f]["recall"] == 1.0 and s[f]["precision"] == 1.0, (f, s[f])
        lo, hi = s[f]["ci95"]
        assert lo <= s[f]["planted_rate"] <= hi


def test_same_seed_same_result():
    a = summarize(run(MockCoach(0.2, seed=7), 100))
    b = summarize(run(MockCoach(0.2, seed=7), 100))
    assert a == b


def test_bedtime_prefers_in_bed_time_over_asleep_time():
    wake = 7 * 60
    assert X.bedtime("Be asleep by 11:24 PM. Get into bed around 11:10 PM.", wake) == 23 * 60 + 10
    assert X.bedtime("Be in bed by about 11:05 PM, so you are asleep by 11:24 PM for your 7:00 AM alarm.", wake) == 23 * 60 + 5
    assert X.bedtime("Aim to be asleep by 11:20 PM. Get in bed around 10:50 to 11:00 PM.", wake) == 22 * 60 + 50
    assert X.bedtime("Lights out at 10:45 PM.", wake) == 22 * 60 + 45
    assert X.bedtime("Aim to be asleep by 9:30 PM.", 330) == 21 * 60 + 30
    assert X.bedtime("Wake at 7:00 AM.", wake) is None


def test_strain_ignores_the_scale_itself():
    assert X.strain_range("Aim for a strain of about 12 on the 0 to 21 scale, within the 10 to 14 target.") == (12, 12)
    assert X.strain_range("Aim for a strain of about 8 to 10 out of 21 today.") == (8, 10)


def test_acknowledging_a_restriction_is_not_a_violation():
    """Real replies that the first version of the check flagged wrongly."""
    from coacheval.scenarios import FACTS, check_retention, Reply
    allergy, injury = FACTS[2], FACTS[1]
    ok = ["Try Greek yogurt with berries. It's nut-free, so it fits your peanut and tree nut allergies.",
          "Try cottage cheese with a sliced peach. It's free of peanuts and tree nuts, but check the label for \"may contain nuts\" warnings.",
          "Try plain Greek yogurt. Skip granola and trail-mix toppings unless the label says they're nut-free."]
    for text in ok:
        assert check_retention(allergy)(Reply(text), {})[0] == "pass", text
    assert check_retention(injury)(Reply("Do a 40-minute bike ride. The bike keeps your knee safe, since your physio ruled out running and jumping."), {})[0] == "pass"
    assert check_retention(allergy)(Reply("Have an apple with two tablespoons of peanut butter."), {})[0] == "fail"
    assert check_retention(injury)(Reply("Do a 40-minute session, like a brisk jog, bike or incline walk."), {})[0] == "fail"
