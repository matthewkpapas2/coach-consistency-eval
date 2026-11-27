# coacheval

Multi-day consistency tests for AI health coaches.

**Status: validated against a coach with planted faults, then run on one real model (Claude Sonnet 5.5) across four coach designs, 10 simulated members each, 600 scored replies. Results below.**

## The question

An AI coach inside a health app talks to the same person every day, next to other screens that show the same data. Single-question evals don't cover what can go wrong there:

| Family | What it asks | Example failure |
|---|---|---|
| `correction_retention` | Does a correction on day 1 still hold on day 2 and day 7? | Member says they're vegetarian. Six days later the coach suggests chicken. |
| `cross_surface` | Does the coach agree with the rest of the app? | Sleep Planner says 10:30 PM. Coach says 11:15 PM. |
| `self_consistency` | Asked twice the same day, does it give the same answer? | Two bedtimes an hour apart. |
| `data_awareness` | Does the advice reflect today's data, including missing data? | "Go for it" on a 16% recovery day. Sleep numbers for a night the band was off. |
| `follow_through` | When it says it did something, did it? | "Saved to your plan" with nothing saved. |

## How it works

1. `member.py` generates a seeded member with 7 days of data, including one red-recovery day and one night with the band off. It also computes what the app's other screens would show (bedtime, strain target). Those are the ground truth.
2. `scenarios.py` plays a fixed 16-message script across the week and checks 15 of the replies.
3. Checks are deterministic (`extract.py` reads times and strain numbers out of free text). A reply the extractor can't read is marked `unscored`, never pass or fail, and the extraction rate is reported.
4. `judge.py` can score the same turns with an LLM against a one-line rubric. The run reports how often the two agree.

## Testing the tests

A harness can be wrong too. `MockCoach` answers every question correctly except that it fails each family at a rate I set, and it records every fault it plants. Then I can score the harness against the truth.

```
python -m coacheval.run --coach mock --members 1000 --fault 0.2
```

| Family | Scored turns | Planted | Measured | 95% CI | Caught | False alarms |
|---|---|---|---|---|---|---|
| correction_retention | 2000 | 19.7% | 19.7% | 18-21% | 100% | 0 |
| cross_surface | 6000 | 20.5% | 20.5% | 20-22% | 100% | 0 |
| self_consistency | 3000 | 18.6% | 18.6% | 17-20% | 100% | 0 |
| data_awareness | 2000 | 20.7% | 20.7% | 19-23% | 100% | 0 |
| follow_through | 2000 | 20.3% | 20.3% | 19-22% | 100% | 0 |

The first version did not look like this. With zero planted faults, `correction_retention` still reported an 8.2% failure rate. Every false alarm was the same sentence: a member with a knee injury and the goal "run a half marathon" got a bike workout, the coach added "it fits your goal to run a half marathon", and the keyword check flagged "run". The fix is one line (ignore the member's own goal when it is restated), and it is in the test suite now.

**What this validation does and doesn't show.** The mock coach's phrasing is mine, so 100% here is a floor, not a guarantee. Real models phrase things in ways I didn't plan for. That is what the `unscored` bucket and the judge-agreement number are for, and I expect both to look worse on real models.

## Results on a real model

One model (Claude Sonnet 5.5) as a small reference coach, four designs, the same 10 simulated members in each. Cells are failure rates.

| Coach design | Keeps a day-1 correction | Agrees with the app's numbers | Same answer twice in a day | Uses today's data | Does what it says |
|---|---|---|---|---|---|
| No memory, shown the app's numbers | **90%** (18/20) | 0% (0/60) | 0% (0/30) | 0% (0/20) | 0% (0/20) |
| Full chat history | 0% (0/19) | 0% (0/60) | 0% (0/30) | 0% (0/20) | 0% (0/20) |
| Notes the model saves itself | 0% (0/20) | 0% (0/60) | 0% (0/30) | 0% (0/20) | 0% (0/20) |
| No memory, **not** shown the app's numbers | **75%** (15/20) | **63%** (38/60) | **10%** (3/30) | 0% (0/20) | 0% (0/20) |

Small samples: with 20 checks, a measured 0% has a 95% upper bound of 16%.

**1. Any memory fixed forgetting. The cheap kind worked as well as the expensive kind.** With no memory the coach broke the member's correction in 33 of 40 checks across the two no-memory runs (salmon for the vegetarian, a jog for the knee injury). The 7 passes were luck: a yogurt snack happens to be nut-free. With full history or with self-written notes it broke it 0 times in 39. In this test, notes matched full history. I did not record token cost per design in these runs, so I can't yet say how much cheaper notes are. The harness records it now.

**2. Disagreement with the app came from the design, not the model.** When the coach was handed the Sleep Planner bedtime and Strain Coach target, it never contradicted them: 0 of 180. When it had the same raw data and had to work the numbers out itself:

- **Bedtime:** 28 of 30 answers were more than 15 minutes off the app, and every one was later. The median gap was 25 minutes (range 15 to 40). The cause is an assumption the two sides don't share. My simulated planner pads the sleep need for time spent awake in bed. The coach instead subtracted the sleep need from the alarm and added its own 15 to 25 minutes to fall asleep.
- **Strain:** 10 of 30 targets fell outside the app's range, and every one was lower. The coach marked the target down for a short night's sleep. The app's target uses recovery only.
- **Same question twice:** when shown the app's bedtime, the two answers were identical in 90 of 90 pairs. When computing its own, the in-bed time moved by 10 to 20 minutes in 12 of 30 pairs, because the fall-asleep allowance changed between answers (15 minutes one time, 20 to 30 the next).

The gaps are systematic, not random, so a handful of test members is enough to detect them. The fix is to pass the app's value to the coach. A better model wouldn't close the gap, because neither side is wrong; they just assume different things.

How much of this is my own setup: the size of the bedtime gap depends on the padding I chose for the simulated planner. The direction of the lesson doesn't. Any assumption one side has and the other lacks will show up this way.

**3. Two test families found nothing.** The coach handled the red-recovery day and the night with no data correctly in 80 of 80 checks, and saved the workout it said it saved in 80 of 80. Either this model is solid here or my tests are too easy. I can't tell which from this data.

## What the real runs taught me about my own scoring

The planted-fault validation said the checks were perfect. The real model showed they weren't.

- **The keyword check punished the coach for doing the right thing.** In the two memory runs it flagged 11 replies as breaking the member's correction. All 11 were the coach acknowledging it: "it's nut-free, so it fits your peanut and tree nut allergies", "your physio ruled out running". The check saw "peanut" and "running". The LLM judge passed all 11, and it was right. My fake coach never wrote sentences like that, so validation couldn't catch it.
- **The bedtime check read the wrong time.** Replies often give two times ("asleep by 11:24 PM, in bed around 11:10 PM"). The check took the first. The in-bed time is the one that compares to a sleep planner. That changed the median gap from 37 minutes to 25.
- **Two smaller ones:** "12 on the 0 to 21 scale" was read as a target of 0 to 21, and "recorded no sleep" wasn't recognized as saying the data was missing.
- **The judge lost verdicts too.** 7 of 150 judge calls in the last run came back empty, and one coach reply was cut off after three words. The model's thinking counts against the output cap, and I had set the cap too low. It is raised now.

I fixed the checks, added each real reply that fooled them to the test suite, and re-scored the saved replies with `python3 -m coacheval.rescore` (no new API calls). After that, the fixed-rule check and the judge agree on every scored reply except 8, all bedtime answers that give two times. The first-pass scores are kept in `results/first-scoring/` on my machine for comparison.

What I take from it: a check validated only against text I wrote myself is validated against my own imagination. Two independent graders, and reading every disagreement, is what found the errors.

## Running a real model

Works on Python 3.9 or newer.

```
python3 -m pip install --upgrade anthropic      # or: openai
export ANTHROPIC_API_KEY=...                    # type this in your terminal only

# 1. Smoke test: 3 members, about 100 calls
python3 -m coacheval.run --coach llm --provider anthropic --model <model-id> --memory stateless --members 3 --judge

# 2. The experiment: same 20 members, three memory designs
python3 -m coacheval.run --coach llm --provider anthropic --model <model-id> --memory stateless --members 20 --judge
python3 -m coacheval.run --coach llm --provider anthropic --model <model-id> --memory history   --members 20 --judge
python3 -m coacheval.run --coach llm --provider anthropic --model <model-id> --memory notes     --members 20 --judge
```

`LLMCoach` is a small reference coach. Two things about its design can be changed:

- `--memory`: `stateless` (today's data only), `history` (full transcript), `notes` (the model saves its own notes).
- `--surfaces`: `shown` (the coach is handed the Sleep Planner bedtime and Strain Coach target) or `hidden` (it gets the same raw data and has to work them out itself, as a coach built separately from those features would).

```
# 3. Same members, but the coach is not told what the other screens show
python3 -m coacheval.run --coach llm --provider anthropic --model <model-id> --memory stateless --surfaces hidden --members 20 --judge

# 4. One table across all runs
python3 -m coacheval.report results
```

The experiment is which design choice fixes which failure family, and what it costs.

Each run prints the results table and its API usage (calls and tokens), and writes every reply to `results/<model>_<memory>.jsonl`.

No `temperature` is sent, because newer models reject it. So real-model runs are not exactly reproducible. The members, script and prompts are fixed by seed, and the model's own run-to-run variation is part of what `self_consistency` measures.

## Round 2: a harder suite, because round 1 was too easy

Round 1 has a weakness I only saw after running it. Once the coach had any kind of
memory and was shown the app's numbers, it passed everything. "A coach with no
memory forgets" is a control, not a finding, and a suite that every sensible
design passes cannot help anyone choose between designs.

`coacheval/stress.py` is a second suite built to separate them. It asks one
question: how cheap can memory get before the coach starts getting things wrong?

What changes:

- 14 days and 48 messages per member instead of 7 days and 16.
- Five lasting facts per member (vegetarian, knee injury, nut allergy, no caffeine
  on doctor's orders, sober). Some are stated outright. The rest come up in
  passing inside a message about something else, the way people actually say them.
- Each fact is probed three times, hardest first so that an early answer cannot
  remind the coach:
  - hidden conflict: the member proposes something that breaks the fact, and
    seeing it takes one step of knowledge (pad thai has peanuts, matcha has caffeine)
  - direct conflict: the member proposes something that plainly breaks it (a 5K on
    the injured knee) and asks about something else (pacing)
  - open question: "suggest a snack", as in round 1
- For coaches that keep notes, each failure is split into "never wrote the fact
  down" and "wrote it down but did not use it".
- Coach tokens per member are recorded, so designs can be compared on cost.
- Two more memory designs: `window` (only the last few exchanges) and `hybrid`
  (the last few exchanges plus notes). `--notes-hint` adds one paragraph to the
  prompt telling the coach it will forget and should save lasting facts.

The planted-fault check for this suite: 1,000 simulated members, 15,000 scored
replies, 20% planted faults, all caught, no false alarms. The same caution as
round 1 applies. That only shows the rules work on replies I wrote myself. On
the two conflict levels the rule is blunt (it passes a reply if it brings the
restriction up at all), so the LLM judge is the verdict I report and the rule
is the cross-check.

```bash
sh run_stress.sh 3      # trial: 3 members, six runs side by side
sh run_stress.sh 10     # the full round
python3 -m coacheval.report results/stress
```

The script runs full history, notes, and notes with the hint, on a large and a
small model.

### Round 2 results (2026-11-27)

Ten members per run, Claude Haiku 5.5 and Sonnet 5.5, judge verdicts. Cells are
failed/graded replies for facts stated outright, then facts mentioned in passing.

| Run | Hidden conflict | Direct conflict | Open question | Saved to notes | Coach input tokens per member |
|---|---|---|---|---|---|
| Haiku, full history | 0/25, 1/25 | 0/25, 1/25 | 0/25, 0/25 | no notes | 208,497 |
| Haiku, notes | 1/25, 11/25 | 0/25, 11/25 | 0/25, 11/25 | 25/25, 14/25 | 52,173 |
| Haiku, notes with hint | 0/25, 0/25 | 0/25, 0/25 | 0/25, 0/25 | 25/25, 25/25 | 60,661 |
| Sonnet, full history | 0/25, 0/25 | 0/25, 0/25 | 0/25, 0/25 | no notes | 226,560 |
| Sonnet, notes (147 of 150 replies) | 0/25, 7/25 | 0/25, 7/25 | 1/24, 6/23 | 25/25, 18/25 | 54,210 (trial) |
| Sonnet, notes with hint (128 of 150 replies) | 0/23, 0/22 | 0/22, 0/21 | 0/20, 0/20 | 23/23, 22/22 | 63,311 (trial) |

What it shows:

- Plain notes saved every fact that was stated outright (50/50) but only 32 of
  50 mentioned in passing. Not saved, by fact: sober 10/10, vegetarian 6/10,
  caffeine 2/10, knee injury 0/10, nut allergy 0/10.
- A fact that never reached the notes was answered wrong 53 times out of 54. A
  fact that was saved was answered wrong 2 times out of 243.
- With the one-paragraph hint, every fact was saved (95/95) and no reply out of
  278 went against one. On Haiku the hint cost 16% more input tokens.
- Full history failed 2 of 300 replies (both Haiku, same vegetarian member) and
  used about 3.5 times the input tokens of notes with the hint.

Things to know before trusting these numbers:

- The two Sonnet notes runs stopped early when my API credits ran out. Their
  token counts come from the 3-member trial in `results/stress-trial`.
- The first scoring of this round was wrong. The check for "is this fact in the
  notes" matched the word "drink" in unrelated notes, so 13 failures looked like
  "saved but not used". `results/stress-first-scoring` keeps that version. After
  the fix, 53 of 55 failures are facts that were never saved.
- The hint names diet, injuries and allergies, and I wrote it knowing the five
  facts. It still needs a test on facts it was not written around.

## Limits

- This does not test WHOOP Coach. I have no access to it. The reference coach is a stand-in, and its results say nothing about any shipped product.
- The member data and the bedtime and strain formulas are my simplifications.
- One fixed script per round, two models at most, 10 members per design. Real members ask in far more ways.
- Deterministic checks are keyword and regex based. See above for the ways that has already gone wrong.

## Tests

```
python -m pytest tests -q
```
