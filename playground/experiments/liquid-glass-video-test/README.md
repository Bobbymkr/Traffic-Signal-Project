# Liquid Glass spike — Video Test screen (Phase 1)

EXPERIMENTAL. Production code must never import this. See `playground/README.md`.

## What this proves

The real Liquid Glass UI kit (https://liquidglass.onemorethink.dev), copied **verbatim**
(vendor rule #1: never re-implement/port the engine), rendering the Video Test
screen's core controls: GlassTabs (Present/Operator), GlassSelect (city),
RangeSlider (frames/stride/IoU), Checkbox (ensemble, form-later semantics),
GlassActionButton (the screen's one async commit), GlassDialog (frame details),
GlassToaster (run outcome). Truth tags stay plain static chips — vendor law forbids
moving status text (`GlassBadge` is not used for MEASURED/ILLUSTRATION/SPEC).

## Verbatim source

- Upstream: https://github.com/bilalgursen/liquid-glass @ `ce5ce7b581cd8ae3ab8e3abfe2b7ff6a08b14258`
- Copied by hand per docs/installation: `src/components/liquid-glass/` → `src/components/liquid-glass/` (39 files, unmodified)
- Pins: `@ui-sdk/core@0.1.0-beta.13`, `@ui-sdk/react@0.1.0-beta.13` (from registry `r/tabs.json`)
- Note: changelog v3.0.19 removed the `three` dependency (plain WebGL2 now); `llms.txt` still mentions it. Trust the install.

## Run

```powershell
npm install
npm run dev     # Vite dev server
npm run build   # tsc --noEmit && vite build — the spike gate
```

## Wired

- Real pipeline via a spike-only dev backend in `vite.config.ts` (endpoints
  `/api/run`, `/api/stop`, `/api/state`, `/artifacts/*`): Run spawns
  `scripts/run_video_test.py` exactly like the Streamlit page, polls artifacts in
  `output/video_test/ui_run/` every 1s, Stop terminates it. Verified end-to-end:
  a run on `data/video_inputs/sample_trafficcam.mp4` completed `ok=true` and rewrote
  `summary.json`/`frames.jsonl`; an invalid typed path returns HTTP 400 (the
  GlassInput validation surface). The cycle strip renders the last frame row's real
  greens (yellow 5s / all-red 2s, as in `ui/_cycle.py`'s call site).
- GlassInput (operator video path, Field + error pill), GlassDropdownMenu
  (downloads), GlassPopover ("how this green was made") are built in.
- The ensemble Checkbox is UI-only in this spike (second registry not wired) — labelled in the UI.

## Decision: PARKED (2026-12-11)

Manual pass by the user on both servers (spike + Streamlit): nothing looked off, all
working. Promotion to a React shell is **not** proceeding; Streamlit remains the
canonical dashboard with the Phase-0 glass-informed theme. This spike stays in
`playground/` as proof. Reopen only via a fresh decision — the migration order
would be Live Demo → Dashboard → Overview → Comparison → Metrics → Settings.

## Gate checks still outstanding (only if this is ever promoted)

- No-WebGL2 fallback screenshot, reduced-motion pass, keyboard-only run flow,
  interaction fps on the target machine — not yet run by hand (components are native
  buttons/inputs, but that is asserted from the kit's semantics, not observed).
- Measured: `npm run build` passes (tsc + vite). Main chunk 820 kB / 282 kB gzip
  (engine + UI SDK + used components; direct per-file imports did not shrink it).
  Copy verified byte-identical to upstream `ce5ce7b` (sha256 per file, 39 files).
- Dev server note (Windows): port 5174 hits EACCES on `::1`; use
  `npm run dev -- --port 18080 --host 127.0.0.1`.
