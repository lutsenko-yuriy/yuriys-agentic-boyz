# Conflict protocol

For each entry of `conflicts` from `merge`, in the listed order. One conflict at a time: show it, resolve it, then move to the next. Never batch the questions.

Show: the path, the `kind`, and in one or two lines what changed locally and what changed upstream (read `git diff` of the file, and `git show refs/yab-sync/<tag>:<path>` for the upstream copy; the same ref with the base tag gives the base).

## Who resolves

- `ai_resolve` is `true` for the path (the project listed it in `[sync].ai_resolve`): resolve it yourself, keeping both intents where they do not exclude each other. Show the result in one or two lines, then continue. Do not ask.
- Every other conflict: ask the user, with the options below. Recommend one.

The PR/MR is the review gate in both cases; the PR body lists the paths the AI resolved.

## By kind

| `kind` | State on disk | Options |
|---|---|---|
| `overlap` | Both sides edited the same lines. The file holds `diff3` markers (`<<<<<<<` ours, `|||||||` base, `=======`, `>>>>>>>` theirs). | Keep ours, take theirs, or combine. Edit the file so no marker is left. |
| `add_add` | Both sides added the file with different content; markers as above, with an empty base. | Keep ours, take theirs, or combine. |
| `modified_deleted` | Upstream deleted a file this project edited. The file is still here. | Keep it (it becomes project-owned for this sync), or delete it. |
| `deleted_changed` | This project deleted a file upstream changed. The file is absent. | Stay deleted, or restore upstream's copy: `git show refs/yab-sync/<tag>:<path> > <path>`. |
| `binary` | A file that is not text and was edited on both sides. Ours is untouched. | Keep ours, or take upstream's with `git show refs/yab-sync/<tag>:<path> > <path>`. |

Upstream copies carry `{{PLACEHOLDER}}`s; `onboard.py apply` (SKILL step 6) fills them in, so a copy taken raw from the tag is correct.

## After each resolution

Confirm the file no longer holds a conflict marker (`grep -n '^<<<<<<<\|^>>>>>>>' <path>`). Do not stage or commit yet. When the last conflict is done, go on with step 6.
