import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { spawn, type ChildProcess } from 'node:child_process'
import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { createReadStream } from 'node:fs'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { join, resolve } from 'node:path'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig, type Plugin } from 'vite'

// Spike-only dev backend: drives the real CLI exactly like the Streamlit page does
// (subprocess + artifacts in output/video_test/ui_run). Never shipped to production.
const REPO = fileURLToPath(new URL('../../../', import.meta.url))
const OUT = join(REPO, 'output', 'video_test', 'ui_run')
const PYTHON = existsSync(join(REPO, '.venv', 'Scripts', 'python.exe'))
  ? join(REPO, '.venv', 'Scripts', 'python.exe')
  : 'python'

let proc: ChildProcess | null = null
let outBuf = ''
let errBuf = ''
let runOk = false
let cancelled = false

function readJson(name: string): unknown {
  try {
    return JSON.parse(readFileSync(join(OUT, name), 'utf8'))
  } catch {
    return null
  }
}

function lastFrame(): unknown {
  try {
    const lines = readFileSync(join(OUT, 'frames.jsonl'), 'utf8').split(/\r?\n/).filter(Boolean)
    return lines.length ? JSON.parse(lines[lines.length - 1]) : null
  } catch {
    return null
  }
}

function frameCount(): number {
  try {
    return readFileSync(join(OUT, 'frames.jsonl'), 'utf8').split(/\r?\n/).filter(Boolean).length
  } catch {
    return 0
  }
}

function stateJson() {
  return {
    running: proc !== null,
    ok: runOk,
    cancelled,
    outTail: outBuf.slice(-2000),
    errTail: errBuf.slice(-2000),
    summary: readJson('summary.json'),
    lastFrame: lastFrame(),
    frameCount: frameCount(),
    hasLatest: existsSync(join(OUT, 'latest.jpg')),
  }
}

function sendJson(res: ServerResponse, code: number, body: unknown) {
  res.statusCode = code
  res.setHeader('content-type', 'application/json')
  res.end(JSON.stringify(body))
}

function readBody(req: IncomingMessage): Promise<Record<string, unknown>> {
  return new Promise((resolveBody) => {
    let data = ''
    req.on('data', (chunk) => (data += chunk))
    req.on('end', () => {
      try {
        resolveBody(JSON.parse(data || '{}'))
      } catch {
        resolveBody({})
      }
    })
  })
}

function resolveVideo(raw: unknown): string | null {
  const typed = typeof raw === 'string' ? raw.trim() : ''
  if (typed) {
    const p = resolve(REPO, typed)
    // Inside the project and an existing video file, mirroring views/video_test.py.
    return p.startsWith(REPO) && /\.(mp4|avi|mkv|mov)$/i.test(p) && existsSync(p) ? p : null
  }
  const sample = join(REPO, 'data', 'video_inputs', 'sample_trafficcam.mp4')
  if (existsSync(sample)) return sample
  const dir = join(REPO, 'data', 'video_inputs')
  if (existsSync(dir)) {
    const first = readdirSync(dir).find((n) => /\.(mp4|avi|mkv|mov)$/i.test(n))
    if (first) return join(dir, first)
  }
  return null
}

function backend(): Plugin {
  return {
    name: 'vt-spike-backend',
    configureServer(server) {
      server.middlewares.use('/artifacts', (req, res) => {
        const name = decodeURIComponent((req.url ?? '').slice(1))
        if (!/^(summary\.json|frames\.jsonl|report\.md|latest\.jpg|frame_\d+\.jpg)$/.test(name)) {
          return sendJson(res, 404, { error: 'not found' })
        }
        const file = join(OUT, name)
        if (!existsSync(file)) return sendJson(res, 404, { error: 'not found' })
        const type = name.endsWith('.jpg') ? 'image/jpeg' : name.endsWith('.json') || name.endsWith('.jsonl') ? 'application/json' : 'text/markdown'
        res.setHeader('content-type', type)
        createReadStream(file).pipe(res)
      })

      server.middlewares.use('/api', async (req, res) => {
        const url = req.url ?? ''
        if (url.startsWith('/state') && req.method === 'GET') return sendJson(res, 200, stateJson())

        if (url.startsWith('/stop') && req.method === 'POST') {
          cancelled = true
          proc?.kill()
          return sendJson(res, 200, { stopping: true })
        }

        if (url.startsWith('/run') && req.method === 'POST') {
          if (proc) return sendJson(res, 409, { error: 'A run is already in progress.' })
          const body = await readBody(req)
          const video = resolveVideo(body.videoPath)
          if (!video) {
            return sendJson(res, 400, { error: 'That path is not a file inside this project.' })
          }
          const num = (v: unknown, d: number) => (typeof v === 'number' && Number.isFinite(v) ? v : d)
          const args = [
            join(REPO, 'scripts', 'run_video_test.py'),
            '--video', video,
            '--city', String(body.city ?? 'mumbai'),
            '--max-frames', String(num(body.frames, 50)),
            '--stride', String(num(body.stride, 1)),
            '--iou', String(num(body.iou, 0.6)),
            '--tiles', '1',
            '--out-dir', OUT,
            '--registry', join(REPO, 'models', 'registry', 'india-yolov8n-final'),
          ]
          outBuf = ''
          errBuf = ''
          runOk = false
          cancelled = false
          proc = spawn(PYTHON, args, { cwd: REPO })
          proc.stdout?.on('data', (d) => (outBuf += d))
          proc.stderr?.on('data', (d) => (errBuf += d))
          proc.on('close', (code) => {
            runOk = code === 0 && !cancelled
            proc = null
          })
          return sendJson(res, 200, { started: true, video: video.slice(REPO.length).replace(/^[\\/]/, '') })
        }

        return sendJson(res, 404, { error: 'unknown endpoint' })
      })
    },
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), backend()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
})
