# Generalising a change

A proposal is read by strangers in a public repo. It must make sense without this project.

## Remove or replace

| Found in the diff | Do |
|---|---|
| Project name, repo name, org, people's names | Replace with a neutral word ("the project") or drop the line |
| Ticket IDs and PR numbers (`ABC-12`, `#34`) | Drop; describe the problem instead |
| Stack-specific commands (`./gradlew test`, `npm run lint`) | Replace with the generic role ("the project's test command") or keep only if the change is about that stack |
| Absolute paths, usernames, machine names | Drop |
| URLs to private resources | Drop |
| Credentials, tokens, emails | Never include; stop and tell the user if one appears |

Anything in `project_values` from the helper's `diff` output is on this list by definition.

## Leave out

A change that only works for this project (its own conventions, its stack, its glossary) is not a proposal. List it as skipped with the reason.

## Check before showing

Read each draft once as an outsider. If a sentence needs the project to be understood, rewrite it or drop it.
