# Multi-Agent Project Template

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A GitHub template that bootstraps a **multi-skill AI workflow** (Linear or GitHub Issues for PM, GitHub as the Git host) for a new project.

## Skill workflow

```
Session start
  └─▶ summarize — presents backlog, asks "what goes into the next release?"

User-facing feature
  └─▶ analyze — plans analytics events and screen views, waits for approval
        └─▶ plan — produces implementation plan, waits for approval
               └─▶ implement — TDD, opens PR/MR
                      └─▶ review + audit — parallel review (architectural + runtime)
                             └─▶ merge-pr — closes issues, adds a CHANGELOG line, regenerates docs, merges PR/MR

Release (whenever you choose)
  └─▶ prepare-release — selects merged changes, drafts release notes, bumps the version, tags, publishes
```

## Quick start

**Requires:** `git` and `python3` (3.11+ for onboarding's `check`/`apply`/`mark`), plus an authenticated `gh` if you use GitHub. Without `python3` the gate denies every tool call, and `/onboard` cannot fix that.

1. Click **Use this template** on GitHub, then clone your new repo.
2. **Claude Code** — open from the repo root, then run `/onboard`.
   **Other agents (Codex, Cursor, OpenCode, …)** — say: "Read `skills/configure/onboard/SKILL.md` and execute it."

> **Launch from the repo root.** Claude Code reads the project `.claude/settings.json` only from the directory it starts in. Started from a subdirectory, the gate hooks do not load and the gate does not run.

> **Other agents:** skill invocation is explained in `AGENTS.md` → "Skill invocation". A step-by-step walkthrough (including what to do when the sandbox blocks a command) is in `docs/workflows/CODEX.md`.

## Onboarding

Until onboarding finishes, a gate (hooks in `.claude/settings.json`, `scripts/onboard/gate.py`) blocks writes outside a short allowlist, other skills, subagents, and most shell commands. `/onboard` runs inline and works within it.

It probes your machine, infers the stack from the repo, asks only what it cannot infer, and produces:

- `skill_router.toml` `[project]` (name, issue prefix, git host, test command, and so on), `[providers].pm` (`linear` or `github`) and `[tools]` (the analytics, logging and feature-flag tools: a tool name or `none` each)
- `docs/TECH_STACK.md`, `docs/CODE_STYLE.md`, `docs/CONSTRAINTS.md`
- `docs/ARCHITECTURE.md`, the Common Commands in `AGENTS.md`, and the model tier mapping in `docs/MODEL_TIERS.md`
- in a project created from this template, a `README.md` of its own in place of this one
- optionally a gitignored `CLAUDE.local.md` with per-machine settings

`onboard.py apply` then fills the `[project]` values into the template placeholders in tracked files (except `scripts/onboard/`, `docs/knowledge/` and `docs/CHANGELOG.md`; re-running is safe), reconciles `.mcp.json` with your PM tool, deletes `LICENSE` if `keep_licence = false`, and removes the `.yab-template` sentinel. The template ships an empty `docs/CHANGELOG.md`, so your project's history starts clean. `onboard.py check` reports what is left; `onboard.py mark` refuses until it is clean.

### Steps you do yourself

If `origin` still points at this template, `/onboard` asks where the project's repository should live. It can create a new GitHub repo for you with `gh`, use a URL you give it, or drop `origin` for now.

The gate blocks these for the agent, so `/onboard` prints a ready-to-paste command and waits for "done":

- **`gh` not logged in:** `gh auth login`, if you want `/onboard` to create the repo.
- **Untracked files with placeholders:** `git add` them (staging is enough, no commit needed).
- **No git repo yet:** `git init` and make a first commit.
- **Maintaining a YAB fork:** `onboard.py mark --force`, from an interactive terminal.

### The onboarded marker

`mark` writes `yab/onboarded` inside the clone's git common dir (`git rev-parse --git-common-dir`). It is per clone and never committed, so each collaborator runs `/onboard` once; in an already-configured repo it only gives a short orientation and marks. Worktrees of one clone share it. Once present, the gate steps aside.

After onboarding, commit and push the result before collaborators clone; otherwise their `/onboard` runs the full configuration again. Then start with `/summarize`.

## What's included

- `skills/`: `configure` (onboard, calibrate, style, skill-creator, migrate-provider), `design` (brief, analyze, plan, research, experiment), `build` (implement), `verify` (review, audit, draft-scenarios), `manage` (summarize, merge-pr, prepare-release, sync-yab, propose-yab, debrief, note, checkup)
- `.claude/commands/`: one slash-command stub per skill
- `styles/`: DETAILED, CONCISE, SCHEMATIC communication styles
- `scripts/onboard/`: onboarding helper, gate hooks and tests
- `AGENTS.md` / `CLAUDE.md`: orchestrator instructions, session start, workflow
- `docs/`: spec, architecture, tech stack, code style, constraints, backlog, changelog, versioning, model tiers

## Notes

- **`skills/` is committed** — skills are part of the project workflow; command stubs live in `.claude/commands/`.
- **No external PM tool required** — choose `github` as `[providers].pm` during `/onboard` to use GitHub Issues. It uses the `gh` CLI (`gh auth login`); no MCP.
- **PM tool auth is per-developer** — when using an external PM tool with an MCP server (e.g. Linear), each team member authenticates independently. No secrets are stored in the repo.
- **`CLAUDE.local.md` is gitignored** — put machine-specific paths and personal notes there.
- **Tool-agnostic by design** — skills describe what to do per PM tool (Linear or GitHub Issues, set by `[providers].pm`); the Git host is GitHub.
- **Model-agnostic by design** — skills declare `effort` and `reasoning` tiers instead of model names. The `calibrate` skill maps your available models to those tiers once, and the active mapping lives in `docs/MODEL_TIERS.md`.
- **Communication styles** — the `style` skill switches between DETAILED (full prose), CONCISE (lecture-note shorthand), and SCHEMATIC (TeX-like notation). Active style persists across sessions via `CLAUDE.local.md`.
- **How this template is developed** — YAB is developed in a separate private dev project, which holds its backlog, history and notes. Use this repository's Issues for feedback as an adopter.
