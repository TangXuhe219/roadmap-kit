/**
 * Session tracking for the DeepSeek Harness adapter: what the Harness's own
 * event stream can do that a static MCP entry cannot.
 *
 * Two halves, mirroring roadmap/hooks/session_touch.py:
 *   1. touch  — after a file-writing tool call, append the written paths to the
 *               project's docs/roadmap/.touches.jsonl. Verbatim facts only.
 *   2. land   — at turn end, hand the files touched since this session's last
 *               landing to the MCP landing tool, which owns every judgment
 *               (attribution, status advance, evidence gates).
 *
 * The file format is the hook's, not a new one: {"ts", "session", "file"} per
 * line, repo-relative posix paths, ignored paths dropped. A project that also
 * runs the Python hook therefore keeps a single log, and the mark written here
 * keeps that hook from landing the same files twice.
 *
 * Everything is best-effort: a failed touch record loses one line, and a failed
 * landing is logged instead of failing the turn the user already finished.
 *
 * @module dsh/touches
 */
import { appendFileSync, existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import path from 'node:path'

/** Argument names that name the file a tool writes; mirrors FILE_KEYS in session_touch.py. */
const FILE_KEYS = new Set(['file_path', 'notebook_path', 'path'])

/** Paths that never enter the touch log (dependencies, build output, generated views, the log itself). */
const IGNORED_SEGMENTS = [
  '/node_modules/',
  '/target/',
  '/.git/',
  '/dist/',
  '/build/',
  '/.touches',
  '/docs/roadmap/generated/',
  '/__pycache__/',
]

/** Marks a roadmap project root. */
const MARKER = path.join('docs', 'roadmap', 'tracks.json')

/** Tools whose arguments name the file they write; `write` and `edit` are the Harness built-ins. */
export const DEFAULT_WRITE_TOOLS = ['write', 'edit', 'multi_edit', 'str_replace_editor', 'notebook_edit']

/**
 * Collect candidate file paths from a tool's arguments.
 * @param {unknown} node - Arguments value, traversed recursively.
 * @param {Set<string>} [out] - Accumulator, for callers that merge several payloads.
 * @returns {Set<string>} Paths named by a known file key.
 */
export function collectPaths(node, out = new Set()) {
  if (Array.isArray(node)) {
    for (const item of node) collectPaths(item, out)
    return out
  }
  if (typeof node !== 'object' || node === null) return out
  for (const [key, value] of Object.entries(node)) {
    if (FILE_KEYS.has(key) && typeof value === 'string' && value.trim() !== '') out.add(value.trim())
    else collectPaths(value, out)
  }
  return out
}

/**
 * Walk up from a file to the nearest roadmap project root.
 * @param {string} filePath - Absolute path of a file that may or may not exist yet.
 * @returns {string|null} The directory holding docs/roadmap/tracks.json, or null.
 */
export function findProjectRoot(filePath) {
  let current = path.dirname(path.resolve(filePath))
  for (;;) {
    try {
      if (statSync(path.join(current, MARKER)).isFile()) return current
    } catch {
      // A missing marker on this level is the normal case, not an error.
    }
    const parent = path.dirname(current)
    if (parent === current) return null
    current = parent
  }
}

/**
 * Posix path of `absolute` inside `root`, or null when it is outside.
 * @param {string} root - Absolute project root.
 * @param {string} absolute - Absolute file path.
 * @returns {string|null} Repo-relative posix path.
 */
export function relativeFile(root, absolute) {
  const relative = path.relative(root, absolute)
  if (relative === '' || relative.startsWith('..') || path.isAbsolute(relative)) return null
  return relative.split(path.sep).join('/')
}

/**
 * Whether a repo-relative path is excluded from the touch log.
 * @param {string} relative - Repo-relative posix path.
 * @returns {boolean} True when the path should be dropped.
 */
export function isIgnored(relative) {
  const decorated = `/${relative}`
  return IGNORED_SEGMENTS.some((segment) => decorated.includes(segment))
}

/**
 * Append one touch record per file, in the hook's format.
 * @param {string} root - Absolute project root.
 * @param {string} session - Session id recorded on every line.
 * @param {string[]} files - Repo-relative posix paths.
 * @param {number} [now] - Timestamp in seconds; defaults to the current time.
 * @returns {number} The timestamp written.
 */
export function appendTouches(root, session, files, now = Date.now() / 1000) {
  const roadmapDir = path.join(root, 'docs', 'roadmap')
  mkdirSync(roadmapDir, { recursive: true })
  const lines = files
    .map((file) => JSON.stringify({ ts: now, session, file }))
    .join('\n')
  appendFileSync(path.join(roadmapDir, '.touches.jsonl'), `${lines}\n`, 'utf8')
  return now
}

/**
 * Read the touch log entries newer than this session's landing mark.
 * @param {string} root - Absolute project root.
 * @param {string} session - Session id.
 * @returns {{files: string[], mark: number}} Sorted repo-relative paths and the newest timestamp seen.
 */
export function filesSince(root, session) {
  const touchPath = path.join(root, 'docs', 'roadmap', '.touches.jsonl')
  if (!existsSync(touchPath)) return { files: [], mark: 0 }
  const mark = readMark(root, session)
  const files = new Set()
  let newest = mark
  for (const line of readFileSync(touchPath, 'utf8').split('\n')) {
    const trimmed = line.trim()
    if (trimmed === '') continue
    let record
    try {
      record = JSON.parse(trimmed)
    } catch {
      continue // One corrupt line must not drop the whole log.
    }
    if (session !== '' && record.session !== session) continue
    const ts = Number(record.ts) || 0
    if (ts <= mark) continue
    if (typeof record.file === 'string' && record.file !== '') files.add(record.file)
    if (ts > newest) newest = ts
  }
  return { files: [...files].sort(), mark: newest }
}

/**
 * Read this session's landing watermark.
 * @param {string} root - Absolute project root.
 * @param {string} session - Session id.
 * @returns {number} Last landed timestamp in seconds, or 0.
 */
export function readMark(root, session) {
  const key = (session || '_global').replaceAll('/', '_')
  const statePath = path.join(root, 'docs', 'roadmap', '.touches_state', `${key}.json`)
  try {
    return Number(JSON.parse(readFileSync(statePath, 'utf8')).mark) || 0
  } catch {
    return 0
  }
}

/**
 * Write this session's landing watermark, in the hook's own state format.
 * @param {string} root - Absolute project root.
 * @param {string} session - Session id.
 * @param {number} mark - Newest landed timestamp in seconds.
 */
export function writeMark(root, session, mark) {
  const key = (session || '_global').replaceAll('/', '_')
  const stateDir = path.join(root, 'docs', 'roadmap', '.touches_state')
  mkdirSync(stateDir, { recursive: true })
  writeFileSync(path.join(stateDir, `${key}.json`), JSON.stringify({ mark }), 'utf8')
}

/**
 * Records touches and lands them at turn end.
 *
 * State is per Session, because two sessions can run against two projects at
 * once. A landing is skipped when the agent already landed during the same
 * turn, so an explicit `roadmap_landing` call is never duplicated.
 */
export class TouchTracker {
  #rootsBySession = new Map()
  #landedThisTurn = new Set()

  /**
   * @param {object} options - Tracker wiring.
   * @param {(root: string, args: object) => Promise<string>} options.land - Calls roadmap_landing.
   * @param {Set<string>} options.writeTools - Tool names that write files.
   * @param {boolean} [options.autoLand] - Land at turn end; false only records touches.
   * @param {object} [options.logger] - Cordis logger.
   */
  constructor({ land, writeTools, autoLand = true, logger }) {
    this.land = land
    this.writeTools = writeTools
    this.autoLand = autoLand
    this.logger = logger
  }

  /**
   * Record the files a finished tool call wrote.
   * @param {object} exec - The Harness ToolExecution (name, arguments, agent).
   * @param {object} result - The frozen tool result; errors record nothing.
   */
  onToolResult(exec, result) {
    if (result?.isError === true) return
    const session = sessionIdOf(exec)
    if (session === '') return
    if (exec.name === 'roadmap_landing') {
      // The agent landed on its own: do not land the same files again at turn end.
      if (exec.arguments?.apply !== false) this.#landedThisTurn.add(session)
      return
    }
    if (!this.writeTools.has(exec.name)) return
    const paths = collectPaths(exec.arguments)
    if (paths.size === 0) return
    const byRoot = new Map()
    for (const candidate of paths) {
      const absolute = path.resolve(sessionCwdOf(exec), candidate)
      const root = findProjectRoot(absolute)
      if (root === null) continue
      const relative = relativeFile(root, absolute)
      if (relative === null || isIgnored(relative)) continue
      const files = byRoot.get(root) ?? []
      files.push(relative)
      byRoot.set(root, files)
    }
    for (const [root, files] of byRoot) this.#record(root, session, files)
  }

  /**
   * Land everything this session touched since its last landing.
   * @param {object} session - The Session object from `session/event`.
   * @param {object} event - The turn event; `turn/end` triggers the landing.
   */
  onSessionEvent(session, event) {
    const id = typeof session?.id === 'string' ? session.id : ''
    if (id === '') return
    if (event?.type === 'turn/start') {
      this.#landedThisTurn.delete(id)
      return
    }
    if (event?.type !== 'turn/end') return
    if (event.data?.reason?.kind === 'error') return // a failed turn is not a landing
    const roots = this.#rootsBySession.get(id)
    if (roots === undefined) return
    if (this.#landedThisTurn.has(id)) {
      this.#rootsBySession.delete(id)
      return
    }
    for (const root of roots) this.#land(root, id)
    this.#rootsBySession.delete(id)
  }

  #record(root, session, files) {
    try {
      appendTouches(root, session, [...new Set(files)])
      const roots = this.#rootsBySession.get(session) ?? new Set()
      roots.add(root)
      this.#rootsBySession.set(session, roots)
    } catch (error) {
      this.logger?.warn?.(`roadmap-kit: could not record touches: ${error.message}`)
    }
  }

  #land(root, session) {
    if (!this.autoLand) return
    // Async on purpose: the turn is over, so nothing waits for the landing; a
    // failure is reported in the log instead of in a turn the user cannot resume.
    Promise.resolve()
      .then(async () => {
        const { files, mark } = filesSince(root, session)
        if (files.length === 0) return
        await this.land(root, { files, session, apply: true })
        writeMark(root, session, mark)
      })
      .catch((error) => {
        this.logger?.warn?.(`roadmap-kit: landing failed for ${root}: ${error.message}`)
      })
  }
}

/**
 * The Session id a tool call belongs to.
 * @param {object} exec - The Harness ToolExecution.
 * @returns {string} Session id, or an empty string when the call has no Session.
 */
export function sessionIdOf(exec) {
  const id = exec?.agent?.session?.id
  return typeof id === 'string' ? id : ''
}

/**
 * The directory relative tool paths are resolved against.
 * @param {object} exec - The Harness ToolExecution.
 * @returns {string} The Session's recorded cwd, or the process cwd.
 */
export function sessionCwdOf(exec) {
  const cwd = exec?.agent?.session?.header?.cwd
  return typeof cwd === 'string' && cwd !== '' ? cwd : process.cwd()
}
