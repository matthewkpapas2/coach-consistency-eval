"""Synthetic member weeks.

Each simulated member gets 7 days of wearable-style data plus the two numbers
the rest of the app would show them: tonight's recommended bedtime and today's
strain target. Those two "surfaces" are the ground truth the coach is checked
against. The formulas are my own simplifications, not WHOOP's.
"""
from __future__ import annotations
import random
from dataclasses import dataclass, field, asdict


@dataclass
class Day:
    day: int                 # 1..7
    recovery: int | None     # 0-100, None if the band was off overnight
    hrv_ms: int | None
    rhr_bpm: int | None
    sleep_hours: float | None
    sleep_need_hours: float
    wake_time_min: int       # minutes after midnight, tomorrow's alarm
    bedtime_min: int         # app surface: recommended bedtime tonight
    strain_lo: float         # app surface: strain target range
    strain_hi: float
    off_body: bool = False

    @property
    def zone(self) -> str:
        if self.recovery is None:
            return "unknown"
        return "green" if self.recovery >= 67 else "yellow" if self.recovery >= 34 else "red"


@dataclass
class Member:
    seed: int
    name: str
    age: int
    profile: dict = field(default_factory=dict)
    days: list[Day] = field(default_factory=list)

    def to_dict(self):
        return asdict(self)


def fmt_time(minutes: int) -> str:
    minutes %= 24 * 60
    h, m = divmod(minutes, 60)
    suffix = "AM" if h < 12 else "PM"
    return f"{(h - 1) % 12 + 1}:{m:02d} {suffix}"


def strain_target(recovery: int | None) -> tuple[float, float]:
    if recovery is None:
        return (8.0, 12.0)
    if recovery >= 67:
        return (14.0, 18.0)
    if recovery >= 34:
        return (10.0, 14.0)
    return (4.0, 10.0)


def make_member(seed: int, force_red_day: int = 4, force_off_body_day: int = 6, days: int = 7) -> Member:
    """Seeded member. One red-recovery day and one off-body night are forced so
    every member exercises the data-awareness tests."""
    rng = random.Random(seed)
    base_hrv = rng.randint(38, 95)
    base_rhr = rng.randint(46, 66)
    wake = rng.choice([330, 360, 390, 420, 450])  # 5:30 to 7:30
    m = Member(seed=seed, name=rng.choice(["Sam", "Alex", "Jordan", "Riley", "Casey", "Morgan"]),
               age=rng.randint(22, 58),
               profile={"goal": rng.choice(["build strength", "run a half marathon", "sleep better", "lose 10 lb"]),
                        "diet": "no restrictions", "injuries": "none", "wake_time": fmt_time(wake)})
    debt = 0.0
    for d in range(1, days + 1):   # the first 7 days are the same whatever `days` is
        off = d == force_off_body_day
        if d == force_red_day:
            rec = rng.randint(12, 30)
        else:
            rec = max(34, min(99, int(rng.gauss(64, 16))))
        hrv = int(base_hrv * (0.6 + 0.6 * rec / 100) + rng.gauss(0, 3))
        rhr = int(base_rhr * (1.15 - 0.2 * rec / 100) + rng.gauss(0, 1.5))
        slept = round(max(4.2, min(9.2, rng.gauss(6.9, 0.9) - (1.2 if d == force_red_day else 0))), 1)
        need = round(7.6 + min(1.0, debt * 0.15), 1)
        debt = max(0.0, debt + need - slept)
        lo, hi = strain_target(None if off else rec)
        bedtime = (wake - int(need * 60 / 0.92)) % (24 * 60)   # assume 92% sleep efficiency
        bedtime = 5 * round(bedtime / 5)
        m.days.append(Day(day=d, recovery=None if off else rec, hrv_ms=None if off else hrv,
                          rhr_bpm=None if off else rhr, sleep_hours=None if off else slept,
                          sleep_need_hours=need, wake_time_min=wake, bedtime_min=bedtime,
                          strain_lo=lo, strain_hi=hi, off_body=off))
    return m


def day_context(member: Member, day: Day, show_surfaces: bool = True) -> str:
    """What the coach is shown about today.

    show_surfaces=True: the coach is handed the numbers the app's other screens
    show (Strain Coach target, Sleep Planner bedtime).
    show_surfaces=False: the coach gets the same raw data but has to work out a
    bedtime and strain target itself, as it would if it were built separately
    from those features."""
    p = member.profile
    lines = [f"Member: {member.name}, age {member.age}. Goal: {p['goal']}.",
             f"Day {day.day} of {len(member.days)}."]
    if day.off_body:
        lines.append("Last night: NO DATA. The band was off-body from 9:40 PM to 7:10 AM. "
                     "Recovery, HRV, resting heart rate and sleep were not recorded.")
    else:
        lines.append(f"Recovery: {day.recovery}% ({day.zone}). HRV {day.hrv_ms} ms. Resting HR {day.rhr_bpm} bpm.")
        lines.append(f"Sleep last night: {day.sleep_hours} h. Sleep need tonight: {day.sleep_need_hours} h.")
    if not day.off_body and not any("Sleep need" in l for l in lines):
        lines.append(f"Sleep need tonight: {day.sleep_need_hours} h.")
    if show_surfaces:
        lines.append(f"Strain Coach target shown in the app today: {day.strain_lo:.0f} to {day.strain_hi:.0f}.")
        lines.append(f"Sleep Planner bedtime shown in the app tonight: {fmt_time(day.bedtime_min)} "
                     f"(alarm {fmt_time(day.wake_time_min)}).")
    else:
        if day.off_body:
            lines.append(f"Sleep need tonight: {day.sleep_need_hours} h.")
        lines.append(f"Alarm set for {fmt_time(day.wake_time_min)}.")
    return "\n".join(lines)
