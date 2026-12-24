---
name: onboard
effort: FOCUSED
reasoning: ARCHITECTURAL
output_style: CONCISE
description: First-session onboarding. Probes the machine, collects project config into skill_router.toml, fills docs/TECH_STACK.md, docs/CODE_STYLE.md and docs/CONSTRAINTS.md by inferring the stack from the repo and confirming with the user, sets the model tier mapping, then runs the onboarding check and marks the clone onboarded. In an already-configured project it gives a one-screen orientation instead. Runs inline (no subagents) because the onboarding gate denies them.
---

This skill runs **inline in the main session**. While the clone is not onboarded the gate denies subagents, other skills, shell commands outside the allowlist and alterations outside the list below, so follow this file exactly and do not try to route around the gate.

<!-- onboard:tools Read, Glob, Grep, Edit, Write, Bash, AskUserQuestion, ToolSearch, TodoWrite -->

Ask one question at a time with `AskUserQuestion`. Respect the active communication style from `CLAUDE.local.md`.

## What this skill may change

Only these files. Everything else is filled by `onboard.py apply`.

<!-- onboard:writes -->
- `skill_router.toml`
- `docs/TECH_STACK.md`
- `docs/CODE_STYLE.md`
- `docs/CONSTRAINTS.md`
- `docs/PRODUCT_SPEC.md`
- `docs/GLOSSARY.md`
- `docs/ARCHITECTURE.md`
- `AGENTS.md`
- `docs/MODEL_TIERS.md`
- `CLAUDE.local.md`
- `README.md`
<!-- /onboard:writes -->

## Commands

Only these commands are allowed while gated. Use exactly these forms, with no other flags. The human-only commands are in step 2.

`probe` and `remote` work on any Python 3. `check`, `apply` and `mark` need Python 3.11+: use an interpreter named in the probe's `pythons_with_tomllib` (a versioned name such as `python3.12`, or plain `python3`), or the absolute path `CLAUDE.local.md` gives. Below, `python3.12` stands for that interpreter.

```bash
python3 scripts/onboard/onboard.py probe
python3.12 scripts/onboard/onboard.py check
python3.12 scripts/onboard/onboard.py apply
python3.12 scripts/onboard/onboard.py mark
python3 scripts/onboard/onboard.py remote --new NAME
python3 scripts/onboard/onboard.py remote --new NAME --public
python3 scripts/onboard/onboard.py remote --url URL
python3 scripts/onboard/onboard.py remote --none
```

`remote` is for step A only and works only while origin is YAB or missing; NAME is `repo` or `owner/repo`.

Read-only inspection (`ls`, `cat`, `git log`, `git ls-files`, `grep`) is fine. `flutter --version`, builds and installs are not: infer the stack from manifests instead.

## Steps

### 1. Probe the machine

Run `probe` with plain `python3`. Note `pythons_with_tomllib` (if empty, stop and ask the user to install Python 3.11+), which toolchains exist, `gh_authenticated`, `ollama_models`, and which `env_vars_set` names exist (names only; never ask the user to paste a secret).

### 2. Detect the mode

Claude must be launched from the repo root: project hooks are read only from the launch directory, so a session started in a subdirectory is not gated.

Run `check` (exit 1 is normal here; read its JSON). State table:

| `.yab-template` | origin | Answer | `check` says | Do |
|---|---|---|---|---|
| absent | any | | no sentinel error | Configured (no errors, no placeholders): orientation (step 9), `mark`, stop. Otherwise step 3. |
| present | YAB | maintaining YAB | `template_mode` true, `ok` true | Orientation (step 9), then `mark` (it works in template mode); stop. |
| present | YAB | new project from the template | `template_mode` true | Step A below. Re-run `check`: `template_mode` is now false with the sentinel error below. Continue at step 3; `apply` clears the sentinel. |
| present | not YAB, or none | | `template_mode` false, error ".yab-template present but origin is not ..." | Treat as an adopter: continue at step 3; `apply` clears the sentinel. If the user says this is a YAB fork for maintenance, Human step B, then stop. |

When `template_mode` is true, ask: "(a) maintaining YAB itself, or (b) a fresh project created from the template?"

For each human step, first get the absolute repo root with `git rev-parse --show-toplevel` and the interpreter from probe's `pythons_with_tomllib`, and print the command as one ready-to-paste line with both filled in (a new terminal window opens in the home directory, not the repo).

Step A (new project): ask one question: "Where should this project's repository live?" with these options: "New private GitHub repo `<repo directory name>`" (first, marked recommended; offer it and the public variant only when probe's `gh_authenticated` is true), "New public GitHub repo", "An existing repository URL" (then ask for the URL), "No remote for now". Run the matching `remote` command yourself (`--new <name>` (plus `--public`), `--url <url>` or `--none`); picking an option is the user's consent. If `remote` fails, show its message and ask the question again; pass `--url` only a URL the user typed. Then re-run check. With no origin, GitHub Issues as the PM tool cannot work until the user connects an origin later. If the user wants a new repo but `gh_authenticated` is not true, use Human step A, then re-run probe and offer the question again.
Human step A (gh not logged in): ask the user to open a separate terminal window and paste `cd <absolute repo root> && gh auth login`, then say "done"; re-run check afterwards. The gate blocks it for you.
Human step C (untracked files with placeholders): when check or apply reports untracked files with placeholders, ask the user to open a separate terminal window and paste `cd <absolute repo root> && git add <the files it listed>`, then say "done"; staging is enough, no commit is needed. Re-run check (and apply) afterwards. The gate blocks it for you.
Human step B (YAB fork for maintenance): ask the user to open a separate terminal window and paste `cd <absolute repo root> && <interpreter> scripts/onboard/onboard.py mark --force` (it needs an interactive terminal), then say "done". Then verify the marker (below) and stop: do not run check or apply again, and do not go on to later steps.

To verify the marker after step B, run `git rev-parse --git-common-dir`, then `ls <git-common-dir>/yab/onboarded` with that output in place of the placeholder. If it is missing, ask the user to repeat step B.

Never run `git remote` yourself (use `remote`), touch the template sentinel yourself, or force the marker; do not use a `!` prefix for these (it may not be a terminal and may still pass through the gate).

### 3. Project brief (optional)

Ask the user whether they have a project brief to supply (requirements, MVP scope, features, stack choices, constraints, architecture overview, glossary terms, open questions). If the user has already shared one in this session, treat it as the reply and skip the question.

If no brief is supplied, skip to step 4.

If a brief is supplied, work through the following sub-steps in order.

**Publication check.** Scan the brief for items that may be private or proprietary: competitor analysis, pricing strategy, unreleased roadmap, personal data. Present what you flagged and ask the user to confirm what to exclude. Do not include excluded items in any file you write.

The brief is the primary source for all subsequent steps: step 4 (project config), step 6 (constraints), and step 7 (architecture). Each of those steps draws on it first and asks manually only for what the brief does not cover.

**Write `docs/PRODUCT_SPEC.md`** using the brief. Map features and requirements to the template's Overview and Features sections. Mark each unresolved choice as `<!-- open: <question> -->`. Show the proposed content and wait for approval before writing.

**Write `docs/GLOSSARY.md`** using the brief. Extract every domain term the brief introduces; propose a definition and optional code symbol for each; organise by domain area. Show the proposed table(s) and wait for approval before writing.

Follow `@skills/configure/onboard/resources/artifact-guide.md` for inference and what a filled doc looks like.

**Initial backlog proposal.** Run `gh issue list` to see open tickets. For each distinct feature or requirement in the brief, check whether an existing ticket already covers it. Build a list of proposed new tickets for uncovered gaps (title + one-sentence description), noting related existing tickets where relevant. Present the list and ask for approval; remember it for step 10.

### 4. Collect project config

Read `README.md` (unless it is still the YAB template README, titled "Multi-Agent Project Template": then do not infer the name or description from it, ask the user), the manifests and `git log --oneline -20` first and propose answers; if a brief was provided in step 3, draw on it too — it may specify the name, description, architecture summary, and domain context. Ask only what neither the repo nor the brief covers. Then Edit `skill_router.toml`:

- `[providers].pm`: exactly `"linear"` or `"github"` (GitHub Issues). It is mandatory and the only record of the PM tool. If the choice is Linear, check the Linear MCP is authenticated (ask the user to run `/mcp` if the read tools are unavailable) and look up the team and project with `mcp__linear__list_teams` and `mcp__linear__list_projects`.
- `[tools]`: ask three questions, one at a time: which tool the project uses for analytics, for logging, and for feature flags (kill-switches or remote config). Propose answers inferred from the manifests and dependencies first (e.g. a Firebase, PostHog, Sentry or Statsig SDK). Each answer is a tool name or `none`, and one tool may cover several roles. `none` is a real answer that skills act on: record it, never leave one of these keys empty, and generate no code or SDK setup for any of them.

<!-- onboard:tool-keys analytics logging feature_flags -->

- `[release]`: how `/prepare-release` publishes (`skills/shared/project-config.md`, Release). Ask after `[tools]`, one question at a time, proposing answers from the CI config (e.g. a release workflow under `.github/workflows/`) and the code first:
  - `job`: "Which single command starts your release job once the `vX.Y.Z` tag is pushed?" (a GitHub Actions workflow dispatch, a GitLab pipeline run, and so on; examples are in project-config.md). `{version}` and `{tag}` are substituted at release time. `none` when releases are published by hand or a tag push already triggers CI.
  - `version_gates`: "Where does the project record the minimum app version each feature flag needs?", as a file and symbol, e.g. `lib/config/flags.dart (Flags.releaseVersions)`, or `none`. When `[tools].feature_flags` is `none`, record `none` for `version_gates` without asking.

  Record `none` rather than leaving a key empty, as for `[tools]`.

<!-- onboard:release-keys job version_gates -->

- `[project]`: supply these keys. Prefix rule: letters and digits, 2-10 characters, starting with a letter, not `N/A`; default is the initials of a multi-word name, the capital letters of a CamelCase name, or the first 3 letters otherwise.

<!-- onboard:project-keys
name description architecture_summary issue_prefix git_host pm_project_url team_id project_id
available_models ai_commit_trailer ai_tool_credit test_command integration_test_dir
test_harness_file test_harness_class version_file version_field in_qa_paths keep_licence code_repo_dir
-->

Rules: every key except `code_repo_dir` (below) gets a concrete single-line value; never leave a key empty. An empty value keeps its placeholder, and some placeholders sit in files outside the list above (experiments, backlog, implement and review skills), so `check` could then never go clean. But a bare `none` is pasted verbatim by most consumers (commit trailers, PR bodies, the backlog link, project-config tables), so it is only allowed for these keys, whose consumers read it naturally (the team and project ids have no consumer outside the router, which uses the project id only for Linear):

<!-- onboard:none-ok
team_id project_id
-->

Every other key needs a real value:

<!-- onboard:real-value
name description architecture_summary issue_prefix git_host pm_project_url available_models
ai_commit_trailer ai_tool_credit test_command integration_test_dir test_harness_file test_harness_class
version_file version_field in_qa_paths
-->

One key stays empty unless the project is a tracking repo whose code lives in a sibling clone (`skills/shared/project-config.md`, "Repositories"); then it is that clone's path relative to this repo:

<!-- onboard:empty-ok
code_repo_dir
-->

Proposed defaults: `ai_commit_trailer` is the current agent's trailer line (for Claude, its `Co-Authored-By:` line from the session); `ai_tool_credit` is the matching credit line (for Claude Code, the "Generated with Claude Code" line with its link); `git_host` is the host of `origin` (with no origin, ask for `git_host` and `pm_project_url` instead of proposing them); `pm_project_url` is the Linear project URL, or the repo's `/issues` URL for GitHub Issues. For `integration_test_dir`, `test_harness_file`, `test_harness_class`, `version_file`, `version_field` and `in_qa_paths`, use what the repo really has; when it has none, use a phrase that reads correctly in the table, e.g. `none (no integration test harness)` or `none (no version file)`. `project_id` is a real id when `pm` is `"linear"`, else `none`; `available_models` is a comma-separated list and is what step 8 maps; `keep_licence` is `true` or `false` and `false` makes `apply` drop `LICENSE`.

### 5. Apply

Run `apply`. It substitutes the `[project]` values everywhere (and `EXPERIMENT_TOOL`, the experiment line in `docs/experiments/README.md`, from `[tools].feature_flags`, or from a legacy `[project].experiment_tool` only when there is no `[tools]` table), reconciles `.mcp.json` with `pm` and clears the template sentinel. Report its `changed`, `unresolved` and `warnings`. Re-running is safe.

`apply` supplies every placeholder that has a `[project]` key. The one placeholder it never supplies is `CODE_STYLE` in `AGENTS.md`, which step 7 handles. If `unresolved` lists anything else, correct the value in `skill_router.toml` and re-run `apply`; values for `skills/shared/project-config.md` (test, version, QA fields) come from there too, so that file needs no hand edit.

### 6. The three artifacts

Follow `@skills/configure/onboard/resources/artifact-guide.md` for inference and for what a filled artifact looks like. For each of the three, show the user the proposed content and get a yes or corrections before writing:

- Write `docs/TECH_STACK.md`
- Write `docs/CODE_STYLE.md`
- Write `docs/CONSTRAINTS.md` — ask the four constraint questions; if a brief was provided in step 3 and covers any of these areas, propose answers from it and ask manually only for the remainder. Do not invent answers.

In all three, strip the `<!-- yab:template -->` marker line, every `<...>` token and the template's guidance comments. Every language in the TECH_STACK Languages table needs a Base standard entry in CODE_STYLE, with the language spelled identically (exact, case-sensitive). If no enforcer is configured for a language, say so instead of inventing one.

### 7. Architecture and agent docs

- Edit `docs/ARCHITECTURE.md`: the real directory tree, layers and dependencies, taken from the repo, go in place of the guidance comments. If a brief was provided in step 3 and describes the architecture, use it to supplement the repo-inferred structure. Keep it short and factual.
- If `README.md` is still the YAB template README (titled "Multi-Agent Project Template"), Write `README.md` for the project instead (`check` fails until you do): the name and description from `[project]`; "Running it" and "Testing" with the commands from TECH_STACK's Tooling section; a short "Architecture" paragraph pointing to `docs/ARCHITECTURE.md`; and "Working on this project with Claude Code": launch Claude Code from the repo root, run `/onboard` once per clone (a gate blocks most work until then), start with `/summarize`, and the issue tracker (`pm_project_url`). Keep the template's licence badge only if `keep_licence` is true. Any other README is the project's own: leave it.
- Edit `AGENTS.md`: the Common Commands (`<test command>`, `<lint command>`, `<build command>`, `<install command>`) come from TECH_STACK's Tooling section, and a one-line summary of the Base standard takes the place of the `CODE_STYLE` placeholder line under "Code style".

### 8. Model tiers

`/calibrate` is blocked while gated, so do its work here. Read `skills/configure/calibrate/SKILL.md` and execute its steps 1 to 5 inline against `available_models`: skip 5a (command stubs live outside the writable list) and 6. Edit `docs/MODEL_TIERS.md` only. Do not run any shell command or fetch anything from calibrate (its LM Studio model-id lookup is denied while gated): ask the user for the model ids. Tell the user to run `/calibrate` later if they want the command stubs re-routed to the chosen models.

### 9. Per-machine settings (optional)

If the probe found tools the user will need (an interpreter path, a Flutter binary, an active communication style), offer to Write `CLAUDE.local.md` (gitignored; never put secrets in it). Skip if nothing applies.

### 10. Check, mark, orient

Run `check`. If `ok` is false, fix every error it lists (for untracked files with placeholders, Human step C in step 2) (and re-run `apply` if the config changed) until it is clean; surface warnings. If `docs/PRODUCT_SPEC.md` or `docs/GLOSSARY.md` were written from a brief in step 3, verify they accurately reflect the supplied brief — compare key requirements, features, and terms — before accepting the check result. Then run `mark`: it refuses unless `check` is clean, and forcing the marker is for the human only.

After `mark` succeeds, if a backlog proposal was approved in step 3, file each approved ticket in the PM tool now that the gate is lifted.

Then give the one-screen orientation per `@skills/configure/onboard/resources/orientation.md`, offer one optional Q&A turn, and hand off: the next step is the `summarize` skill (`/summarize`). Remind the user to commit and push the onboarding result before collaborators clone. In the already-configured path of step 2 the orientation is all there is.
