# Light-tier dimensions

Due the 1st of every calendar month, tracked as "not yet done this month" — see [ADR-0001](../../../../docs/knowledge/decisions/ADR-0001-two-tier-periodic-code-quality-checkup.md). Walk these five in order, then print the YAB status line below.

## 1. Unused functionality

Run any dead-code/lint tooling this project has; otherwise grep for exports, handlers, or event classes with no remaining caller. Cross-check any analytics-event catalogue for events defined but never fired, and feature-flag-gated entry points shipped but seemingly unused. As product owner, question features that may not earn their keep.

*Grounding: product-analytics "kill condition" practice — doesn't retroactively help shipped features but surfaces retirement candidates ([Userpilot](https://userpilot.com/blog/product-feature-analysis/)).*

## 2. Scenario quality

Review the project's integration/end-to-end test suite: do scenarios still map to current `docs/PRODUCT_SPEC.md` flows? Any skipped/commented/`TODO` scenarios, redundant overlap, or assertions that assert nothing meaningful?

*Grounding: internal heuristic tied to `/draft-scenarios` conventions — no strong external precedent, noted as such.*

## 3. Glossary/naming drift

Two checks, run both:

**Project glossary (`docs/GLOSSARY.md`):** if it exists and has terms, diff its terms and known aliases against current code identifiers and UI strings; flag code terms absent from the glossary and aliases that crept back in. Skip if the project has no glossary or the glossary is empty.

**Workflow vocabulary (`docs/VOCABULARY.md`):** if it exists, read its "Avoid → use" table and grep `docs/workflows/`, `skills/`, and `AGENTS.md` for any term in the Avoid column; flag each hit with its file and line. Skip if the file is absent.

*Grounding: DDD ubiquitous-language drift is expected as implementation solidifies — the glossary needs periodic review, not a one-time write ([Fowler: Ubiquitous Language](https://martinfowler.com/bliki/UbiquitousLanguage.html)).*

## 4. Doc-reality drift

Sampled read of the project's key docs (architecture, product spec, feature-flag catalogue, CI pipeline docs — whichever of these the project maintains) against current code: do described flags, events, layers, and pipeline mechanics still exist and match? Sampled, not exhaustive — mechanical staleness detection is out of scope.

*Grounding: docs-as-code staleness detection normally assumes CI/mechanical enforcement, which doesn't fit a small-team monthly cadence ([Docsie](https://www.docsie.io/blog/glossary/documentation-drift/)).*

## 5. Feature-flag lifecycle

Read `[tools].feature_flags` in `skill_router.toml`; how to read it is defined once in `skills/shared/project-config.md` (Tools):

- **`none`:** skip this dimension and state the recorded choice (no feature-flag tool).
- **Otherwise:** audit the project's feature flags/kill-switches (in the named tool, if one is recorded). For each one: still needed? how old? assign or verify a review-by date; flag stale kill-switches for removal. Skip this dimension if the project has no feature-flag mechanism.

*Grounding: feature-flag audit practice — an explicit per-flag expiration/review-by date, because stale flags compound ([Statsig](https://www.statsig.com/perspectives/tips-for-unused-feature-flag-clean-up) · [FlagShark](https://flagshark.com/blog/feature-flag-lifecycle-creation-cleanup-5-stages/)).*

## YAB status line

After the five dimensions, print one line from `<py> scripts/sync/yab_sync.py status` (`<py>` is the Python 3.11+ interpreter from `CLAUDE.local.md`; the helper exits 2 on an older one). It is a status line, not a dimension: no findings, no ledger row, no write-up block. When it reports the project behind, add "run `/sync-yab`". Print nothing if the helper prints nothing (the template itself); an unreachable upstream is just that line, not a failure.
