/**
 * Tests for the board server supervisor: it starts the project's own board,
 * notices one that already runs, and stops only what it started.
 *
 * A random high port keeps the tests away from a board the user is running.
 *
 * Run with: node --test "dsh/tests/*.test.mjs"
 */
import assert from 'node:assert/strict'
import { cpSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { BoardServer, probeBoard } from '../board.js'

const KIT_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const PYTHON = process.env.ROADMAP_KIT_PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3')

/** A port unlikely to collide with a running board. */
function freeishPort() {
  return 14000 + Math.floor(Math.random() * 2000)
}

/**
 * Start a board on a free port, retrying with another port when the first pick
 * turns out to be taken. CI machines are shared; a busy port is not a defect.
 * @param {object} options - Board options without `port`.
 * @param {number} [attempts] - How many ports to try.
 * @returns {Promise<{server: BoardServer, started: object, port: number}>} The server and its start result.
 */
async function startOnFreePort(options, attempts = 3) {
  let lastError
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const port = freeishPort()
    const server = new BoardServer({ ...options, port })
    try {
      const started = await server.start()
      return { server, started, port }
    } catch (error) {
      lastError = error
      server.stop()
    }
  }
  throw lastError
}

test('the board starts, answers, and is reused by a second server', { timeout: 60000 }, async (t) => {
  const project = mkdtempSync(path.join(tmpdir(), 'roadmap-board-'))
  cpSync(path.join(KIT_ROOT, 'example'), project, { recursive: true })
  const options = {
    pythonPath: PYTHON,
    scriptPath: path.join(KIT_ROOT, 'roadmap', 'serve.py'),
    root: project,
    logger: {},
  }
  t.after(() => rmSync(project, { recursive: true, force: true }))

  const { server, started, port } = await startOnFreePort(options)
  t.after(() => server.stop())

  assert.deepEqual(started, { reused: false, url: server.url })
  assert.equal(await probeBoard(port), true)

  // A second supervisor must adopt the running board, not start a rival one.
  const second = new BoardServer({ ...options, port, root: null })
  const adopted = await second.start()
  assert.equal(adopted.reused, true)
  second.stop()
  assert.equal(await probeBoard(port), true, 'the adopter stopped nothing it did not start')

  server.stop()
  const deadline = Date.now() + 10000
  while (await probeBoard(port)) {
    if (Date.now() > deadline) break
    await new Promise((resolve) => setTimeout(resolve, 100))
  }
  assert.equal(await probeBoard(port), false, 'the owner stopped the board it started')
})

test('a port held by a foreign page is not adopted', { timeout: 30000 }, async (t) => {
  const http = await import('node:http')
  const port = freeishPort()
  const fake = http.createServer((_request, response) => {
    response.writeHead(200, { 'content-type': 'text/html' })
    response.end('<html><body>not a board</body></html>')
  })
  await new Promise((resolve) => fake.listen(port, '127.0.0.1', resolve))
  t.after(() => fake.close())

  assert.equal(await probeBoard(port), false, 'a page without the board token is not a board')
})
