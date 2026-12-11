# Playground pointer

The playground is a top-level `playground/` directory, not a docs folder. It
holds every experimental approach tested against the canonical system, its
code, results, decision and regeneration tools.

Start at `playground/README.md` (generated). To add an approach, copy
`playground/templates/experiment/` and follow the contract in that directory.

Canonical system changes must be followed by `make playground-refresh`; CI
runs `make playground-check`. Historical results are never rewritten — they
are stamped FRESH or STALE against the current system snapshot.

The first experiment is Mirage; its evidence and decision are at
`playground/experiments/mirage/README.md`.
