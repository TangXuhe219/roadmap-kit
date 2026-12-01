/**
 * Tests for the plugin entry point without a Harness: `apply` only needs the
 * handful of Context members it uses, so a fake context exercises registration,
 * the read-only switch, the skill hand-off and the no-roadmap error.
 *
 * Run with: node --test "dsh/tests/*.test.mjs"
 */
import assert from 'node:assert/strict'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { apply, splitFrontmatter } from '../index.js'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const KIT_ROOT = path.resolve(HERE, '..', '..')
const EXAMPLE = path.join(KIT_ROOT, 'example')

/**
 * A Context stub carrying only what dsh/index.js touches.
 * @param {string} cwd - Directory the fake Session works in.
 * @returns {{ctx: object, tools: Map<string, object>, skills: object[], dispose: () => void}}
 *   The stub plus the registrations it collected.
 */
function fakeContext(cwd) {
  const tools = new Map()
  const skills = []
  const disposers = []
  const listeners = new Map()
  const ctx = {
    tools: { register: (definition) => tools.set(definition.name, definition) },
    listeners,
    on(event, handler) {
      const handlers = listeners.get(event) ?? []
      handlers.push(handler)
      listeners.set(event, handlers)
      return () => {}
    },
    logger: { info() {}, warn() {}, debug() {} },
    get(name) {
      if (name === 'workingDirectory') return { ensure: async () => cwd }
      if (name === 'skills') return { register: (skill) => skills.push(skill) }
      return undefined
    },
    effect(execute) {
      disposers.push(execute())
    },
  }
  return { ctx, tools, skills, dispose: () => disposers.forEach((fn) => fn()) }
}

test('registers the seven roadmap tools and the skill', async (t) => {
  const session = fakeContext(EXAMPLE)
  apply(session.ctx, { board: false })
  t.after(session.dispose)

  assert.deepEqual([...session.tools.keys()], [
    'roadmap_board',
    'roadmap_check',
    'roadmap_next_id',
    'roadmap_touch',
    'roadmap_create_item',
    'roadmap_set_status',
    'roadmap_landing',
  ])
  // Touch tracking listens on the Harness event stream; both halves must be wired.
  assert.deepEqual([...session.ctx.listeners.keys()].sort(), ['session/event', 'tools/result'])
  assert.equal(session.skills.length, 1)
  assert.equal(session.skills[0].name, 'roadmap-kit')
  assert.ok(session.skills[0].description.length > 20, 'the skill keeps its frontmatter description')
  assert.match(session.skills[0].content, /roadmap is code/i)
})

test('frontmatter parses the same with CRLF and a BOM', () => {
  const lf = '---\nname: roadmap-kit\ndescription: Drive a roadmap.\n---\n\nBody here.\n'
  const crlf = lf.replace(/\n/g, '\r\n')
  assert.deepEqual(splitFrontmatter(lf), splitFrontmatter(crlf))
  assert.equal(splitFrontmatter('\uFEFF' + crlf).description, 'Drive a roadmap.')
  assert.equal(splitFrontmatter(crlf).content, 'Body here.\n')
})

test('readOnly hides the three write tools', (t) => {
  const session = fakeContext(EXAMPLE)
  apply(session.ctx, { board: false, readOnly: true })
  t.after(session.dispose)
  assert.deepEqual([...session.tools.keys()], [
    'roadmap_board',
    'roadmap_check',
    'roadmap_next_id',
    'roadmap_touch',
  ])
  assert.equal(session.ctx.listeners.size, 0, 'read-only writes nothing, so nothing listens')
})

test('a board call resolves the project from the Session directory', { timeout: 60000 }, async (t) => {
  const session = fakeContext(path.join(EXAMPLE, 'src'))
  apply(session.ctx, { board: false })
  t.after(session.dispose)
  const text = await session.tools.get('roadmap_board').execute({}, { agent: { id: 'test-agent' } })
  const parsed = JSON.parse(text)
  assert.ok(parsed.items.length > 0)
})

test('a project without a roadmap fails with an actionable message', async (t) => {
  // A fresh temporary directory has no roadmap marker above it either.
  const session = fakeContext(mkdtempSync(path.join(tmpdir(), 'roadmap-kit-noroad-')))
  apply(session.ctx, { board: false })
  t.after(session.dispose)
  await assert.rejects(
    () => session.tools.get('roadmap_check').execute({}, { agent: { id: 'test-agent' } }),
    /no docs\/roadmap\/tracks\.json found from .* upward/,
  )
})