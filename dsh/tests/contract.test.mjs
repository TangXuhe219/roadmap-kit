/**
 * The MCP server and the Harness adapter are two faces of one contract, and this
 * file is what keeps them from drifting.
 *
 * It reads the server's own tools/list and compares it with dsh/tools.js, so a
 * renamed argument, a changed enum, a removed tool or a new upstream tool fails
 * the build instead of surfacing as a confusing runtime error in someone's
 * session. The intended fix is always an explicit edit to dsh/tools.js — the
 * tool surface is a decision, not a mirror.
 *
 * Run with: node --test "dsh/tests/*.test.mjs"
 */
import assert from 'node:assert/strict'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { RoadmapBridge } from '../bridge.js'
import { createToolDefinitions } from '../tools.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const KIT_ROOT = path.resolve(HERE, '..', '..')
const EXAMPLE = path.join(KIT_ROOT, 'example')
const SERVER = path.join(KIT_ROOT, 'roadmap', 'mcp_server.py')
const PYTHON = process.env.ROADMAP_KIT_PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3')

/** Definitions as the plugin builds them; `call` never runs in this file. */
const DEFINITIONS = createToolDefinitions({ call: async () => '', timeoutMs: 1000 })

/** Start a bridge against example/ and register its teardown. */
function bridgeFor(t) {
  const bridge = new RoadmapBridge({ pythonPath: PYTHON, serverPath: SERVER, root: EXAMPLE, timeoutMs: 30000 })
  t.after(() => bridge.dispose())
  return bridge
}

test('every plugin tool exists upstream with the same arguments', { timeout: 60000 }, async (t) => {
  const upstream = new Map((await bridgeFor(t).listTools()).map((tool) => [tool.name, tool]))
  for (const definition of DEFINITIONS) {
    const tool = upstream.get(definition.name)
    assert.ok(tool, `the MCP server no longer exposes ${definition.name}; update dsh/tools.js`)
    const ours = definition.parameters.properties ?? {}
    const theirs = tool.inputSchema?.properties ?? {}
    const requiredUpstream = tool.inputSchema?.required ?? []
    for (const [name, spec] of Object.entries(ours)) {
      assert.ok(name in theirs, `${definition.name} passes "${name}", which the MCP tool does not accept`)
      assert.equal(
        requiredUpstream.includes(name),
        (definition.parameters.required ?? []).includes(name),
        `${definition.name}."${name}" disagrees with the MCP tool on whether it is required`,
      )
      if (Array.isArray(spec.enum)) {
        assert.deepEqual(
          [...spec.enum].sort(),
          [...(theirs[name].enum ?? [])].sort(),
          `${definition.name}."${name}" enum drifted from the MCP tool`,
        )
      }
    }
  }
})

test('an upstream tool is exposed deliberately or not at all', { timeout: 60000 }, async (t) => {
  const exposed = new Set(DEFINITIONS.map((definition) => definition.name))
  const unexposed = (await bridgeFor(t).listTools()).map((tool) => tool.name).filter((name) => !exposed.has(name))
  assert.deepEqual(
    unexposed,
    [],
    `the MCP server gained ${unexposed.join(', ')}; expose it in dsh/tools.js or document why it stays CLI-only`,
  )
})
