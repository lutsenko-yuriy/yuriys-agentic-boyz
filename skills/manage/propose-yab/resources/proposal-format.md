# Proposal issue format

Related changes go into one issue with a checklist. Split only when the changes could be accepted or rejected independently.

```markdown
**Title:** <imperative, specific: "Make /debrief skip the hint in template repos">

## Problem
<2-4 sentences: what goes wrong or is missing today, in generic terms>

## Proposed change
<the generalised change: a short diff or a quoted excerpt, per file>

## Files
- [ ] `<path>`: <one line on what changes>
- [ ] `<path>`: <one line on what changes>

## Notes
<optional: trade-offs, alternatives, how it was used>

_Proposed with /propose-yab against `<base tag>`._
```

## Rules

- The body is the generalised text from `resources/generalise.md`; no project details survive.
- The checklist lets the maintainers tick files off as they land. One line per file.
- The last line names the base tag, so the maintainers can see which YAB version the diff was made against.
- A back-link to the originating project or ticket is added only when the user asks for it, after the user has seen the full body; the default is none, and never for a private project.
- Keep the body short enough to read in a minute.
