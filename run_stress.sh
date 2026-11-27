#!/bin/sh
# Runs the harder 14-day suite on two models and three memory designs, side by side.
#   sh run_stress.sh 3     quick trial with 3 members per run
#   sh run_stress.sh 10    the full round
# Needs ANTHROPIC_API_KEY to be set in this Terminal window first.
N=${1:-3}
BIG=${BIG_MODEL:-claude-sonnet-5-5}
SMALL=${SMALL_MODEL:-claude-haiku-5-5}
OUT=${OUT:-results/stress}

# Use a Python that has the anthropic package. A Mac often has more than one python3.
PY=""
for c in $PYTHON python3 /usr/bin/python3 python3.9 python3.10 python3.11 python3.12 python3.13; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c "import anthropic" >/dev/null 2>&1; then PY="$c"; break; fi
done
if [ -z "$PY" ]; then
  echo "None of the Pythons on this Mac has the anthropic package. Install it with:"
  echo "  python3 -m pip install anthropic"
  echo "then run this script again. Nothing was started and nothing was charged."
  exit 1
fi
if [ -z "$ANTHROPIC_API_KEY" ]; then
  echo "ANTHROPIC_API_KEY is not set in this Terminal window. Set it, then run this again."
  exit 1
fi

echo "Using $PY. Checking the key and both models with one tiny call each..."
CHECK=$("$PY" -m coacheval.preflight "$BIG" "$SMALL")
STATUS=$?
echo "$CHECK"
if [ $STATUS -ne 0 ]; then
  echo "The check on $BIG failed, so nothing was started. The line above says why."
  exit 1
fi
MODELS="$BIG"
if echo "$CHECK" | grep -q "^ok    *$SMALL"; then MODELS="$BIG $SMALL"; else echo "Skipping $SMALL because its check failed."; fi

mkdir -p "$OUT/logs"
COUNT=0
for MODEL in $MODELS; do
  for MEM in history notes hint; do
    if [ "$MEM" = "hint" ]; then ARGS="--memory notes --notes-hint"; else ARGS="--memory $MEM"; fi
    "$PY" -m coacheval.run --suite stress --coach llm --model "$MODEL" $ARGS \
      --members "$N" --judge --judge-model "$BIG" --out "$OUT" \
      > "$OUT/logs/$MODEL-$MEM.log" 2>&1 &
    COUNT=$((COUNT + 1))
  done
done
echo "$COUNT runs started with $N members each. Leave this window open. Progress is in $OUT/logs/."
wait
echo
FAILED=0
for MODEL in $MODELS; do
  for MEM in history notes hint; do
    if ! grep -q "^coach=" "$OUT/logs/$MODEL-$MEM.log"; then
      FAILED=$((FAILED + 1))
      echo "FAILED: $MODEL $MEM. Last lines of its log:"
      tail -n 3 "$OUT/logs/$MODEL-$MEM.log"
      echo
    fi
  done
done
"$PY" -m coacheval.report "$OUT"
echo
if [ $FAILED -eq 0 ]; then echo "All $COUNT runs finished."; else echo "$FAILED of $COUNT runs failed. See above."; fi
