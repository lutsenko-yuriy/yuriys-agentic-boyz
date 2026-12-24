---
name: propose-yab
effort: FOCUSED
reasoning: ARCHITECTURAL
needs_session_tools: true
output_style: CONCISE
description: Offer this project's improvements to the YAB workflow back to YAB. Diffs the template-owned files against the last synced YAB tag, strips project details, groups related changes into issues and, after the user approves the drafts, files them as issues in `[sync].proposal_repo` (YAB's public Issues by default). Never opens a pull request and never sends anything unapproved.
---

@skills/shared/project-config.md

@skills/shared/git-cli-safety.md

The Git host is **{{GIT_HOST}}**. Run this skill **inline in the main session**: it is a dialog and waits for the user's answers.

Input: optional free text naming the change or files to propose; without it, every template-owned file that differs from the base is considered. Config: `skill_router.toml` `[sync]` (`skills/shared/project-config.md`, Sync).

`<py>` below is the Python 3.11+ interpreter named in `CLAUDE.local.md` (`## Python`), else `python3` if it is 3.11+; if neither, stop and say so. The helper prints JSON; any non-zero exit is an error: show its message and stop.

This skill only reads the project and files issues. It never edits project files and never opens a pull request: outside contributions to YAB arrive as issues, and the maintainers decide what lands.

---

## 1. Preconditions

1. If `.yab-template` exists, this is the YAB template itself: say there is nothing to propose and stop.
2. Resolve the target repo: `[sync].proposal_repo`, else `lutsenko-yuriy/yuriys-agentic-boyz`. If the value is not an `owner/repo` slug (`^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`), say which value was rejected and stop; fix it in `skill_router.toml` first. Do this before reading any file, so a bad value never reaches `gh`.
3. `gh auth status` — if it succeeds, file issues via `gh` in step 7 as normal. If it fails, note that automatic filing is unavailable and offer a manual-filing fallback: proceed through steps 2–6 identically, then in step 7 output each approved draft as formatted text with the target repo's new-issue URL (`https://github.com/<proposal_repo>/issues/new`) so the user can paste and file in a browser.

## 2. Base tag

The base is the tag this project was last synced to: `tag=` in `.yab-synced`. Without that file, follow `skills/shared/yab-base.md` (infer, then the user confirms). With `none` there is no base to diff against: say so and stop, since every file would look like a proposal. Do not write `.yab-synced` here; only `/sync-yab` does.

## 3. Collect the changes

`<py> scripts/sync/yab_sync.py diff --base <base>` prints, for every template-owned file that differs from the base after placeholders are filled in, a unified `diff` and `project_values`: the added lines that contain one of this project's `[project]` values. Never-sync files are not listed.

If the user named a change, keep only the matching files. No differing file: say there is nothing to propose and stop.

## 4. Generalise

Follow `resources/generalise.md`: remove or flag project names, ticket IDs, stack commands and local paths. Every `project_values` line is generalised or left out; the user decides which when it is unclear. A change that only makes sense for this project (a stack-specific rule, a local convention) is left out and listed as skipped, with the reason.

## 5. Group and draft

Group related changes into one issue with a checklist: one issue per idea, not per file. Draft each issue as `resources/proposal-format.md` describes: a title, a short problem statement, the generalised change as a diff or a quoted excerpt, and a checklist of the files involved.

## 6. Approval

Show the grouping first: each issue's title and its files, then the full drafts, plus the skipped changes with their reasons. Nothing is sent until the user approves. Let the user merge, split, reword or drop issues; show the revised drafts again after any change. Approval may cover all drafts or a subset.

## 7. File the issues

For each approved draft: `gh issue create --repo <proposal_repo> --title <title> --body-file <file>` (write the body to a scratch file first; never put it on the command line). Report each issue URL. If `gh` fails, show its message and stop; do not retry with another repo or another tool.

## 8. Report

List the issues filed (with URLs), the changes skipped, and the base used. Remind the user that the maintainers triage proposals, and that nothing in this project changed.

---

## Constraints

- Nothing is sent until the user approves the drafts shown in step 6.
- File issues only; never open a pull request.
- Never edit project files, and never write `.yab-synced`.
- Never file an issue that still contains a project detail the user did not accept.
- File only to the repo in step 1.2; a `proposal_repo` that fails the slug check stops the skill.
