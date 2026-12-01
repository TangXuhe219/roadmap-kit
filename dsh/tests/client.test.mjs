/**
 * Structural tests for the browser half. There is no DOM here: React is a stub
 * that records elements, so these assert what the module registers and what the
 * button does — the parts a wrong slot or navigation call would break.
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
    await import('../../lib/client.js')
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

/** A client context that records every registration and navigation. */
function fakeClient() {
  const slots = []
  const opened = []
  const ctx = {
    logger: { warn() {} },
    inject(_deps, callback) {
      return callback({
        sidebarRight: { openTab: (kind, options) => opened.push({ kind, options }) },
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
  return { ctx, slots, opened }
}

test('the module registers one composer button', async () => {
  const { captured, module } = await loadModule()
  assert.equal(captured.id, 'dsh-roadmap-kit')
  assert.ok(module.inject.includes('slots'))

  const client = fakeClient()
  module.apply(client.ctx)

  assert.equal(client.slots.length, 1)
  assert.equal(client.slots[0].options.name, 'conversation.composer.dock')
  assert.equal(client.slots[0].options.id, 'dsh-roadmap-kit.open')
})

test('the button opens the built-in browser on the board URL', async () => {
  const { module } = await loadModule()
  const client = fakeClient()
  module.apply(client.ctx)

  const button = client.slots[0].component()
  assert.equal(button.type, 'button')
  assert.deepEqual(button.props.children, ['Roadmap'])
  button.props.onClick()

  assert.deepEqual(client.opened, [{
    kind: 'browser',
    options: { params: { url: 'http://127.0.0.1:1422/' } },
  }])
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
