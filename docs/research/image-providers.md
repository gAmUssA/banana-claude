# Using other image models in this fork

Research date: 2026-12-25. No paid or quota-consuming call was made. The OpenRouter route was built afterwards; [ADR 0003](../adr/0003-add-openrouter-as-a-separate-skill.md) describes what was decided, and it replaces the proposed design below where they differ.

## Recommendation

1. Wait for upstream 4.0.0 and sync it first. It replaces the approval code that a provider has to plug into.
2. Add other models as a separate skill, `skills/banana-providers/`, that reuses upstream's approval gate. Do not extend `banana_core.py`.
3. Start with one route, OpenRouter, and two models: FLUX 3.1 Image and GPT Image 2.6 Sunburst. One key and one request format then cover generation and edits.
4. Add direct OpenAI access only if masks are needed. Add the Codex subscription route last, as an opt-in for drafts.

## What speaker-toolkit does

Source: the [illustrations skill](https://github.com/jbaruch/speaker-toolkit/tree/fdb5d2963fda64241e38eba164790725b3acd951/skills/illustrations) at commit `fdb5d29`.

| Lane | How it works | Limits |
|---|---|---|
| Direct API | Picks a Google or OpenAI adapter from the model name prefix | One key for each vendor |
| OpenRouter | Must be selected by name; maps a model to `google/...` or `openai/...` | Fresh images only; Gemini and GPT Image only |
| Codex CLI | Runs the installed `codex` on a ChatGPT subscription; also the `auto` choice when compatible and allowed | OpenAI only; no exact model, size, mask or multiple references |

Ideas worth copying:

- One pure function picks the lane before any key is read or any request is sent.
- A failed CLI never falls back to a paid API. Only a missing CLI does, in `auto` mode.
- The result records the requested model and the served model separately.
- The model list holds ranking data (cost, speed, quality, edit stability) with a review date that expires after 30 days.

Not worth copying: its fresh-images-only rule for OpenRouter is the toolkit's own choice. The [OpenRouter API](https://openrouter.ai/docs/guides/overview/multimodal/image-generation) accepts reference images for edits.

The toolkit's README says MIT, but the repository has no license file. Reimplement the ideas, or ask the author before copying code.

## Routes compared

| | OpenRouter | Direct OpenAI | Codex CLI |
|---|---|---|---|
| Models | 70 listed, 66 accept reference images | GPT Image | One built-in model |
| Edits | Yes, limit varies by model | Yes, with masks | Yes; one reference proven by the toolkit |
| Masks | Not for GPT Image 2.6 (markup overlay instead); FLUX 3.1 lists a mask option | Yes, but the model treats a mask as guidance | No |
| Price known before the call | Exact list price for some models, estimate for others | Estimate | No price; uses the plan's quota |
| Actual cost after the call | `usage.cost` in dollars | Token counts | Not reported |
| Extra data recipient | OpenRouter and the model's provider | OpenAI | OpenAI |

The model counts come from OpenRouter's live [image model list](https://openrouter.ai/api/v1/images/models).

## Prices

US dollars for one output image. Inputs cost extra where noted.

| Model | About 1K | About 2K | 4K | References | Notes |
|---|---|---|---|---|---|
| Nano Banana 3 (upstream 4.0.0 default) | 0.0336 | 0.0504 | 0.113 | 14 | Input tokens extra |
| FLUX 3.1 Image, low | 0.01125 | 0.03 | 0.0825 | 10 | Flat price for each image |
| FLUX 3.1 Image, high | 0.0225 | 0.045 | 0.21 | 10 | Flat price for each image |
| GPT Image 2.6, medium | 0.043 | not checked | not checked | 16 | Input tokens extra |
| GPT Image 2.6, high | 0.053 | not checked | not checked | 16 | Input tokens extra |
| GPT Image 2.6, max | 0.211 | not checked | not checked | 16 | Input tokens extra |

- The FLUX prices and all reference limits come from OpenRouter's endpoint records. Nano Banana 3 prices come from upstream's 4.0.0 model catalog.
- The GPT Image prices are OpenAI's [estimates](https://developers.openai.com/api/docs/guides/image-generation) for 1024 x 1024. Sunburst and Flare share the same table and token rates: 30 dollars per million image output tokens, 8 for image input and 5 for text input. Half-price rows on the [pricing page](https://developers.openai.com/api/docs/pricing) are for Batch.
- Prices say nothing about quality. No images were compared.

## Where a provider meets the 4.0.0 code

Line numbers refer to upstream commit `e2f7903`, in `skills/banana/scripts/`.

| Place | Today | Effect on a second provider |
|---|---|---|
| `banana_core.py:46`, `:2050` | One allowed host, checked exactly | Needs its own host check |
| `banana_core.py:599`, `:2121` | One Gemini key and header | Needs its own key |
| `banana_core.py:435` | Cost limit computed from token limits in the catalog | Flat-price models have no such limits |
| `banana_core.py:4659` | Refuses any API other than Google Interactions | Needs its own request and response code |
| `paid_gate.py:78` | Approval always names the Google host | The approval must name the real recipient |
| `references/models.json` and its tests | Google sources only; every model must offer JPEG | Other vendors cannot be added without changing upstream tests |
| `tests/test_repo_contracts.py` | Fixed list of files in the banana skill | A new file there fails the tests |
| `.claude-plugin/plugin.json`, `network.hosts` | Declares the Google host only | Must also list the new host |
| `tools/ci/allowed-hosts.txt` | New hosts fail the pull request check | Add the host on `main` first |

Every one of those edits is a likely conflict in later syncs. `approval_gate.py` avoids most of them: it is generic, and takes the app, action, target, item count, maximum cost, details and inputs as arguments. From reading the code, a separate skill in the same plugin can call it unchanged through `gate_or_exit`. It must import the copy in `skills/banana/scripts/`, because the approval hook only accepts the copy it runs from. The 4.0.0 tests do not limit which skills exist.

## Proposed design

```text
skills/banana-providers/
  SKILL.md                  when to use it, and the plan, approve, run, review steps
  references/providers.json models, limits, prices, sources and check dates
  scripts/provider_lane.py  pure choice of provider and model
  scripts/openrouter.py     one request, one response, no retries
  scripts/render.py         plan, approval gate, call, save, receipt
tests/test_fork_providers.py
```

Rules to keep from upstream:

- One approval covers one paid request. By default OpenRouter retries on another provider when one fails. Send `provider.only` with a single provider and `allow_fallbacks: false`, and show that provider in the approval.
- Name every recipient in the approval. Through OpenRouter, references go to two companies. Offer `provider.zdr` or `data_collection: deny` when references are private.
- Send explicit `size` and `quality` to GPT Image. With `auto`, OpenAI chooses the cost.
- Never switch provider or model after a failure. A new choice is a new approval.
- Save the requested model, served model, provider, actual size, file hash and `usage.cost`.
- Use a separate OpenRouter key with a low credit limit. That is a hard cap outside this code.

The main open design point is the cost limit. The gate asks for a maximum and shows it as "at most", and FLUX has a flat list price to give it. For GPT Image this research found only estimates, so the approval must say "estimate" and show a deliberately higher limit, or the first version should support flat-price models only.

The separate skill also has costs: the standalone `install.sh` copies only the banana skill, so this one needs the plugin install, and it does not get upstream's cost ledger, presets, portfolio mode or hardened file publishing. A plugin-managed key would need small edits to `plugin.json` and `.mcp.json`. The first version can read `OPENROUTER_API_KEY` from the environment instead.

## Codex route

- OpenAI's [documentation](https://learn.chatgpt.com/docs/image-generation) says the built-in tool uses `gpt-image-2`, so it does not give access to 2.6.
- It uses included limits 3 to 5 times faster than similar turns without images.
- The toolkit pins Codex 0.169.1 exactly. This machine has 0.180.0, so the toolkit's adapter would refuse it unless its pinned copy is installed.

## Not verified

- Image quality, text accuracy and edit stability of any model.
- A real request to OpenRouter, OpenAI or Codex.
- The approval gate called from a second skill. The code was read, not run that way.
- Whether `allow_fallbacks: false` also stops a repeat attempt at the same provider.
- Black Forest Labs' direct prices. Its documentation page did not include the numbers in the copy that was read.
- The final form of upstream 4.0.0, which is still under review.

## Next steps

1. Decide whether sending images through OpenRouter is acceptable.
2. After the 4.0.0 sync, build the offline part: lane choice, plan, approval and tests with recorded responses.
3. Approve a small paid test: the same four briefs on Nano Banana 3, FLUX 3.1 high and GPT Image 2.6 Sunburst high, all at about 1K. That is 12 images and roughly 0.45 dollars before input tokens.
4. Keep only the models that win at something in that test.
