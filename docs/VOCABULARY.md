# Workflow Vocabulary

Canonical terms for YAB's own workflow. Use these in skills, workflow docs, and agent instructions.
Only terms the workflow itself introduces — no stack terms, no PM terms, no project-domain terms.

## Terms

| Term | Definition |
|---|---|
| **ticket** | A unit of tracked work in the PM tool (GitHub issue, Linear issue, etc.). Avoid: *issue* when referring to a work item. |
| **brief** | The intake step that scopes a new idea into a ticket; also the ticket state before In Progress. |
| **WU (work unit)** | A shippable slice of a multi-WU ticket, each with its own branch and PR. Full form: *work unit*. |
| **review round** | The iterative loop in `FEATURE.md` step 10 where `/review`, `/audit`, coverage, and user sign-off are collected. Avoid: *review loop*. |
| **tracking repo** | In a two-repo session: the repo where the session runs (CHANGELOG, BACKLOG, notes). |
| **code repo** | In a two-repo session: the repo where production code and its tests live. |
| **tracking PR** | The PR in the tracking repo (CHANGELOG line, knowledge-base entry) that accompanies a code PR. |

## Avoid → use

| Avoid | Use instead |
|---|---|
| review loop | review round |
| issue (as work item) | ticket |
| work unit (spelled out) | WU (abbreviation); *work unit* only on first mention |
