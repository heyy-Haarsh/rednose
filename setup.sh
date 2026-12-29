#!/usr/bin/env bash
# Sets Red Nose up on a Fly.io Sprite. Safe to run again after a git pull.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
state="$HOME/.rednose"
mkdir -p "$state" && chmod 700 "$state"

[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -m pip install -q pytest

[ -s "$state/key" ] || (umask 077; .venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(9))' > "$state/key")

if [ ! -s "$state/config.json" ]; then
  echo "Looking for an AI that is signed in (up to a minute each)..."
  scratch="$(mktemp -d)"
  for ai in 'claude -p --tools "" --strict-mcp-config --permission-mode dontAsk' \
            'codex exec --skip-git-repo-check --sandbox read-only -' \
            'gemini -p "Follow the instructions on stdin."'; do
    name="${ai%% *}"
    command -v "$name" >/dev/null || continue
    if (cd "$scratch" && echo 'Reply with only the word JINGLE.' | timeout 60 bash -c "$ai" 2>/dev/null | grep -q JINGLE); then
      AI="$ai" .venv/bin/python -c 'import json,os; print(json.dumps({"ai_cmd": os.environ["AI"], "path": os.environ["PATH"]}))' > "$state/config.json"
      echo "Using $name."
      break
    fi
    echo "$name isn't signed in."
  done
  if [ ! -s "$state/config.json" ]; then
    echo "Sign in to one first: run claude, codex or gemini, log in, exit, then run ./setup.sh again."
    exit 1
  fi
fi

sprite-env service register http --port 8080 --protocol http --cwd "$PWD" -- "$PWD/.venv/bin/python" server.py \
  || sprite-env service restart http
sprite-env service restart http >/dev/null 2>&1 || true

echo
echo "Red Nose is ready. Your key for starting runs from the page:"
cat "$state/key"
