# Artifact guide

How `/onboard` populates the project docs from a brief and from the repo. Read-only reference.

## Inferring the stack

Read manifests and config; never run a toolchain to ask its version. Cite the source file in the Version column.

| Evidence (read it) | Tells you |
|---|---|
| `pubspec.yaml` (`environment:`, `dependencies:`) | Dart, Flutter, libraries |
| `package.json` (`engines`, `dependencies`), `tsconfig.json` | Node, TypeScript, libraries |
| `build.gradle.kts`, `build.gradle`, `settings.gradle*`, `gradle/wrapper/gradle-wrapper.properties` | Kotlin or Java, JVM target, Gradle version, libraries |
| `pyproject.toml`, `requirements*.txt`, `.python-version` | Python, version, libraries |
| `Cargo.toml`, `go.mod`, `Gemfile` | Rust, Go, Ruby |
| `scripts/`, `.claude/hooks/` | Python and Shell used for tooling; list them as languages too |
| `android/`, `ios/`, `macos/`, `web/` directories, `AndroidManifest.xml` | Target platforms |
| `.github/workflows/*.yml` | CI service, test and build commands |
| `Makefile`, `package.json` scripts, README "Common commands" | Test, lint, build and install commands |

List every language that has source in the repo, including tooling languages such as Python or Shell under `scripts/`. Show the inferred table to the user and ask for corrections before writing.

## Style guides and enforcers

Name the published guide for each language with a link. List an enforcer (formatter, linter) only when its config or CI step exists in the repo; otherwise state "no enforcer configured".

| Language | Style guide | Enforcer, only if configured |
|---|---|---|
| Dart | Effective Dart, Flutter style guide | `dart format`, `flutter analyze` (`analysis_options.yaml`) |
| TypeScript | TypeScript Handbook conventions | ESLint (`.eslintrc*`, `eslint.config.*`), Prettier (`.prettierrc*`) |
| Kotlin | Kotlin coding conventions | ktlint or detekt (Gradle plugin or config file) |
| Java | Google Java Style Guide | Checkstyle or google-java-format (config file) |
| Python | PEP 8 | ruff, black, flake8 (`pyproject.toml`, `ruff.toml`, `.flake8`) |
| Shell | Google Shell Style Guide | shellcheck (CI step or `.shellcheckrc`) |

## Filling PRODUCT_SPEC.md from a brief

When a brief is supplied in step 3, map it to the template structure:

- **Overview**: one paragraph — what the product does and who uses it.
- **Features**: one `### Feature N — <name>` section per distinct feature. Under each, list must-have behaviour as "The user must be able to..." and optional behaviour as "The user can optionally...".
- **Open questions**: wherever the brief left a choice unresolved, place `<!-- open: <question> -->` inline after the relevant line. Do not invent resolutions.

Exclude any content the user marked as private in the publication check.

## Filling GLOSSARY.md from a brief

When a brief is supplied in step 3, extract every domain-specific term:

- Organise terms into tables by domain area (e.g. "Core concepts", "Roles", "States").
- For each term: a one-sentence definition and, if the brief names or implies a code symbol, note it in the "Code symbol" column; otherwise leave the column blank.
- Record any "known aliases to avoid" the brief mentions.

One table per domain area; use the template's format.

## Filling the files

- `docs/TECH_STACK.md`: keep the section and table shapes of the template. The first column of the Languages table is the language name alone (`Dart`, not `Dart 3`); put the version in the second column. Inferred from manifests; the brief rarely informs this.
- `docs/CODE_STYLE.md`: under `## Base standard` put one line per TECH_STACK language, starting with the exact language name, then the guide link. Formatting, Linting, Naming and structure, and Comments come from the repo's configs and conventions; a section is dropped only by giving it a real statement or "none". Inferred from the repo; the brief rarely informs this.
- `docs/CONSTRAINTS.md`: the four areas are team and capacity, stage, environment, and budget and compliance. If a brief was provided in step 3, propose answers for any area it covers and ask manually only for the remainder. Record answers as given; "none known" is a valid answer for any area.
- `docs/ARCHITECTURE.md`: the real directory tree, layers, and dependencies come from reading the repo. If a brief was provided in step 3 and describes the architecture (layers, key modules, data flow), use it to supplement the repo-inferred structure rather than repeating what the repo already shows. Keep it short and factual.
- In all four: strip the `<!-- yab:template -->` line, every `<...>` token and the guidance comments. `check` rejects what is left over.
