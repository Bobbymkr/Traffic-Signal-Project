# Playground

Experimental approaches tested against the canonical system. This page is
**generated** by `playground/tools/render.py`. Edit `MANIFEST.yaml`, an
experiment's `manifest.yaml`, `notes.md`, or a template instead.

Current system source: `{{system_sha}}` (snapshot generated {{generated_at}}).

| Approach | Status | Dataset | Headline | Gate |
|---|---|---|---|---|
{{index_rows}}

## Rules

1. Experiments live here; production code lives in `src/`. Nothing in `src/`
   imports this directory.
2. Every experiment writes the shared result schema and is scored with the
   shared, versioned matcher.
3. Results are immutable and record the baseline snapshot they were measured
   against.
4. When the canonical system changes, run `make playground-refresh`. The
   snapshot and all docs regenerate; old results are stamped stale, not
   rewritten.

## Commands

```bash
make playground-refresh   # regenerate snapshot and docs
make playground-check     # validate manifests, paths, freshness
```
