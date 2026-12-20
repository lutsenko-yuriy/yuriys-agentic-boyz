---
name: sync-yab
effort: FOCUSED
reasoning: ARCHITECTURAL
needs_session_tools: true
output_style: CONCISE
description: Bring this project's copy of the YAB workflow (skills, docs, scripts, hooks) up to date with a YAB sync tag. 3-way merges every template-owned file against the tag recorded in `.yab-synced`, keeps local edits, applies upstream changes, stops on conflicts one at a time, then re-applies the project config and opens a PR/MR. Latest tag by default; `/sync-yab dev-sync-N` picks one.
---

@skills/shared/project-config.md

@skills/shared/git-cli-safety.md

The Git host is **{{GIT_HOST}}**. Run this skill **inline in the main session**: it is a dialog and waits for the user's answers.

Input: an optional tag (`dev-sync-N` or `vX.Y.Z`). Without one, the latest tag. Config: `skill_router.toml` `[sync]` (`skills/shared/project-config.md`, Sync). This skill never overwrites `skill_router.toml`; new keys the template gained there are reported in step 6, not applied.

`<py>` below is the Python 3.11+ interpreter named in `CLAUDE.local.md` (`## Python`), else `python3` if it is 3.11+; if neither, stop and say so. The helper prints JSON and exits 1 only when a merge leaves conflicts; any other non-zero exit is an error: show its message and stop.

This is a ticketless chore: no ticket, no CHANGELOG line.

---

## 1. Preconditions

1. If `.yab-template` exists, this is the YAB template itself: say there is nothing to sync and stop.
2. Find the default branch (`git symbolic-ref --short refs/remotes/origin/HEAD`, minus `origin/`). Run `git fetch origin`. The working tree must be clean and on the default branch, level with `origin/<default>`, or on an earlier `chore/sync-yab-<tag>` branch of this same run. Otherwise stop and say what to fix; never stash or reset the user's work.

## 2. Target tag

`<py> scripts/sync/yab_sync.py tags` lists the upstream tags, oldest first. The target is the tag the user named, else the last one. A named tag that is not listed: show the list and stop. No tags: say upstream has none and stop. Upstream unreachable: say so and stop; a local-path `upstream` works offline.

## 3. Base tag

The base is the tag this project was last synced to: `tag=` in `.yab-synced`. Without that file, follow `skills/shared/yab-base.md` (infer, then the user confirms); its result is the base, or `none`.

- Base equals target: say the project is up to date and stop.
- Base is newer than target: say so and ask the user whether to continue before going on.

## 4. Branch

```bash
git checkout -b chore/sync-yab-<tag> origin/<default>
```

If the branch already exists, ask whether to continue on it or delete it first. The working tree must be clean here: `merge` writes into tracked files and does not check.

## 5. Merge

```bash
<py> scripts/sync/yab_sync.py merge --base <base> --target <tag>
```

Show a short summary from the JSON: counts of `updated`, `added` and `deleted` files, any `warnings` (relay each once; a moved-tag warning means upstream re-pointed the base tag), and the `conflicts`. Nothing is committed yet.

With conflicts, follow `skills/manage/sync-yab/resources/conflict-protocol.md`: one conflict at a time, in the order listed.

## 6. Re-apply and check

Only after every conflict is resolved:

1. `git add -A`. `onboard.py apply` refuses untracked files, and the merge may have added some.
2. `<py> scripts/onboard/onboard.py apply`, then `<py> scripts/onboard/onboard.py check`. A finding: show it and fix it with the user before going on.
3. Run the project's test command (`AGENTS.md`, Common Commands). A failure: show it; do not mark the tag.
4. Report `config_drift`: each key the new tag's `skill_router.toml` has that this project's lacks. Say they were not applied and ask the user whether to add them now. Do not edit the file on your own.
5. If the sync added or changed skill files, tell the user to run `/calibrate` so the model-tier mapping covers them.

## 7. Mark and commit

Record the sync, then commit:

```bash
<py> scripts/sync/yab_sync.py mark <tag>
git add -A
git commit -F <file>
git push -u origin chore/sync-yab-<tag>
```

Commit message: `chore: sync YAB to <tag>`, body listing the updated, added and deleted files and every conflict with how it was resolved. Write it to a file first (`skills/shared/git-cli-safety.md`).

## 8. PR/MR

Open a PR/MR titled `chore: sync YAB to <tag>`. The body lists the files by outcome, the conflicts and their resolutions, which paths the AI resolved itself (`ai_resolve`), `config_drift`, and the test result. Give the user the URL. Never merge it: the PR/MR is the review gate and the user merges.

## Constraints

- Never touch a file on the never-sync list; the helper already skips them.
- Never overwrite `skill_router.toml`.
- Never mark a tag with an unresolved conflict or a failing test.
- Never push to the default branch.
