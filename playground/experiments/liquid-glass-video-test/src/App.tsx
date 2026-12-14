import { useCallback, useEffect, useState } from 'react'
import { Field, FieldLabel } from '@ui-sdk/react/field'
import { GlassActionButton } from '@/components/liquid-glass/glass-action-button'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassTabs } from '@/components/liquid-glass/glass-tabs'
import { Checkbox } from '@/components/liquid-glass/controls/Checkbox'
import { RangeSlider } from '@/components/liquid-glass/controls/RangeSlider'
import {
  GlassDialog,
  GlassDialogClose,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogFooter,
  GlassDialogTitle,
  GlassDialogTrigger,
} from '@/components/liquid-glass/glass-dialog'
import {
  GlassDropdownMenu,
  GlassDropdownMenuContent,
  GlassDropdownMenuItem,
  GlassDropdownMenuTrigger,
} from '@/components/liquid-glass/glass-dropdown-menu'
import { GlassInput, GlassInputError } from '@/components/liquid-glass/glass-input'
import {
  GlassPopover,
  GlassPopoverClose,
  GlassPopoverContent,
  GlassPopoverDescription,
  GlassPopoverTitle,
  GlassPopoverTrigger,
} from '@/components/liquid-glass/glass-popover'
import { GlassSelect } from '@/components/liquid-glass/glass-select'
import { GlassToaster, toast } from '@/components/liquid-glass/glass-toast'

type VtState = {
  running: boolean
  ok: boolean
  cancelled: boolean
  outTail: string
  errTail: string
  summary: { group_names?: Record<string, string> } | null
  lastFrame: {
    greens?: Record<string, number>
    approved_greens?: Record<string, number>
    cycle_length?: number
    phase?: string
    actuation?: string
    gate_reason?: string
    frame?: number
    detected?: number
    queued?: number
    green_explanation?: string
  } | null
  frameCount: number
  hasLatest: boolean
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))
const YELLOW = 5
const ALL_RED = 2

async function fetchState(): Promise<VtState> {
  const r = await fetch('/api/state')
  return (await r.json()) as VtState
}

// Plain static chip by law: truth tags are never flowing glass (GlassBadge forbids moving status text).
function TruthChip({ tag, text }: { tag: string; text: string }) {
  const colors =
    tag === 'MEASURED'
      ? 'bg-emerald-100 text-emerald-900'
      : tag === 'SPEC'
        ? 'bg-slate-200 text-slate-800'
        : 'bg-amber-100 text-amber-900'
  return (
    <p className="m-0 flex items-center gap-2 text-sm">
      <span className={`rounded-full px-2 py-0.5 text-xs font-bold ${colors}`}>{tag}</span>
      {text}
    </p>
  )
}

// Segment widths are the real seconds, mirroring ui/_cycle.py (yellow 5s, all-red 2s).
function CycleStrip({ vt }: { vt: VtState }) {
  const f = vt.lastFrame
  const greens = f?.greens ?? {}
  const names = vt.summary?.group_names ?? {}
  const rows = Object.keys(greens)
    .sort((a, b) => Number(a) - Number(b))
    .map((k) => ({ key: k, name: names[k] || `P${Number(k) + 1}`, green: greens[k] }))
  const accepted = f?.actuation === 'sent'
  const total = rows.reduce((s, r) => s + r.green + YELLOW + ALL_RED, 0)
  const approved = f?.approved_greens ?? {}

  return (
    <section className={`rounded-2xl border bg-white p-4 ${accepted ? 'border-slate-200' : 'border-dashed border-slate-400 opacity-60'}`}>
      <div className="flex h-11 gap-1 overflow-hidden rounded-lg">
        {rows.map((r) => (
          <div key={r.key} className="flex min-w-0" style={{ flex: `${r.green + YELLOW + ALL_RED} 1 0` }}>
            <div className="truncate bg-emerald-100 px-2 py-2 text-[13px] font-bold whitespace-nowrap text-emerald-900 tabular-nums">
              {r.name} {r.green.toFixed(1)}s
            </div>
            <div style={{ flex: `${YELLOW} 1 0` }} className="bg-amber-100" />
            <div style={{ flex: `${ALL_RED} 1 0` }} className="bg-red-100" />
          </div>
        ))}
      </div>
      {Object.keys(approved).length > 0 && (
        <p className="mt-2 text-[13px] text-slate-600 tabular-nums">
          Approved plan still on the controller:{' '}
          {Object.keys(approved)
            .sort((a, b) => Number(a) - Number(b))
            .map((k) => `${names[k] || `P${Number(k) + 1}`} ${approved[k].toFixed(0)}s`)
            .join(' · ')}
        </p>
      )}
      <div className="mt-2 flex justify-between text-[13px] text-slate-600 tabular-nums">
        <span>cycle {(f?.cycle_length ?? total).toFixed(1)}s</span>
        <span>{accepted ? 'written to the mock controller' : f ? `held — ${f.gate_reason ?? 'no write sent'}` : ''}</span>
      </div>
    </section>
  )
}

export default function App() {
  const [mode, setMode] = useState('Present')
  const [city, setCity] = useState<string | null>('mumbai')
  const [frames, setFrames] = useState(50)
  const [stride, setStride] = useState(1)
  const [iou, setIou] = useState(0.6)
  const [ensemble, setEnsemble] = useState(false)
  const [videoPath, setVideoPath] = useState('')
  const [pathError, setPathError] = useState('')
  const [vt, setVt] = useState<VtState | null>(null)

  const refresh = useCallback(async () => {
    try {
      setVt(await fetchState())
    } catch {
      // dev backend down: keep last state, never blank the page
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  // 1s poll while a run is live, the React equivalent of the Streamlit fragment.
  useEffect(() => {
    if (!vt?.running) return
    const id = setInterval(() => void refresh(), 1000)
    return () => clearInterval(id)
  }, [vt?.running, refresh])

  const run = async () => {
    setPathError('')
    const r = await fetch('/api/run', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ city: city ?? 'mumbai', frames, stride, iou, videoPath }),
    })
    if (!r.ok) {
      const body = (await r.json().catch(() => ({}))) as { error?: string }
      if (r.status === 400) setPathError(body.error ?? 'That path is not a file inside this project.')
      throw new Error(body.error ?? 'Run could not start')
    }
    await refresh()
    // Pending until the subprocess settles; ActionButton shows Running meanwhile.
    let s = await fetchState()
    while (s.running) {
      await wait(1000)
      s = await fetchState()
      setVt(s)
    }
    if (s.cancelled) {
      toast.warning('Run stopped', { description: 'Stopped by the operator.' })
      return
    }
    if (!s.ok) throw new Error('run failed')
    toast.success('Run complete', { description: 'Report and artifacts are below.' })
  }

  const stop = async () => {
    await fetch('/api/stop', { method: 'POST' })
  }

  const running = !!vt?.running
  const done = !!vt?.summary && !running
  const latestSrc = vt?.hasLatest ? `/artifacts/latest.jpg?t=${vt.frameCount}` : null

  return (
    <main className="mx-auto max-w-5xl px-4 py-6">
      <GlassToaster />
      {/* 48px top row: title left, the screen's main control (view switch) in the middle. */}
      <header className="flex h-12 items-center justify-between gap-3">
        <h1 className="text-xl font-bold">Video Test</h1>
        <GlassTabs
          aria-label="View"
          size="lg"
          value={mode}
          onValueChange={setMode}
          options={[
            { value: 'Present', label: 'Present' },
            { value: 'Operator', label: 'Operator' },
          ]}
        />
        <span className="w-36" />
      </header>

      <div className="mt-4">
        {vt?.summary ? (
          <TruthChip tag="MEASURED" text="One video, one run. Watch the frame, the count, the green time, and the controller write on this screen." />
        ) : (
          <TruthChip tag="ILLUSTRATION" text="No run artifacts yet. Press Run video — the real pipeline writes to output/video_test/ui_run." />
        )}
      </div>

      {/* Plain panel; glass stays on the controls inside it. Row holds a Select, so it is 48px (lg). */}
      <section className="mt-4 rounded-2xl border border-slate-200 bg-white/70 p-4">
        <div className="flex flex-wrap items-center gap-3">
          <GlassSelect
            label="City"
            value={city}
            onValueChange={setCity}
            options={[
              { value: 'mumbai', label: 'Mumbai' },
              { value: 'delhi', label: 'Delhi' },
              { value: 'surat', label: 'Surat' },
            ]}
          />
          <div className="min-w-44 flex-1">
            <RangeSlider label="Frames" min={10} max={200} step={10} value={frames} onChange={setFrames} />
          </div>
          <div className="min-w-44 flex-1">
            <RangeSlider label="Every Nth frame" min={1} max={5} step={1} value={stride} onChange={setStride} />
          </div>
          {running ? (
            <GlassButton material="tinted" size="lg" className="bg-red-600 text-white" onClick={stop}>
              Stop run
            </GlassButton>
          ) : (
            <GlassActionButton
              size="lg"
              material="tinted"
              className="bg-[#2563eb] text-white"
              pendingLabel="Running detection"
              successLabel="Run complete"
              errorLabel="Run failed, press to retry"
              onAction={run}
            >
              Run video
            </GlassActionButton>
          )}
        </div>

        {mode === 'Operator' && (
          <div className="mt-4 border-t border-slate-200 pt-4">
            <div className="flex flex-wrap items-end gap-6">
              <div className="min-w-44 flex-1">
                <RangeSlider label="Box overlap limit" min={0.3} max={0.8} step={0.05} value={iou} onChange={setIou} color="#2563eb" />
              </div>
              <Checkbox label="Merge a second model" checked={ensemble} onChange={setEnsemble} color="#2563eb" />
              <Field name="video_path" invalid={!!pathError}>
                <FieldLabel>Or type a path inside the project</FieldLabel>
                <GlassInput
                  size="lg"
                  placeholder="data/video_inputs/sample_trafficcam.mp4"
                  value={videoPath}
                  onValueChange={(v) => {
                    setVideoPath(String(v))
                    setPathError('')
                  }}
                />
                <GlassInputError match={!!pathError}>{pathError}</GlassInputError>
              </Field>
            </div>
            <p className="mt-2 text-[13px] text-slate-600">
              Empty path uses the bundled sample clip. The ensemble checkbox is UI-only in this spike (not yet wired to a second registry).
            </p>
          </div>
        )}
      </section>

      {vt?.errTail && !running && (
        <pre className="mt-4 max-h-48 overflow-auto rounded-2xl border border-red-200 bg-white/80 p-4 text-[13px] whitespace-pre-wrap text-red-900">{vt.errTail}</pre>
      )}

      <div className="mt-4">
        {vt?.lastFrame ? (
          <>
            <CycleStrip vt={vt} />
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <GlassPopover>
                <GlassPopoverTrigger>How this green was made</GlassPopoverTrigger>
                <GlassPopoverContent>
                  <GlassPopoverTitle>How this green was made</GlassPopoverTitle>
                  <GlassPopoverDescription>{vt.lastFrame.green_explanation || 'Not recorded for this frame.'}</GlassPopoverDescription>
                  <GlassPopoverClose>Close</GlassPopoverClose>
                </GlassPopoverContent>
              </GlassPopover>

              <GlassDialog>
                <GlassDialogTrigger>Frame details</GlassDialogTrigger>
                <GlassDialogContent>
                  <GlassDialogTitle>Frame details</GlassDialogTitle>
                  <GlassDialogDescription>
                    Frame {vt.lastFrame.frame ?? '-'} · {vt.lastFrame.detected ?? 0} seen · {vt.lastFrame.queued ?? 0} waiting · phase {vt.lastFrame.phase ?? '-'}
                  </GlassDialogDescription>
                  {latestSrc && <img src={latestSrc} alt="Latest annotated frame" className="mt-3 w-full rounded-xl" />}
                  <GlassDialogFooter>
                    <GlassDialogClose>Close</GlassDialogClose>
                  </GlassDialogFooter>
                </GlassDialogContent>
              </GlassDialog>

              {done && (
                <GlassDropdownMenu>
                  <GlassDropdownMenuTrigger>Downloads</GlassDropdownMenuTrigger>
                  <GlassDropdownMenuContent>
                    {['report.md', 'summary.json', 'frames.jsonl', 'latest.jpg'].map((name) => (
                      <GlassDropdownMenuItem key={name} onSelect={() => window.open(`/artifacts/${name}`, '_blank')}>
                        {name}
                      </GlassDropdownMenuItem>
                    ))}
                  </GlassDropdownMenuContent>
                </GlassDropdownMenu>
              )}
            </div>
            {latestSrc && (
              <figure className="mt-4">
                <img src={latestSrc} alt="Latest camera frame" className="w-full rounded-2xl border border-slate-200" />
                <figcaption className="mt-1 text-[13px] text-slate-600">
                  Frame {vt.lastFrame.frame ?? '-'} · boxes are measured; zone outlines are an illustration.
                </figcaption>
              </figure>
            )}
          </>
        ) : (
          <p className="rounded-2xl border border-dashed border-slate-300 bg-white/60 p-4 text-slate-600">
            {running ? `Waiting for the first frame… (${vt?.frameCount ?? 0} read)` : 'No plan yet. Run the video to see the cycle.'}
          </p>
        )}
      </div>
    </main>
  )
}
