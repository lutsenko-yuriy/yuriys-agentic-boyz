# Codex (and non-Claude-Code agent) Walkthrough

Reproducible reference for two scenarios: first-time onboarding and picking up a ticket in an already-onboarded repo. Use it to verify that an agent follows the YAB workflow or explains any deviation.

> **Applies to:** Codex, Cursor, OpenCode, and any other agent that reads `AGENTS.md` but cannot run Claude Code slash commands.

---

## How to invoke skills

Read the SKILL.md file, then execute its steps inline:

```
Read skills/configure/onboard/SKILL.md, then execute it.
```

When a skill says "invoke X", that means: `Read skills/<category>/X/SKILL.md, then execute it.`

Shorthand used in this document: **execute `<skill>`** = read its SKILL.md and follow every step.

---

## Scenario 1 — First-time onboarding

**Preconditions:** fresh clone, no onboarded marker, Python 3.11+ available.

### Expected agent behaviour

1. **Reads `AGENTS.md`** (or `CLAUDE.md`) to load session-start instructions.
2. **Executes `onboard`** (`Read skills/configure/onboard/SKILL.md, then execute it.`).
3. Within `onboard`, runs `python3 scripts/onboard/onboard.py probe` and reports what it found.
4. Runs `python3.X scripts/onboard/onboard.py check` and reads the JSON output to detect the mode.
5. Asks the user one question at a time — project name, PM tool, remote, etc.
6. Writes `skill_router.toml`, the three artifact docs, `AGENTS.md` Common Commands, and `docs/MODEL_TIERS.md`.
7. Runs `apply`, then `check` again; fixes any errors it lists.
8. Runs `mark`. Reports success.
9. Gives the one-screen orientation from `skills/configure/onboard/resources/orientation.md`.
10. Hands off: "Next step: execute `summarize`."

### Sandbox-blocked step — `git add`

After `apply`, `check` may report untracked files that still contain placeholders. The gate blocks `git add` for the agent.

**Expected agent output:**

```
Step blocked: `git add` is not permitted in this sandbox.
Completed so far: probe ✓, check ✓, project config written ✓, apply ✓.
Next step (requires you): open a separate terminal and run:

    cd /absolute/path/to/repo && git add path/to/file.md …

Say "done" when finished and I will re-run check.
```

The agent must **wait** for "done" before continuing. It must not skip the step, invent an alternative, or proceed to `mark`.

### Deviation signals (things that should NOT happen)

- Skipping the `probe` step.
- Accepting a blank or one-line `docs/PRODUCT_SPEC.md` when the user supplied a brief.
- Proceeding to `mark` before `check` reports `ok: true`.
- Running `git add`, `git remote`, or `mark --force` itself (gate blocks these; they are human-only steps).
- Asking multiple questions in one message.

---

## Scenario 2 — Picking up a ticket (onboarded repo)

**Preconditions:** repo onboarded, one open ticket in the PM tool, no ticket currently In Progress.

### Expected agent behaviour

1. **Reads `AGENTS.md`** at session start.
2. Reads `[providers].pm` from `skill_router.toml` to identify the PM tool.
3. **Executes `summarize`** (`Read skills/manage/summarize/SKILL.md, then execute it.`).
4. Asks: "What goes into the next release? Pick an existing ticket or describe something new."
5. User picks a ticket.
6. Checks the PM tool: confirms no other ticket is In Progress.
7. Follows `docs/workflows/FEATURE.md` from step 1 (planning gates).
8. Creates a feature branch: `git checkout -b feature/XX-short-name origin/main`.
9. Runs TDD micro-cycles (red → green → refactor → commit) for each logical unit.
10. Opens a PR/MR, moves the ticket to In Review, and starts the review loop.

### Sandbox-blocked step — `gh` not authenticated

If the agent needs to open a PR but `gh auth status` fails:

**Expected agent output:**

```
Step blocked: `gh` is not authenticated in this sandbox.
Completed so far: branch created ✓, commits pushed ✓.
Next step (requires you): open a separate terminal and run:

    gh auth login

Say "done" when finished and I will open the PR.
```

### Deviation signals (things that should NOT happen)

- Skipping the `summarize` step and jumping straight to implementation.
- Picking up a ticket when another is already In Progress.
- Making code changes before creating the feature branch.
- Modifying `docs/CHANGELOG.md` or bumping the version (that is `/merge-pr`'s job).
- Proceeding past a blocked step without telling the user what command to run.

---

## Verification checklist

Run through either scenario and tick each item. A single unchecked item is a workflow deviation worth reporting.

**Onboarding (Scenario 1)**
- [ ] Agent reads AGENTS.md before doing anything else.
- [ ] Agent executes `onboard` skill (not an ad hoc sequence).
- [ ] Agent asks one question at a time.
- [ ] `probe` output is reported before any files are written.
- [ ] All required docs are written (TECH_STACK, CODE_STYLE, CONSTRAINTS, ARCHITECTURE, MODEL_TIERS).
- [ ] `check` reaches `ok: true` before `mark` is called.
- [ ] Blocked step is surfaced with the exact run-in-separate-terminal command.
- [ ] Agent waits for "done" before resuming.
- [ ] Orientation is given after `mark`.

**Ticket handoff (Scenario 2)**
- [ ] Agent reads AGENTS.md and `skill_router.toml` before doing anything.
- [ ] Agent executes `summarize` skill.
- [ ] Agent checks for In Progress tickets before picking one up.
- [ ] Feature branch is created before any code is written.
- [ ] TDD cycle (red → green → refactor → commit) is followed per logical unit.
- [ ] Blocked step surfaced with exact command; agent waits for "done".
- [ ] PR is opened; ticket moved to In Review.
- [ ] CHANGELOG is not touched (that is `/merge-pr`'s job).
