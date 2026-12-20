# YAB base tag

The **base** is the YAB sync tag this project's workflow files last matched. `.yab-synced` records it (`tag=`). When that file is missing (first sync or first proposal), infer it:

1. Run `<py> scripts/sync/yab_sync.py infer-base` (`<py>` is the Python 3.11+ interpreter from `CLAUDE.local.md`). It prints a `ranking` of tags, best first: identical files over compared files, newer tag on a tie.
2. `no_match: false`: propose the top tag with its score ("`dev-sync-1`: 157 of 161 files identical"), and ask the user to confirm it or name another. Never use the guess without the user's confirmation.
3. `no_match: true` (no tag shares a single file): tell the user the project shares no files with any tag, and offer `none`. With `none` every template file counts as new and every existing one as a conflict, so the user decides each. If they decline, stop.
4. The confirmed tag is the base. The caller writes `.yab-synced` only through `yab_sync.py mark`, after a successful sync.
