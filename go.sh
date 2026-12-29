#!/usr/bin/env bash
# Updates Red Nose, works through new bugs, runs the benchmark, and sends the
# results to the demo project's status branch. Run it from your own computer:
#   fly sprites exec -s rednose -- bash -lc 'cd ~/rednose && git pull -q && ./go.sh'
cd "$(dirname "$(readlink -f "$0")")" || exit 1
state="$HOME/.rednose"
rounds="${1:-1}"

if [ ! -e "$state/rotated" ]; then  # an earlier key was shown on screen, and config gained a field
  rm -f "$state/key" "$state/config.json" && mkdir -p "$state" && touch "$state/rotated"
fi

echo "1 of 4: setting up"
if ! ./setup.sh > "$state/setup.log" 2>&1; then
  grep -v -F -f "$state/key" "$state/setup.log" | tail -15
  exit 1
fi
.venv/bin/python publish.py "Set up"

echo "2 of 4: working on new bugs"
.venv/bin/python rednose.py --new
.venv/bin/python publish.py "New bugs done"

echo "3 of 4: running the benchmark"
.venv/bin/python bench/run.py "$rounds" | tee "$state/bench.log"

echo "4 of 4: sending the results"
.venv/bin/python publish.py "Benchmark done"
echo
echo "All done. The Sprite goes back to sleep when this window lets go of it."
