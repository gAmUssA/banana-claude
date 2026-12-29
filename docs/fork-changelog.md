# Fork changelog

Releases of this fork's ACR package. Upstream changes are in the [main changelog](../CHANGELOG.md).

## 0.2.0 (2026-12-25)

Based on upstream 4.0.0.

- Not published. Upstream 4.0.0 is still under review, and the date is set at release.
- Plugin only: a new `banana-providers` skill for GPT Image, Nano Banana and FLUX through OpenRouter, with a budget that also allows unattended runs. The ACR package does not include it.
- Plugin only: the approval hook for the paid tools no longer denies unrelated shell commands that use a variable such as `$PATH`.

## 0.1.0 (2026-12-25)

Based on upstream 3.1.0.

- First ACR release: the `banana` skill, unchanged from upstream, for Claude Code and Codex on macOS and Linux.
