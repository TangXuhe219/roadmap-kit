/**
 * Tests for the session tracker: the format it writes must stay the hook's
 * format, and the landing must stay the landing tool's job.
 *
 * A temporary copy of example/ is the project under test, so each case starts
 * from a known roadmap and never touches the repository's own docs/roadmap/.
 *
 * Run with: node --test "dsh/tests/*.test.mjs"
 */
import assert from 'node:assert/strict'
import { cpSync, existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import {
  TouchTracker,
  appendTouches,
  collectPaths,
  filesSince,
  findProjectRoot,
  isIgnored,
  relativeFile,
} from '../touches.js'

const KIT_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const EXAMPLE = path.join(KIT_ROOT, 'example')

/** A throwaway copy of example/, removed when the test ends. */
function scratchProject(t) {
  const dir = mkdtempSync(path.join(tmpdir(), 'roadmap-touches-'))
  cpSync(EXAMPLE, dir, { recursive: true })
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  return dir
}

/** A Harness ToolExecution as the event delivers it. */
function execFor(dir, name, args, session = 'sess-1') {
  return { name, arguments: args, callId: 'call-1', agent: { session: { id: session, header: { cwd: dir } } } }
}

/** Poll until a condition holds, so fire-and-forget landings can be observed. */
async function waitFor(condition, timeoutMs = 3000) {
  const started = Date.now()
  while (!condition()) {
    if (Date.now() - started > timeoutMs) throw new Error('condition not met in time')
    await new Promise((resolve) => setTimeout(resolve, 10))
  }
}

test('collectPaths keeps known file keys only', () => {
  const paths = collectPaths({
    file_path: 'src/app.py',
    content: 'ignore me',
    edits: [{ path: 'tests/test_app.py' }, { old_string: 'a', new_string: 'b' }],
  })
  assert.deepEqual([...paths].sort(), ['src/app.py', 'tests/test_app.py'])
})

test('a file maps to its project root and a repo-relative path', (t) => {
  // A project only needs the marker for this; example/ would work too, but this
  // keeps the assertion independent of the example's content.
  const dir = mkdtempSync(path.join(tmpdir(), 'roadmap-root-'))
  t.after(() => rmSync(dir, { recursive: true, force: true }))
  mkdirSync(path.join(dir, 'docs', 'roadmap'), { recursive: true })
  writeFileSync(path.join(dir, 'docs', 'roadmap', 'tracks.json'), '{"version": 1, "tracks": []}\n')
  assert.equal(findProjectRoot(path.join(dir, 'src', 'app.py')), path.resolve(dir))
  assert.equal(relativeFile(dir, path.join(dir, 'src', 'app.py')), 'src/app.py')
  assert.equal(relativeFile(dir, path.join(tmpdir(), 'elsewhere.py')), null)
  assert.equal(findProjectRoot(path.join(tmpdir(), 'elsewhere.py')), null)
})

test('ignored segments cover dependencies, build output and generated views', () => {
  assert.equal(isIgnored('node_modules/react/index.js'), true)
  assert.equal(isIgnored('docs/roadmap/generated/roadmap.json'), true)
  assert.equal(isIgnored('src/app.py'), false)
  assert.equal(isIgnored('docs/roadmap/items/RM-APP-001.md'), false)
})

test('the touch log round-trips in the hook format', (t) => {
  const dir = scratchProject(t)
  appendTouches(dir, 'sess-log', ['src/app.py', 'tests/test_app.py'])
  const lines = readFileSync(path.join(dir, 'docs', 'roadmap', '.touches.jsonl'), 'utf8').trim().split('\n')
  assert.equal(lines.length, 2, 'one line per file')
  const record = JSON.parse(lines[0])
  assert.equal(typeof record.ts, 'number')
  assert.equal(record.session, 'sess-log')
  assert.equal(record.file, 'src/app.py')

  const since = filesSince(dir, 'sess-log')
  assert.deepEqual(since.files, ['src/app.py', 'tests/test_app.py'])
  assert.ok(since.mark > 0)
})

test('a write records a touch, and turn end lands the files once', async (t) => {
  const dir = scratchProject(t)
  const calls = []
  const tracker = new TouchTracker({
    writeTools: new Set(['write', 'edit']),
    land: async (root, args) => {
      calls.push({ root, args })
      return ''
    },
    logger: {},
  })

  tracker.onToolResult(execFor(dir, 'write', { file_path: path.join(dir, 'src', 'app.py'), content: 'x' }), { isError: false })
  tracker.onSessionEvent({ id: 'sess-1' }, { type: 'turn/start' })
  tracker.onSessionEvent({ id: 'sess-1' }, { type: 'turn/end', data: { reason: { kind: 'done' } } })

  await waitFor(() => calls.length === 1)
  assert.equal(path.resolve(calls[0].root), path.resolve(dir))
  assert.deepEqual(calls[0].args.files, ['src/app.py'])
  assert.equal(calls[0].args.session, 'sess-1')
  assert.equal(calls[0].args.apply, true)
  await waitFor(() => existsSync(path.join(dir, 'docs', 'roadmap', '.touches_state', 'sess-1.json')))

  // A second turn with no writes must not land anything again.
  tracker.onSessionEvent({ id: 'sess-1' }, { type: 'turn/start' })
  tracker.onSessionEvent({ id: 'sess-1' }, { type: 'turn/end', data: { reason: { kind: 'done' } } })
  await new Promise((resolve) => setTimeout(resolve, 100))
  assert.equal(calls.length, 1)
})

test('an explicit roadmap_landing in the turn suppresses the automatic one', async (t) => {
  const dir = scratchProject(t)
  const calls = []
  const tracker = new TouchTracker({
    writeTools: new Set(['write']),
    land: async (root, args) => {
      calls.push(args)
      return ''
    },
    logger: {},
  })
  tracker.onSessionEvent({ id: 'sess-2' }, { type: 'turn/start' })
  tracker.onToolResult(execFor(dir, 'write', { file_path: path.join(dir, 'src', 'app.py') }, 'sess-2'), { isError: false })
  tracker.onToolResult(execFor(dir, 'roadmap_landing', { files: ['src/app.py'], apply: true }, 'sess-2'), { isError: false })
  tracker.onSessionEvent({ id: 'sess-2' }, { type: 'turn/end', data: { reason: { kind: 'done' } } })
  await new Promise((resolve) => setTimeout(resolve, 100))
  assert.deepEqual(calls, [], 'the agent already landed; the tracker must not duplicate it')
})

test('failed calls, non-write tools and foreign files record nothing', async (t) => {
  const dir = scratchProject(t)
  const calls = []
  const tracker = new TouchTracker({
    writeTools: new Set(['write']),
    land: async (_root, args) => {
      calls.push(args)
      return ''
    },
    logger: {},
  })
  tracker.onSessionEvent({ id: 'sess-3' }, { type: 'turn/start' })
  tracker.onToolResult(execFor(dir, 'write', { file_path: path.join(dir, 'src', 'app.py') }, 'sess-3'), { isError: true })
  tracker.onToolResult(execFor(dir, 'read', { file_path: path.join(dir, 'src', 'app.py') }, 'sess-3'), { isError: false })
  tracker.onToolResult(execFor(dir, 'write', { file_path: path.join(tmpdir(), 'outside.py') }, 'sess-3'), { isError: false })
  assert.equal(existsSync(path.join(dir, 'docs', 'roadmap', '.touches.jsonl')), false)
  tracker.onSessionEvent({ id: 'sess-3' }, { type: 'turn/end', data: { reason: { kind: 'done' } } })
  await new Promise((resolve) => setTimeout(resolve, 50))
  assert.deepEqual(calls, [])
})
