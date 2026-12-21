# Versioning

<!-- Describe your versioning strategy. Example below — adapt to your project. -->

This project follows [Semantic Versioning](https://semver.org/): `MAJOR.MINOR.PATCH`.

**Major** — breaking changes (incompatible data formats, dropped platform support).
**Minor** — new features added in a backwards-compatible manner.
**Patch** — backwards-compatible bug fixes.

The next version is proposed by `/prepare-release` and confirmed by the user; no other step changes the version.

## Release flow

Merging and releasing are separate steps.

- **Merge:** `/merge-pr` appends one line per merged PR/MR under the single `## [Unreleased]` heading at the top of `docs/CHANGELOG.md`. It never writes a numbered heading or bumps the version file. Line grammar and tags: `skills/manage/merge-pr/resources/changelog-tags.md`; `python3 scripts/changelog/changelog.py lint docs/CHANGELOG.md` checks it, in CI too.
- **Format marker:** the lint applies only to a CHANGELOG that contains the line `<!-- changelog-format: yab-1 -->` (above the first `---`, where `/onboard` keeps it for new projects; a marker below it does not count, and a second marker is a finding). Without it, `lint` prints a one-line notice and passes, so a CHANGELOG that predates this format keeps CI green; `/merge-pr` and `/prepare-release` relay the notice. To opt in, rewrite the `[Unreleased]` lines in the grammar and add the marker; released sections stay as they are.
- **Semver mark:** every `[user]`/`[app]` line ends with `MAJOR`, `MINOR` or `PATCH`, the step that change needs on its own (rules above). `/merge-pr` proposes it and the user confirms it.
- **Flags:** when the project records a feature-flag tool (`skill_router.toml` `[tools].feature_flags` is not `none`), a line also names the flags that switch its feature on and off.
- **Release:** `/prepare-release` selects the `[user]`/`[app]` lines to release, proposes the next version from the highest mark among them (MAJOR > MINOR > PATCH), moves them with the other `[Unreleased]` lines under a new `## [X.Y.Z] — YYYY-MM-DD` heading with its release notes, bumps the version file, tags `vX.Y.Z`, starts the release job if one is recorded and switches the selected flags on. Deselected lines stay in `[Unreleased]` for the next release. The release notes are committed under the heading as `### Release notes`, so a release job reads them from the tagged commit with `python3 scripts/changelog/changelog.py notes docs/CHANGELOG.md X.Y.Z`. The release job and the gate location are recorded in `skill_router.toml` `[release]` (`skills/shared/project-config.md`, Release). On a protected default branch the release commit goes through a `release/vX.Y.Z` PR/MR that the user merges; the tag is then put on the merged commit.
- **Version gate:** the minimum app version at which a feature flag can take effect, kept in the project's own record. `/prepare-release` adds one for each selected flagged feature, so a flag switched on in the flag tool has no effect on older builds that don't contain the feature.

## CI/CD

<!-- Describe your CI/CD pipeline here. -->
