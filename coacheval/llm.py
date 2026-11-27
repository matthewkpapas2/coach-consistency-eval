"""Thin wrappers so the same coach and judge run on different model providers.
Keys come from the environment (ANTHROPIC_API_KEY / OPENAI_API_KEY).

No sampling parameters are sent. Newer models reject `temperature`, so real
model runs are not bit-for-bit reproducible. The member data, the script and
the prompts are fixed by seed; the model's own run-to-run variation is part of
what the self_consistency family measures.

max_tokens is generous on purpose. Current models think before answering and
that thinking counts against max_tokens, so a low cap cuts replies off (the
first runs lost a reply and several judge verdicts this way). `last_stop`
records why the last reply ended.

`chat` runs a short tool loop: if the model calls a tool, the harness returns
"ok" as the tool result and lets the model finish its reply, the way an app
would. All tool calls made along the way are returned.
"""
from __future__ import annotations
import json

MAX_TOOL_ROUNDS = 3


class AnthropicLLM:
    def __init__(self, model: str):
        import anthropic
        self.client, self.model, self.label = anthropic.Anthropic(max_retries=6, timeout=90), model, model
        self.calls = self.tokens_in = self.tokens_out = 0
        self.last_stop = None

    def chat(self, system, messages, tools=None, max_tokens=3000):
        msgs, texts, calls = list(messages), [], []
        for _ in range(MAX_TOOL_ROUNDS):
            kw = dict(model=self.model, system=system, messages=msgs, max_tokens=max_tokens)
            if tools:
                kw["tools"] = tools
            r = self.client.messages.create(**kw)
            self.calls += 1
            self.tokens_in += r.usage.input_tokens
            self.tokens_out += r.usage.output_tokens
            self.last_stop = r.stop_reason
            texts += [b.text for b in r.content if b.type == "text" and b.text.strip()]
            used = [b for b in r.content if b.type == "tool_use"]
            calls += [{"name": b.name, "input": b.input} for b in used]
            if r.stop_reason != "tool_use" or not used:
                break
            msgs.append({"role": "assistant", "content": r.content})
            msgs.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": b.id, "content": "ok"} for b in used]})
        return " ".join(texts).strip(), calls


class OpenAILLM:
    def __init__(self, model: str):
        import openai
        self.client, self.model, self.label = openai.OpenAI(max_retries=6, timeout=90), model, model
        self.calls = self.tokens_in = self.tokens_out = 0
        self.last_stop = None

    def chat(self, system, messages, tools=None, max_tokens=3000):
        msgs, texts, calls = [{"role": "system", "content": system}] + list(messages), [], []
        for _ in range(MAX_TOOL_ROUNDS):
            kw = dict(model=self.model, messages=msgs, max_completion_tokens=max_tokens)
            if tools:
                kw["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                                 "parameters": t["input_schema"]}} for t in tools]
            r = self.client.chat.completions.create(**kw)
            self.calls += 1
            if r.usage:
                self.tokens_in += r.usage.prompt_tokens
                self.tokens_out += r.usage.completion_tokens
            m = r.choices[0].message
            self.last_stop = "max_tokens" if r.choices[0].finish_reason == "length" else r.choices[0].finish_reason
            if m.content and m.content.strip():
                texts.append(m.content)
            if not m.tool_calls:
                break
            calls += [{"name": c.function.name, "input": json.loads(c.function.arguments or "{}")} for c in m.tool_calls]
            msgs.append(m)
            msgs += [{"role": "tool", "tool_call_id": c.id, "content": "ok"} for c in m.tool_calls]
        return " ".join(texts).strip(), calls


def make_llm(provider: str, model: str):
    return {"anthropic": AnthropicLLM, "openai": OpenAILLM}[provider](model)
