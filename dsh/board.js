/**
 * The board server: the one piece of roadmap-kit that already has a user
 * interface, hosted by the plugin so the Web panel has something to frame.
 *
 * roadmap/serve.py binds 127.0.0.1, serves one page per project with a per-process
 * write token, and is the project's own kanban. Rather than reimplement that
 * board in React (and re-implement its gating), the plugin starts it and the
 * client panel embeds it. One process per profile: a second profile finds the
 * first one's server and reuses it.
 *
 * Nothing here decides what a project is: serve.py reads projects.json, or the
 * --root this row configures, exactly as the CLI does.
 *
 * @module dsh/board
 */
import { spawn } from 'node:child_process'
import http from 'node:http'

/** The board's own default port; the client panel embeds this URL. */
export const DEFAULT_BOARD_PORT = 1422

/** How long the server gets to answer before the plugin reports a failure. */
const STARTUP_TIMEOUT_MS = 15000

/**
 * Ask whether a roadmap board already answers on a port.
 *
 * A board page carries `<meta name="board-token">`; anything else on the port is
 * not ours, and reusing it would frame an unrelated page.
 * @param {number} port - TCP port on 127.0.0.1.
 * @param {number} [timeoutMs] - Per-attempt timeout.
 * @returns {Promise<boolean>} True when a board answers.
 */
export function probeBoard(port, timeoutMs = 800) {
  return new Promise((resolve) => {
    const request = http.get({ host: '127.0.0.1', port, path: '/', timeout: timeoutMs }, (response) => {
      let body = ''
      response.setEncoding('utf8')
      response.on('data', (chunk) => {
        body += chunk
        if (body.length > 8192) response.destroy()
      })
      response.on('end', () => resolve(response.statusCode === 200 && body.includes('name="board-token"')))
      response.on('error', () => resolve(false))
    })
    request.on('timeout', () => {
      request.destroy()
      resolve(false)
    })
    request.on('error', () => resolve(false))
  })
}

/**
 * Supervises one `roadmap/serve.py` child for this profile.
 */
export class BoardServer {
  #child = null
  #owned = false

  /**
   * @param {object} options - Server settings.
   * @param {string} options.pythonPath - Interpreter that runs serve.py.
   * @param {string} options.scriptPath - Absolute path to roadmap/serve.py.
   * @param {number} options.port - Port to bind (1422 by default).
   * @param {string|null} [options.root] - Project root passed as --root; omit for the registry.
   * @param {object} [options.logger] - Cordis logger.
   */
  constructor({ pythonPath, scriptPath, port, root = null, logger }) {
    this.pythonPath = pythonPath
    this.scriptPath = scriptPath
    this.port = port
    this.root = root
    this.logger = logger
  }

  /** The URL the panel frames. */
  get url() {
    return `http://127.0.0.1:${this.port}/`
  }

  /**
   * Start the server unless a board already answers on the port.
   * @returns {Promise<{reused: boolean, url: string}>} How the board is available.
   */
  async start() {
    if (await probeBoard(this.port)) {
      this.#owned = false
      return { reused: true, url: this.url }
    }
    const args = [this.scriptPath, '--port', String(this.port), '--no-open']
    if (this.root !== null) args.push('--root', this.root)
    const child = spawn(this.pythonPath, args, {
      cwd: this.root ?? process.cwd(),
      stdio: ['ignore', 'ignore', 'pipe'],
      windowsHide: true,
    })
    this.#child = child
    this.#owned = true

    let stderr = ''
    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk) => {
      stderr = (stderr + chunk).slice(-4096)
    })
    let exited = false
    child.on('exit', (code) => {
      exited = true
      if (this.#owned) this.logger?.warn?.(`roadmap-kit: board server exited (${code})`)
    })

    const deadline = Date.now() + STARTUP_TIMEOUT_MS
    for (;;) {
      if (await probeBoard(this.port, 500)) return { reused: false, url: this.url }
      if (exited) throw new Error(`the board server exited before it answered: ${stderr.trim() || 'no output'}`)
      if (Date.now() > deadline) {
        this.stop()
        throw new Error(`the board server did not answer on port ${this.port} within ${STARTUP_TIMEOUT_MS} ms${stderr.trim() ? `: ${stderr.trim()}` : ''}`)
      }
      await new Promise((resolve) => setTimeout(resolve, 200))
    }
  }

  /** Stop the server, but only when this plugin started it. */
  stop() {
    const child = this.#child
    if (!this.#owned || child === null) return
    this.#owned = false
    this.#child = null
    try {
      child.kill()
    } catch {
      // Already exited: nothing to stop.
    }
  }
}
