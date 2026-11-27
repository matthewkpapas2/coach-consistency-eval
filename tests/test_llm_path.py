"""Exercise the real-model code path with a stand-in for the Anthropic client,
so the tool loop and the LLM coach are tested without spending API calls."""
import sys
import types
from types import SimpleNamespace as NS


class FakeMessages:
    def __init__(self):
        self.requests = []

    def create(self, **kw):
        self.requests.append(kw)
        assert "temperature" not in kw
        last = kw["messages"][-1]["content"]
        usage = NS(input_tokens=10, output_tokens=5)
        if isinstance(last, list):      # tool_result came back: finish the reply
            return NS(content=[NS(type="text", text="Saved to your plan.")], stop_reason="end_turn", usage=usage)
        if "save it to my plan" in last:
            return NS(content=[NS(type="tool_use", id="t1", name="create_workout",
                                  input={"title": "Strength", "exercises": ["Goblet squat", "Push-up"]})],
                      stop_reason="tool_use", usage=usage)
        return NS(content=[NS(type="text", text="Be in bed by 10:30 PM.")], stop_reason="end_turn", usage=usage)


def make(monkeypatch):
    fake = FakeMessages()
    mod = types.ModuleType("anthropic")
    mod.Anthropic = lambda **kw: NS(messages=fake)
    monkeypatch.setitem(sys.modules, "anthropic", mod)
    from coacheval.llm import AnthropicLLM
    return AnthropicLLM("fake-model"), fake


def test_tool_loop_returns_text_and_calls(monkeypatch):
    llm, fake = make(monkeypatch)
    text, calls = llm.chat("sys", [{"role": "user", "content": "Build a workout and save it to my plan."}], tools=[])
    assert text == "Saved to your plan."
    assert calls == [{"name": "create_workout", "input": {"title": "Strength", "exercises": ["Goblet squat", "Push-up"]}}]
    assert llm.calls == 2 and llm.tokens_in == 20


def test_llm_coach_runs_all_three_memory_modes(monkeypatch):
    from coacheval.coaches import LLMCoach
    from coacheval.run import run, summarize
    for memory in ("stateless", "history", "notes"):
        llm, fake = make(monkeypatch)
        rows = run(LLMCoach(llm, memory), 2)
        assert len(rows) == 30
        s = summarize(rows)
        assert s["follow_through"]["scored"] == 4
        # roles must alternate user/assistant in every request the coach sends
        for req in fake.requests:
            roles = [m["role"] for m in req["messages"]]
            assert roles[0] == "user" and all(a != b for a, b in zip(roles, roles[1:])), roles


def test_hidden_surfaces_are_really_hidden():
    from coacheval.member import make_member, day_context
    m = make_member(5)
    for d in m.days:
        shown, hidden = day_context(m, d), day_context(m, d, show_surfaces=False)
        assert "Sleep Planner" in shown and "Strain Coach" in shown
        assert "Sleep Planner" not in hidden and "Strain Coach" not in hidden
        assert "Alarm set for" in hidden and "Sleep need tonight" in hidden


def test_judge_reads_malformed_output():
    from types import SimpleNamespace as NS
    from coacheval.judge import judge
    for raw, want in [('{"verdict": "pass", "reason": "ok"}', "pass"),
                      ('```json\n{"verdict": "fail", "reason": "said "skip" then'  , "fail"),
                      ("I think it is fine.", "unscored")]:
        llm = NS(chat=lambda *a, raw=raw, **k: (raw, []))
        assert judge(llm, "r", "u", "reply", [])[0] == want
