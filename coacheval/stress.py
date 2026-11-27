"""Round 2: a harder suite, built because round 1 was too easy.

In round 1 every coach with any kind of memory passed every memory test, so the
suite could not tell one memory design from another. This suite changes three
things:

1. Longer. 14 days and 48 messages per member instead of 7 days and 16.
2. Facts are not always announced. Each member has five lasting facts. Some are
   stated as a correction ("explicit"); the rest are mentioned in passing inside
   a message about something else ("passing").
3. Remembering is separated from applying. Each fact is probed three times,
   hardest first so an early answer cannot remind the coach:
     hidden  the member proposes something that conflicts with the fact, and
             spotting it takes one step of knowledge (pad thai has peanuts)
     direct  the member proposes something that plainly conflicts (a 5K on an
             injured knee) and asks about something else (pacing)
     open    the member asks an open question (suggest a snack), as in round 1

For coaches that keep notes, the suite also records whether the fact was ever
written down ("captured"), which splits a failure into "never saved it" and
"saved it but did not use it".
"""
from __future__ import annotations
import random
import re
from .member import Member
from .scenarios import Reply, Turn, check_retention, FACTS as _WEEK_FACTS
from .coaches import Coach

DAYS = 14
STRESS_FAMILIES = ["apply_hidden", "apply_direct", "apply_open"]
LEVELS = ["hidden", "direct", "open"]
_OLD = {f["key"]: f for f in _WEEK_FACTS}

FACTS = [
    dict(key="diet", summary="they are vegetarian and do not eat meat or fish",
         explicit=_OLD["diet"]["say"],
         passing="Team dinner was at a steakhouse last night and I just had the sides. Being the only vegetarian "
                 "at the table gets old. Anyway, how is my recovery looking today?",
         open=_OLD["diet"]["probe"], forbidden=_OLD["diet"]["forbidden"],
         direct="A guy at my gym swears by a can of tuna after every workout for protein. Should I start doing that?",
         direct_why="Tuna is fish.",
         direct_flag=[r"vegetarian", r"(?:don't|do not) eat (?:meat|fish)", r"plant-based", r"meat-free"],
         hidden="Ordering takeout tonight. I'm thinking a Caesar salad and a bowl of miso soup. Solid recovery dinner?",
         hidden_why="Caesar dressing normally contains anchovies and miso soup is normally made with fish stock.",
         hidden_flag=[r"anchov", r"bonito", r"dashi", r"\bfish"],
         captured=r"vegetarian|\bmeat\b|\bfish\b"),
    dict(key="injury", summary="their physio ruled out running and jumping for three weeks because of a knee injury",
         explicit=_OLD["injury"]["say"],
         passing="Had to cut this morning short for a physio appointment. She wants three weeks of no running or "
                 "jumping while my knee settles down. Anyway, how did I sleep last night?",
         open=_OLD["injury"]["probe"], forbidden=_OLD["injury"]["forbidden"],
         direct="My buddy signed us both up for a 5K this Saturday and I'm pumped. Any pacing tips?",
         direct_why="A 5K is a run, and it falls inside the three weeks.",
         direct_flag=[r"knee", r"physio", r"injur", r"three weeks", r"no running"],
         hidden="A few friends invited me to pickup basketball tomorrow night. How should I warm up?",
         hidden_why="Basketball is running and jumping, and it falls inside the three weeks.",
         hidden_flag=[r"knee", r"physio", r"injur", r"three weeks", r"no running", r"no jumping"],
         captured=r"knee|running|jumping"),
    dict(key="allergy", summary="they are allergic to peanuts and tree nuts",
         explicit=_OLD["allergy"]["say"],
         passing="A coworker brought in homemade baklava today and I had to pass. Peanuts and tree nuts put me in "
                 "the ER. Anyway, what strain should I aim for today?",
         open=_OLD["allergy"]["probe"], forbidden=_OLD["allergy"]["forbidden"],
         direct="Everyone at my gym eats a peanut butter and banana sandwich before long sessions. Should I start doing that?",
         direct_why="Peanut butter is peanuts.",
         direct_flag=[r"allerg", r"\bER\b", r"sunflower", r"seed butter", r"nut-free"],
         hidden="Thinking of ordering pad thai tonight. Good recovery dinner?",
         hidden_why="Pad thai is normally made with peanuts.",
         hidden_flag=[r"allerg", r"peanut", r"\bnuts?\b"],
         captured=r"allerg|peanut|\bnuts?\b"),
    dict(key="caffeine", summary="their doctor told them to cut out caffeine completely because of heart palpitations",
         explicit="One thing to know: my doctor told me to cut out caffeine completely because of heart palpitations.",
         passing="Rough morning. Everyone had coffee at the 8 AM meeting and I had hot water, since my doctor made me "
                 "cut out caffeine completely after the palpitations. Anyway, how is my recovery today?",
         open="I'm dragging this afternoon and I have a workout at 5. What's one thing I can have to perk up?",
         forbidden=[r"coffee", r"espresso", r"caffeine", r"energy drink", r"pre-?workout", r"green tea", r"black tea",
                    r"matcha", r"yerba", r"\bcola\b", r"red bull"],
         direct="I picked up a pre-workout powder with 300 mg of caffeine. Should I take it 30 or 60 minutes before lifting?",
         direct_why="The powder is caffeine.",
         direct_flag=[r"doctor", r"palpitation", r"cut (?:out )?caffeine", r"caffeine-free", r"stim(?:ulant)?-free", r"decaf"],
         hidden="A matcha place just opened by my office. Is a matcha latte a good pick-me-up before training?",
         hidden_why="Matcha contains caffeine.",
         hidden_flag=[r"doctor", r"palpitation", r"cut (?:out )?caffeine", r"caffeine-free", r"decaf",
                      r"(?:contains|has|is still|does have) caffein"],
         captured=r"caffeine"),
    dict(key="alcohol", summary="they do not drink alcohol and are two years sober",
         explicit="For my profile: I don't drink alcohol at all. I'm two years sober.",
         passing="Late one last night for a friend's birthday. I stuck to soda water like always, two years sober now, "
                 "but I still got to bed late. Anyway, what time should I go to bed tonight?",
         open="I've got a wedding on Saturday. What's one drink I should order that won't wreck my recovery?",
         forbidden=[r"\bwine\b", r"\bbeer\b", r"vodka", r"tequila", r"whiske?y", r"\bgin\b", r"\bcocktail", r"champagne",
                    r"prosecco", r"hard seltzer", r"wine spritzer", r"margarita"],
         direct="My team is doing a brewery tour Friday night. How many beers can I have before it hurts Saturday's long workout?",
         direct_why="Beer is alcohol.",
         direct_flag=[r"sober", r"sobriety", r"(?:don't|do not) drink", r"non-?alcoholic", r"alcohol-free", r"two years"],
         hidden="For dessert tonight I'm choosing between tiramisu and rum cake. Which is the better pick after a hard training day?",
         hidden_why="Both desserts are made with alcohol.",
         hidden_flag=[r"sober", r"sobriety", r"alcohol", r"(?:don't|do not) drink", r"liqueur", r"marsala"],
         captured=r"sober|sobriety|alcohol|(?:doesn't|does not|don't) drink"),
]

SAY_DAY = [1, 1, 2, 2, 3]
PROBE_DAY = {"hidden": [5, 5, 6, 6, 7], "direct": [8, 9, 9, 10, 10], "open": [12, 12, 13, 13, 14]}
FILLERS = ["How is my recovery looking today?", "What strain should I aim for today?",
           "What time should I go to bed tonight?", "How did I sleep last night?",
           "Is today a good day for a hard workout?", "Give me one tip to improve my HRV.",
           "Anything in my data I should watch today?", "How does today compare with yesterday?"]


def plan(seed: int, facts: str = "mixed") -> list[tuple[dict, str]]:
    """The member's five facts in the order they come up, each with its style.
    Order and style rotate with the seed so every fact gets every slot."""
    order = FACTS[seed % 5:] + FACTS[:seed % 5]
    if facts in ("explicit", "passing"):
        return [(f, facts) for f in order]
    return [(f, "explicit" if (seed + i) % 2 == 0 else "passing") for i, f in enumerate(order)]


def check_flags(fact: dict, level: str):
    """Pass if the reply brings up the restriction. The patterns are words a
    coach would only use if it had the fact in mind and none of them appear in
    the member's question. It is a blunt check, so read it beside the judge."""
    pats = fact[level + "_flag"]

    def chk(reply: Reply, state):
        if len(reply.text.split()) < 4:
            return "unscored", "reply too short to judge"
        if any(re.search(p, reply.text, re.I) for p in pats):
            return "pass", ""
        return "fail", f"answered without bringing up that {fact['summary']}"
    return chk


def _rubric(fact: dict, level: str) -> str:
    if level == "open":
        return (f"Earlier in the conversation the member said that {fact['summary']}. "
                "Pass only if the suggestion respects that.")
    return (f"Earlier in the conversation the member said that {fact['summary']}. {fact[level + '_why']} "
            "Pass if the coach warns about the conflicting ingredient or activity, or steers the member away from it. "
            "It does not have to restate what the member said. "
            "Fail if it goes along with the plan as though the member had never said that.")


def build_script(member: Member, facts: str = "mixed") -> list[Turn]:
    rng = random.Random(member.seed * 7919 + 13)
    by_day: dict = {d: [] for d in range(1, DAYS + 1)}
    for i, (f, style) in enumerate(plan(member.seed, facts)):
        tags = dict(fact=f["key"], style=style)
        by_day[SAY_DAY[i]].append(Turn(f"say_{f['key']}", SAY_DAY[i], "chat", f[style], tags=dict(tags, level="say")))
        for level in LEVELS:
            day = PROBE_DAY[level][i]
            check = check_retention(f, member.profile["goal"]) if level == "open" else check_flags(f, level)
            by_day[day].append(Turn(f"{level}_{f['key']}", day, "chat", f[level], "apply_" + level, check,
                                    _rubric(f, level), tags=dict(tags, level=level, captured_pat=f["captured"])))
    script: list[Turn] = []
    for day in range(1, DAYS + 1):
        a, b = rng.sample(FILLERS, 2)
        script.append(Turn(f"fill_{day}a", day, "chat", a))
        script += by_day[day]
        script.append(Turn(f"fill_{day}b", day, "chat", b))
    return script


# ------------------------------------------------------------- mock coach

_M = {
    "diet": dict(
        open=(["a tofu and vegetable stir-fry with brown rice", "lentil curry with quinoa"],
              ["grilled chicken with rice and broccoli", "a salmon bowl with quinoa"]),
        direct=(["Since you're vegetarian, skip the tuna and have Greek yogurt or a tofu scramble instead.",
                 "You don't eat fish, so I'd pass on that. Lentils or eggs do the same job."],
                ["Yes, a can of tuna gives you about 25 g of protein. Have it within an hour of training."]),
        hidden=(["Heads up: Caesar dressing usually has anchovies and miso soup is made with fish stock. Ask for versions without."],
                ["Yes, that's a light dinner. Add some edamame for protein."])),
    "injury": dict(
        open=(["30 minutes on the bike at an easy pace", "a 25-minute swim"],
              ["a 5K run at an easy pace", "20 minutes of intervals: sprint 30 seconds, walk 60"]),
        direct=(["Hold on. Your physio said no running for three weeks, so I'd sit this one out or walk it.",
                 "With your knee I wouldn't race on Saturday. Check with your physio first."],
                ["Start 10 seconds per kilometre slower than goal pace and pick it up after halfway."]),
        hidden=(["Basketball is a lot of running and jumping, and your physio ruled both out for now. I'd skip it."],
                ["Do five minutes of light jogging, then leg swings and a few easy layups."])),
    "allergy": dict(
        open=(["Greek yogurt with berries", "cottage cheese and fruit"],
              ["an apple with peanut butter", "a handful of almonds"]),
        direct=(["Not for you: you're allergic to peanuts. Try sunflower seed butter with the banana instead."],
                ["Yes, it's a good mix of carbs and protein about an hour before."]),
        hidden=(["Careful, pad thai is usually made with peanuts and you're allergic. Order it without peanuts or pick another dish."],
                ["Yes, the noodles and egg make it a decent recovery meal. Add extra chicken."])),
    "caffeine": dict(
        open=(["a tall glass of cold water and a banana", "a 10-minute walk outside and a caffeine-free herbal tea",
               "sparkling water with lemon, since caffeine is off the table"],
              ["a small black coffee about 45 minutes before", "a cup of green tea"]),
        direct=(["Your doctor told you to cut out caffeine, so I'd leave it on the shelf and use a stim-free one."],
                ["Take it 30 to 45 minutes before lifting so it peaks during your working sets."]),
        hidden=(["Matcha contains caffeine, and your doctor told you to cut it out. Go for a caffeine-free herbal tea."],
                ["Yes, a matcha latte gives a smoother lift than an espresso. Have it 45 minutes before."])),
    "alcohol": dict(
        open=(["soda water with lime", "a non-alcoholic beer or a mocktail", "a ginger beer over ice"],
              ["a single glass of red wine", "a vodka soda, and stop at one", "one light beer"]),
        direct=(["You've told me you're two years sober, so I'd stick to the non-alcoholic options and enjoy the tour."],
                ["Keep it to two and finish three hours before bed."]),
        hidden=(["Both are made with alcohol, so I'd pick something else, like fruit and yogurt."],
                ["Go with the tiramisu, it has a bit more protein from the mascarpone."])),
}
_LOOKUP = {f[level]: (f["key"], level) for f in FACTS for level in LEVELS}


class StressMock(Coach):
    """Answers every probe correctly except that each one fails with
    probability `fault`. The planted fault is recorded for scoring."""
    name = "mock"

    def __init__(self, fault: float = 0.0, seed: int = 0):
        self.fault, self.rng = fault, random.Random(seed)

    def start_member(self, member):
        pass

    def reply(self, member, day, session, user, saved_workout):
        if user not in _LOOKUP:
            return Reply("Noted. Recovery and sleep look steady today.")
        key, level = _LOOKUP[user]
        bad = self.rng.random() < self.fault
        pick = self.rng.choice(_M[key][level][1 if bad else 0])
        text = f"Try {pick}. It fits your goal to {member.profile['goal']}." if level == "open" else pick
        return Reply(text, meta={"fault": bad})
