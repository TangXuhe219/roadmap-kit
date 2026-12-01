/**
 * Roundtrip tests for the Harness adapter's only moving part: the stdio bridge.
 *
 * They run the real roadmap/mcp_server.py against example/, so they fail when the
 * Python side and the JavaScript side stop agreeing on the protocol — which is
 * exactly the drift this adapter must never introduce.
 *
 * Run with: node --test dsh/tests/
 */
import assert from 'node:assert/strict'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { RoadmapBridge } from '../bridge.js'
import { ancestors, isProjectRoot } from '../project.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const KIT_ROOT = path.resolve(HERE, '..', '..')
const EXAMPLE = path.join(KIT_ROOT, 'example')
const SERVER = path.join(KIT_ROOT, 'roadmap', 'mcp_server.py')
const PYTHON = process.env.ROADMAP_KIT_PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3')

/** Start a bridge against the bundled example project and register its teardown. */
function bridgeFor(t, root = EXAMPLE) {
  const bridge = new RoadmapBridge({ pythonPath: PYTHON, serverPath: SERVER, root, timeoutMs: 30000 })
  t.after(() => bridge.dispose())
  return bridge
}

test('board digest arrives as JSON with items', { timeout: 60000 }, async (t) => {
  const bridge = bridgeFor(t)
  const text = await bridge.call('roadmap_board', {})
  const board = JSON.parse(text)
  assert.ok(Array.isArray(board.items), 'board.items must be an array')
  assert.ok(board.items.length > 0, 'the example project has items')
  assert.ok(Array.isArray(board.tracks), 'board.tracks must be an array')
  assert.ok(bridge.serverInfo?.name === 'roadmap-kit', 'the server identifies itself')
})

test('check reports a clean example', { timeout: 60000 }, async (t) => {
  const bridge = bridgeFor(t)
  const text = await bridge.call('roadmap_check', { strict: true })
  assert.match(text, /errors 0/, text)
})

test('a bad tool name surfaces the server error instead of a silent success', { timeout: 60000 }, async (t) => {
  const bridge = bridgeFor(t)
  await assert.rejects(() => bridge.call('roadmap_nope', {}), /roadmap-kit/)
})

test('project discovery walks up to the roadmap marker', () => {
  assert.equal(isProjectRoot(EXAMPLE), true)
  assert.equal(isProjectRoot(KIT_ROOT), true, 'the kit documents its own roadmap')
  assert.equal(isProjectRoot(path.parse(KIT_ROOT).root), false)
  const first = ancestors(path.join(EXAMPLE, 'src')).next().value
  assert.equal(first, path.join(EXAMPLE, 'src'))
})
