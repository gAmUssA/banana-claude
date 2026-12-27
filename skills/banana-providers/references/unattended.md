# Unattended setup

For a job that runs with nobody there to answer. Set it up once with the user.

## Before the first run

1. The user approves a standing budget in a normal session (step 4 of the skill).
   The job can only use the models and limits of that budget.
2. The OpenRouter key must be available without a prompt, through a launcher that
   gives it to one command. The example uses `secrets exec openrouter --`; replace
   it in both places with your own, such as `op run --env-file FILE --`.
3. Claude must be signed in with the subscription: `claude auth status` shows
   `"authMethod": "claude.ai"`.

## The command

Change the first two lines and the prompt.

```bash
OUT="$HOME/Pictures/banana"
KEY="secrets exec openrouter --"
PLUGIN="$(claude plugin list --json | python3 -Ic 'import json, sys
print(next(p["installPath"] for p in json.load(sys.stdin)
           if p["id"].startswith("banana-claude@")))')"
DIR="$PLUGIN/skills/banana-providers/scripts"
mkdir -p "$OUT"
printf '%s\n' "This is an unattended run and nobody can answer questions.
Use the banana-providers skill. Run one command in each Bash call.
Start the paid command with: $KEY
Save in $OUT. Report the file, the cost and whether the picture matches.
Make one widescreen 2K slide with FLUX Klein: a robot librarian handing a book to
a reader, with a wooden sign reading \"READ THE LOG\" and no other text." |
env -u ANTHROPIC_API_KEY -u ANTHROPIC_AUTH_TOKEN \
  claude -p --permission-mode dontAsk --max-turns 25 \
  --output-format stream-json --verbose \
  --allowedTools Skill Read \
    "Bash(python3 -I \"$DIR/render.py\" *)" \
    "Bash(python3 -I \"$DIR/budget.py\" show)" \
    "Bash($KEY python3 -I \"$DIR/render.py\" *)" \
  --disallowedTools Write Edit "Bash(*budget.py\" set*)" "Bash(*budget.py set*)" \
    "Bash(*approval_gate.py*)" > "$OUT/last-run.jsonl"
```

- The quotes inside the rules matter. A rule without them does not match the
  command that the skill runs, and the job stops before it makes a picture.
- The folder of the plugin has the version in its name, so the command looks it up
  on each run. If you linked the skill into `~/.claude/skills`, use that folder.
- The job may not set a budget. Only the user can approve spending.

## Subscription, not an API key

- `env -u` removes an API key from the job, because Claude Code would use the key
  instead of the subscription. An `apiKeyHelper` in the settings does the same, so
  do not set one.
- Never start `claude` itself under the key launcher, and never use `--bare`, which
  does not read the subscription login.
- In `last-run.jsonl` the first `init` line must show `"apiKeySource":"none"`.
  `total_cost_usd` is what the tokens would cost on the API. With the subscription
  it is not billed, but the run counts toward the usage limits.

## From a timer on macOS

Save the command as a script and start it from a launchd agent in
`~/Library/LaunchAgents`, with `StartCalendarInterval` for the time.

- launchd does not read the shell profile. Set `PATH` under `EnvironmentVariables`
  to the folders of `claude`, `python3` and the key launcher.
- Set `StandardErrorPath`, or the reason for a failed start is lost.
- Tested on 2026-12-26 with the user signed in and the Mac awake. Not tested while
  the Mac is locked, asleep or signed out, when the Keychain can be closed.
