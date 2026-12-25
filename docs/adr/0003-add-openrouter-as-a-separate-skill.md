# 0003: Add OpenRouter as a separate skill

- Status: proposed
- Date: 2026-12-25

## Context

The fork should reach image models that are not from Google. Upstream's scripts
allow one host, one credential and Google's request format, and its tests keep
the file list of the banana skill closed. Upstream 4.0.0 is still under review,
and its core files change often. The [research](../research/image-providers.md)
compares the routes.

## Decision

- `skills/banana-providers` is a skill of its own. It serves the GPT Image
  and Nano Banana models that speaker-toolkit supports, FLUX 3.1 Image and
  two draft models (FLUX 3 Klein and Gemini 3.1 Flash Lite Image),
  through OpenRouter. Deck features such as builds and slide insertion are not part of it.
- It imports only `approval_gate.py` from the banana skill. That file takes the
  recipient, price and details as arguments. Nothing else is shared.
- For scheduled work a person sets a budget once with `budget.py`: a total, a
  limit for one picture, an end date, the models, and whether pictures may be
  sent. `render.py --unattended` draws on it. The limit is taken out before the
  request, and an unknown cost counts as spent. The person types the total in
  a terminal, or says yes in the chat and the agent records that. The script cannot
  check a chat approval, and a program with the user's rights could edit the file,
  so the key's credit limit stays the real stop.
- Without a budget, one approval covers one request to one named vendor. There are no retries, no
  fallbacks and no redirects. Vendors that train on the data are excluded by default.
- FLUX has a flat list price, so its approval limit is exact. OpenAI publishes
  only estimates for GPT Image, so that approval says so and asks for twice the
  estimate. OpenAI also publishes no token count for reference images. The plan
  assumes 10,000 tokens each, which is this fork's guess. The credit limit of
  the OpenRouter key is the only hard stop.
- `OPENROUTER_API_KEY` comes from the environment. The plugin does not store it.
- Pictures come back inside the answer, so no second host is contacted.

## Checked with paid requests

On 2026-12-25 one picture each from FLUX 3.1, Nano Banana 3 and GPT Image 2.6
Sunburst cost $0.0225, $0.044634 and $0.05294, $0.120074 in total. The provider
name, the cost and `data_collection: deny` worked as documented. Nano Banana 3
cost more than its image tokens alone, so Gemini estimates now include thinking.
The other models, references and sizes above 1K have not been run.

## Before this reaches main

- Upstream releases 4.0.0 and the fork syncs it. The review branch may change,
  so this work stays on `next/upstream-4.0` until then.
- `openrouter.ai` and the other new hosts must be in `tools/ci/allowed-hosts.txt`
  on `main` first, or the pull request check fails. `network.hosts` in
  `plugin.json` should list `openrouter.ai`. It is a declaration and blocks
  nothing. Both files belong to upstream, so ADR 0001 needs an exception for these lines.
- CI lints and type-checks only the banana scripts. Adding this folder is a change
  to the workflow file, which also belongs to upstream.

## Consequences

- The skill works in the plugin. The ACR package and `install.sh` do not include
  it: ACR renames the banana folder that this skill imports from, and
  `install.sh` copies only the banana skill.
- Banana's cost ledger, presets and portfolio mode do not cover these calls. Each
  picture has a receipt file instead.
- Prices are stored with a check date. `render.py --check-prices` compares them
  with OpenRouter for free.
