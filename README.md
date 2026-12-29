# Red Nose

**My personal agent for the bugs I never get round to.** It lives on a Fly.io Sprite and watches my project. A bug report goes in. A failing test comes out, then a fix that makes it pass. Then it tries to break its own fix. It all happens on its own Fly.io Sprite, inside an extremely ugly sweater.

Built for [Fly.io Hack-mas 2026](https://fly.io/hackmas).

## What it does

1. **Reads the bug.** It fetches the GitHub issue and clones the repo.
2. **Writes a test.** An AI writes one pytest file from the report.
3. **Sees it fail.** The test has to fail on an assertion, twice in a row. Tests that pass, crash or flake are thrown away and tried again.
4. **Writes a fix.** The AI changes one existing file, or up to three if the bug needs it.
5. **Sees it pass.** The new test and the rest of the suite must all pass.
6. **Tries to break it.** It damages its own fix in up to 8 small ways, such as turning `>=` into `>`, shared between the files it changed, and reruns the tests each time. If a break slips through, it writes a stronger test, which must still fail on the old code and pass on the new.

It then opens a **draft** pull request and comments on the issue with the evidence. If the Box connector is allowed, it also files a verification receipt there and puts the receipt's SHA-256 on GitHub, so anyone holding the receipt can check it hasn't changed. Running an issue again updates the same draft and comment, unless a person has added commits to the draft. It never merges anything. If the report isn't a bug, it says why.

The page shows each run live. The beetle is knitted row by row as the work goes on, and its nose turns red when the bug is reproduced and green when it's fixed. Any finished run can be replayed. Press the nose.

## Why it needs a Sprite

- **It runs code**, so it needs a real Linux machine that isn't yours.
- **The GitHub connector** holds the token outside the Sprite. The agent calls `http://sprite.internal/v1/gateway/github/...` and never sees a credential.
- **The Box connector** is optional. It keeps a "Red Nose evidence" folder, one file per run, and checks each upload's hash.
- **It sleeps when nobody needs it**, and wakes for a visitor or a schedule.

## Set it up

You need a Sprite with a GitHub connector whose access policy allows it, and Claude Code, Codex or Gemini signed in on the Sprite.

```bash
git clone https://github.com/heyy-Haarsh/rednose.git && ./rednose/setup.sh
```

Setup finds a signed-in AI, starts the page as a service and prints the key for starting runs. From your own computer, make the page public:

```bash
fly sprites config update -s rednose --url-auth public
```

To work on another repo, set `"repo": "owner/name"` in `~/.rednose/config.json`.

While someone is watching the page, it looks for new issues every 30 seconds. After two quiet minutes it stops, so the Sprite can sleep.

### Check for new issues on a schedule

```bash
fly sprites automations create -o YOUR_ORG rednose night-shift \
  --cron '0 9 * * *' --timezone Asia/Kolkata \
  --exec --after sleep_if_woken --timeout 30m \
  -- /home/sprite/rednose/.venv/bin/python /home/sprite/rednose/rednose.py --new
```

### Let visitors run a prepared bug

Give an issue the `try-me` label and anyone can run it from the page without the key, up to 5 runs a day in total. Change that with `"daily_tries"` in `~/.rednose/config.json`. When the runs are used up, visitors can still replay.

## Safety

- **Strangers:** issues from outside the project are ignored unless someone with access adds the `rednose` label.
- **The AI** has no tools, connected apps or permission bypass when it's Claude, and a read-only sandbox when it's Codex.
- **AI-written code** can't import outside the project and a short safe list, or use calls such as `open` and `eval`.
- **Test runs** each get a brand-new copy of the project, deleted afterwards, so nothing carries over. They also get a clean environment. Where the Sprite allows it, they have no network and can't see the AI logins.
- **The page checks itself.** Every 10 minutes the server tries to do what should be impossible, such as reaching the network from a test run or reading your GitHub account, and shows what really happened.

The GitHub and Box logins are never on the Sprite. The AI login is. Red Nose also runs the repo's own code, so only point it at repos you trust.

## Lock the connectors down

By default the GitHub connector can reach every repo you can. In `policies/`, `github.json` limits it to the demo repo and `box.json` limits Box to folders and uploads. Apply one from your own computer:

```bash
fly sprites api /v1/oauth/connections/CONNECTION_ID -X PUT -H "Content-Type: application/json" -d @policies/github.json
```

## Benchmark

`bench/` holds four bugs and three false alarms. Each fix is graded by a hidden test that Red Nose never sees, and nothing is posted anywhere.

```bash
.venv/bin/python bench/run.py 3
```

That runs every case three times and prints a table. Every run counts, including the bad ones.

## Tests

```bash
.venv/bin/python -m pytest tests
```

Fonts: Archivo and Martian Mono, under the SIL Open Font License.
