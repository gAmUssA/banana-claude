# Install with ACR

[ACR](https://context.supply) installs agent skills into a project and pins the exact version in a lockfile. Use it to add this fork's `banana` skill to Claude Code or Codex on macOS or Linux.

ACR installs the skill, its references and its scripts. It does not install the Claude Code plugin's MCP server, key storage or review agents. For those, use the plugin. Do not install both for the same project, because the skill would then appear twice.

## Set up

You need Git and Python 3.11 or newer.

1. Install ACR.

   ```bash
   brew install jbaruch/agentic-context-registry/acr
   ```

   Without Homebrew: `go install github.com/jbaruch/agentic-context-registry/cmd/acr@latest`.

2. In your project, a Git repository, choose the agents.

   ```bash
   acr init --agent claude-code --agent codex --freshness outdated
   ```

   `outdated` only reports updates. ACR's default, `install`, applies them when a session starts. If the project already has an `agents.yaml`, skip this step.

3. Install the current `main` of this fork.

   ```bash
   sha=$(git ls-remote https://github.com/gAmUssA/banana-claude.git refs/heads/main | cut -f1)
   acr install "github:gamussa/banana-claude@$sha"
   ```

   The commit is needed because this fork has no releases yet. ACR runs no security review, so read the code at that commit first.

4. Check the result, then start a new agent session.

   ```bash
   acr check
   ```

   The skill is installed as `acr__gamussa__banana-claude__banana`.

5. For paid image calls, set `GEMINI_API_KEY` in the environment that starts the agent. Load it from a secret manager. Never put it in `agents.yaml`, a prompt or a command.

Commit `agents.yaml`, `.agents/.gitignore` and `.agents/registry.lock`. Teammates then run `acr realize` to get the same commit.

## Paid calls

Without the MCP server, the skill runs its Python scripts. Each script first prints a plan and a price, and sends nothing. The agent must ask you before it runs the paid command. Claude Code's forced prompt for the plugin's paid tools does not cover these scripts, so do not allow `python3` commands without a prompt.

## Update

A commit stays pinned, so `acr update` does not move it. Repeat step 3 to install the newest commit.

## Remove

```bash
acr uninstall github:gamussa/banana-claude
```

## Problems

- **Requested GitHub resource was not found**: the source has no commit after `@`. Use the command in step 3.
- **`doctor.py` reports a failed layout, manifest or MCP check**: expected, because it only knows the plugin and `install.sh` layouts. The Python, catalog, key and output checks still apply.
