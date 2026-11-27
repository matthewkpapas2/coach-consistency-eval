"""One tiny API call per model, so a bad key or model name shows up before a long run starts.

  python3 -m coacheval.preflight <model> [<model> ...]

Prints one line per model. Exits with an error if the first model fails.
"""
from __future__ import annotations
import sys


def check(model: str):
    try:
        import anthropic
        r = anthropic.Anthropic(max_retries=2, timeout=60).messages.create(
            model=model, max_tokens=400, messages=[{"role": "user", "content": "Reply with the word ok."}])
        return True, r.stop_reason
    except Exception as e:   # the SDK's messages do not include the key
        return False, f"{type(e).__name__}: {str(e)[:300]}"


def main():
    results = [(m,) + check(m) for m in sys.argv[1:]]
    for model, ok, detail in results:
        print(f"{'ok  ' if ok else 'FAIL'}  {model}" + ("" if ok else f"   {detail}"))
    if results and not results[0][1]:
        sys.exit(1)


if __name__ == "__main__":
    main()
