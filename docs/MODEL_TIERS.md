# Model Tiers

This project describes what each skill needs from a model using two axes: **Effort Tier** and **Reasoning Depth**. These are stable, provider-agnostic labels — mapped to your available models once at project setup by the `calibrate` skill.

---

## Effort Tiers

| Tier | Meaning |
|---|---|
| **THOROUGH** | Exhaustive analysis. Considers edge cases, synthesises across the whole codebase, slow is fine. |
| **FOCUSED** | Targeted work on a specific scope. Good quality, moderate speed. |
| **RAPID** | Fast pass, surface-level checks, high throughput. |

## Reasoning Depth

| Depth | Meaning |
|---|---|
| **ARCHITECTURAL** | Cross-cutting concerns, system design, long-horizon thinking. |
| **TACTICAL** | Implementation correctness, local patterns, code quality. |
| **MECHANICAL** | Formatting, linting, trivial transforms. |

---

## Skill capability map

**Keep this in sync with `skills/*/*/SKILL.md` on disk.** The table below can silently drift as skills are added, renamed, or removed — nothing enforces the match automatically. `checkup` and `calibrate` should both verify the skill list here matches the actual `skills/` tree as part of their run, and flag any mismatch for correction.

### Meta skills — operate on the session and agent layer

| Skill | Effort | Reasoning | Why |
|---|---|---|---|
| `calibrate` | THOROUGH | ARCHITECTURAL | Reasoning about model strengths requires the most capable model available |
| `onboard` | FOCUSED | ARCHITECTURAL | Infers the stack across the repo and fixes project conventions; runs inline in the session |
| `skill-creator` | FOCUSED | ARCHITECTURAL | Designs or restructures a skill into SKILL.md plus resources |
| `migrate-provider` | RAPID | TACTICAL | Switches a tool role's provider in config without touching skills |
| `style` | RAPID | MECHANICAL | Load and apply a communication style definition |

### Product skills — operate on the codebase and product

| Skill | Effort | Reasoning | Why |
|---|---|---|---|
| `plan` | THOROUGH | ARCHITECTURAL | Full codebase read, cross-file design decisions, long-horizon planning |
| `checkup` | THOROUGH | ARCHITECTURAL | Walks code-quality dimensions across the whole repo |
| `audit` | THOROUGH | TACTICAL | Exhaustive runtime, migration, and edge-case analysis |
| `review` | FOCUSED | ARCHITECTURAL | Targeted architectural review of a PR/MR diff |
| `analyze` | FOCUSED | ARCHITECTURAL | Cross-cutting analytics reasoning scoped to one feature |
| `experiment` | FOCUSED | ARCHITECTURAL | Design a product experiment: hypothesis, metrics, variant spec |
| `brief` | FOCUSED | ARCHITECTURAL | Scopes a feature into a ticket through a clarifying dialog |
| `research` | FOCUSED | ARCHITECTURAL | Weighs cited evidence into a single synthesis |
| `debrief` | FOCUSED | ARCHITECTURAL | Turns a ticket retrospective into workflow improvements |
| `implement` | FOCUSED | TACTICAL | Implement a scoped work unit correctly and completely |
| `draft-scenarios` | FOCUSED | TACTICAL | Writes red integration-test stubs from the ticket spec |
| `merge-pr` | RAPID | TACTICAL | Structured housekeeping: close issues, add a marked CHANGELOG line, update docs, merge |
| `prepare-release` | FOCUSED | TACTICAL | Release dialog: select lines, draft notes, version, tag, job and flags; runs inline in the session |
| `propose-yab` | FOCUSED | ARCHITECTURAL | Generalise local workflow changes and group them into proposal issues; runs inline in the session |
| `sync-yab` | FOCUSED | ARCHITECTURAL | Merge template-owned files against the last synced tag and resolve conflicts; runs inline in the session |
| `summarize` | RAPID | MECHANICAL | Structured PM data fetch and format |
| `note` | RAPID | MECHANICAL | Captures a quick observation into a templated note |

---

## Available models

Models available to this project (set during `/onboard`):

| Model | Access |
|---|---|
| {{AVAILABLE_MODELS}} | |

The `calibrate` skill reads this list and proposes the mapping below. Re-run `calibrate` whenever the available models change.

---

## Active mapping

_Not yet configured — invoke the `calibrate` skill to populate this section._

Once configured, the table will include a `Claude Code alias` column (`opus` / `sonnet` / `lm-studio`) used by command stubs to route each skill to the correct model.

---

## How tiers are resolved

Each skill file declares its required tier in its frontmatter:

```yaml
---
name: plan
effort: THOROUGH
reasoning: ARCHITECTURAL
description: ...
---
```

The runtime (Claude Code, Cursor, your agent harness) consults the **Active mapping** table above to select the concrete model for that invocation. If your runtime does not support automatic resolution, set the model manually per invocation based on the table.

---

## Reference: tier-to-model examples

For teams that haven't run `calibrate` yet, or want to cross-check proposals:

| Tier + Depth | Example models |
|---|---|
| THOROUGH + ARCHITECTURAL | Claude Opus, GPT-4o, Gemini 1.5 Pro, Llama 3.1 405B; LM Studio (Llama 3.1 70B+, DeepSeek R1 32B+ at Q8) |
| THOROUGH + TACTICAL | Claude Opus, GPT-4o, Gemini 1.5 Pro; LM Studio (Qwen3-Coder 30B MoE Q5+, Llama 3.1 70B+ Q4) |
| FOCUSED + ARCHITECTURAL | Claude Sonnet, GPT-4o-mini, Gemini 1.5 Flash, Mistral Large; LM Studio (Llama 3.1 8B Q8, Qwen 2.5 14B, Mistral 7B Instruct) |
| FOCUSED + TACTICAL | Claude Sonnet, GPT-4o-mini, Gemini 1.5 Flash, Mistral Large; LM Studio (Devstral Small Q4, Qwen3-Coder 8B, Mistral 7B Instruct) |
| RAPID + TACTICAL | Claude Haiku, GPT-3.5-turbo, Gemini Flash, Mistral Small; LM Studio (Phi-3 Mini, Gemma 2 9B Q4, Qwen 2.5 7B) |
| RAPID + MECHANICAL | Claude Haiku, GPT-3.5-turbo, Gemini Flash, Mistral Small; LM Studio (Phi-3 Mini, Gemma 2 2B, Qwen 2.5 3B) |

These are starting points. A strong local model may outperform a cloud model for a specific task — `calibrate` will reason about this given your actual list. For LM Studio models, list the loaded model name (visible in the LM Studio UI or via `GET http://localhost:1234/v1/models`) and include the quantisation level if known — it directly affects which tier the model fits.
