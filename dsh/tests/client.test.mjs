/**
 * Structural tests for the browser half. There is no DOM here: React is a stub
 * that records elements, so these assert what the module registers and what the
 * components would render — the parts a slot API mistake would break — while the
 * visual result stays a thing only the running app can show.
 *
 * Run with: node --test "dsh/tests/*.test.mjs"
 */
import assert from 'node:assert/strict'
import test from 'node:test'

/** Just enough React to inspect a component's tree. */
const react = {
  createElement: (type, props, ...children) => ({ type, props: { ...(props ?? {}), children } }),
}

/** The module is loaded once: a second import would be served from the cache. */
let loaded = null

/**
 * Load the module the way the browser loader does.
 * @returns {Promise<{captured: object, module: object}>} The loader registration and
 *   the object its factory returned.
 */
async function loadModule() {
  if (loaded !== null) return loaded
  let captured = null
  globalThis.window = { __ModuleLoader__: { load: (spec) => { captured = spec } } }
  try {
    await import('../client.js')
  } finally {
    delete globalThis.window
  }
  assert.ok(captured, 'the module registers itself with the loader')
  const module = captured.factory((name) => {
    if (name === 'react') return react
    throw new Error(`unexpected require: ${name}`)
  })
  loaded = { captured, module }
  return loaded
}

/** A client context that records every registration. */
function fakeClient() {
  const tabTypes = []
  const slots = []
  const opened = []
  const ctx = {
    logger: { warn() {} },
    inject(_deps, callback) {
      return callback({
        sidebarRight: { openTab: (kind) => opened.push(kind) },
        sidebarRightTabs: {
          register: (definition) => {
            tabTypes.push(definition)
            return () => {}
          },
        },
      })
    },
    slots: {
      inject: (_name, factory) => factory(),
      register: (options, component) => {
        slots.push({ options, component })
        return () => {}
      },
    },
  }
  return { ctx, tabTypes, slots, opened }
}

test('the client registers one tab type, its body and an opener', async () => {
  const { captured, module } = await loadModule()
  assert.equal(captured.id, 'dsh-roadmap-kit')
  assert.ok(module.inject.includes('slots'))

  const client = fakeClient()
  module.apply(client.ctx)

  assert.equal(client.tabTypes.length, 1, 'exactly one tab type')
  const [tab] = client.tabTypes
  assert.equal(tab.id, 'dsh-roadmap-kit')
  assert.equal(tab.kind, 'dsh-roadmap-kit')
  assert.equal(tab.title(), 'Roadmap')
  assert.equal(tab.guide.length, 1, 'the + control lists it')

  const body = client.slots.find((entry) => entry.options.name === 'sidebar.right.pane.tab')
  assert.ok(body, 'the tab body is registered')
  assert.equal(body.options.key, 'dsh-roadmap-kit', 'the body registers under the type id')

  const tree = body.component()
  const [iframe] = tree.props.children
  assert.equal(iframe.type, 'iframe')
  assert.equal(iframe.props.src, 'http://127.0.0.1:1422/')
  assert.equal(iframe.props.title, 'Roadmap board')

  const dock = client.slots.find((entry) => entry.options.name === 'conversation.composer.dock')
  assert.ok(dock, 'the opener button is registered')
  const button = dock.component()
  assert.equal(button.type, 'button')
  button.props.onClick()
  assert.deepEqual(client.opened, ['dsh-roadmap-kit'], 'the button opens this tab kind')
})

test('a build without these seats degrades instead of throwing', async () => {
  const { module } = await loadModule()
  const broken = {
    logger: { warn() {} },
    inject() {
      throw new Error('no sidebar')
    },
    slots: {
      inject() {
        throw new Error('no slots')
      },
    },
  }
  assert.doesNotThrow(() => module.apply(broken))
})
