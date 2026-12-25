# Changelog

A record of all versioned releases. For planned work and known issues, see @docs/BACKLOG.md.

<!-- changelog-format: yab-1 -->

---

## [Unreleased]
- #75: auto-push dev-sync-N tag alongside vX.Y.Z on release (PR #75) [meta]

<!-- Format examples, indented so they are not real headings. /ship appends one line per merged PR under the
     single ## [Unreleased] heading at the top (outside this comment; created after the first --- if absent):

    ## [Unreleased]
    - #N: <summary> (PR #M) [user] MINOR flags: <flag>
    - #N: <summary> (PR #M) [meta]

     /prepare-release moves the selected lines under a new release heading:

    ## [X.Y.Z] — YYYY-MM-DD

    ### Release notes
    - <plain-language bullet>

    ### Changes
    - #N: <summary> (PR #M) [user] MINOR flags: <flag>

     Grammar: skills/manage/ship/resources/changelog-tags.md. Check: python3 scripts/changelog/changelog.py lint docs/CHANGELOG.md
-->

## [0.1.0] — 2026-12-25

### Release notes
- Onboarding now extracts the project brief into the product spec, glossary, and backlog, so new projects start with structured documentation rather than raw notes.
- New projects onboarded from the template now start with a clean CHANGELOG instead of inheriting YAB's release history.

### Changes
- #67: Extract project brief into product spec, glossary, and backlog during onboarding (PR #69) [user] MINOR
- #72: Add workflow vocabulary (VOCABULARY.md) and rename "review loop" → "review round" (PR #74) [meta]
- #73: Extend checkup dim-3 to scan for workflow vocabulary drift (PR #74) [meta]
- fix: reset CHANGELOG on fresh onboard so new projects start clean (PR #74) [app] PATCH
