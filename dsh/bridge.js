/**
 * A very small MCP stdio client, used only by the DeepSeek Harness adapter.
 *
 * Why a proxy instead of re-implementing the roadmap in JavaScript: every gate
 * (blocked needs a re-open condition, done needs machine-checkable evidence, a
 * landing advances statuses) lives in roadmap/mcp_server.py and its callers.
 * Speaking JSON-RPC to that process keeps exactly one implementation, so a tool
 * added upstream shows up here without touching JavaScript.
 *
 * Current behaviour: one long-lived child per project root, started on the first
 * tool call, newline-delimited JSON-RPC on its stdio, a per-request timeout, and
 * automatic replacement of a child that exited. Nothing is retried: a failed
 * call returns its error to the model instead of being replayed.
 *
 * @module dsh/bridge
 */
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'

/** MCP revision this client asks for; the server falls back to an older one it supports. */
const PROTOCOL_VERSION = '2025-06-18'
/** How much of the server's stderr is kept for diagnostics. */
const STDERR_TAIL = 4096
/** Timeout for the initialize handshake, which also imports the Python modules. */
const HANDSHAKE_TIMEOUT_MS = 30000

/**
 * Turn one MCP tools/call result into the text a DeepSeek Harness tool returns.
 * @param {object} result - The JSON-RPC result object.
 * @param {string} tool - Tool name, for the error message.
 * @returns {string} Concatenated text content, or the structured value as JSON.
 */
function resultText(result, tool) {
  const content = Array.isArray(result?.content) ? result.content : []
  const text = content
    .filter((part) => typeof part?.text === 'string')
    .map((part) => part.text)
    .join('\n')
    .trim()
  if (result?.isError) {
    throw new Error(text || `roadmap-kit: ${tool} failed inside the roadmap MCP server`)
  }
  if (text !== '') return text
  if (result?.structuredContent !== undefined) return JSON.stringify(result.structuredContent)
  return ''
}

/**
 * One stdio connection to `python roadmap/mcp_server.py --root <root>`.
 */
export class RoadmapBridge {
  #child = null
  #reader = null
  #pending = new Map()
  #nextId = 0
  #starting = null
  #stderr = ''
  #dead = false

  /**
   * @param {object} options - Connection settings.
   * @param {string} options.pythonPath - Interpreter that runs the server.
   * @param {string} options.serverPath - Absolute path to roadmap/mcp_server.py.
   * @param {string} options.root - Project root passed as --root.
   * @param {number} [options.timeoutMs] - Per-call timeout.
   * @param {string} [options.clientName] - Reported in initialize.
   * @param {string} [options.clientVersion] - Reported in initialize.
   */
  constructor(options) {
    this.pythonPath = options.pythonPath
    this.serverPath = options.serverPath
    this.root = options.root
    this.timeoutMs = Number.isFinite(options.timeoutMs) && options.timeoutMs > 0 ? options.timeoutMs : 60000
    this.clientName = options.clientName ?? 'dsh-roadmap-kit'
    this.clientVersion = options.clientVersion ?? '0.0.0'
    /** Populated by the handshake; useful in logs, never required. */
    this.serverInfo = null
  }

  /** True once this bridge can no longer serve calls (child exited or disposed). */
  get dead() {
    return this.#dead
  }

  /**
   * Call one MCP tool and return its text content.
   * @param {string} tool - Raw MCP tool name, e.g. `roadmap_board`.
   * @param {object} args - Arguments matching that tool's input schema.
   * @param {AbortSignal} [signal] - Cancellation from the tool execution.
   * @returns {Promise<string>} Tool text, or empty string for an empty result.
   */
  async call(tool, args, signal) {
    if (this.#dead) throw new Error('roadmap-kit: the MCP connection for this project is closed; retry the call')
    this.#starting ??= this.#start()
    await this.#starting
    const result = await this.#request('tools/call', { name: tool, arguments: args ?? {} }, this.timeoutMs, signal)
    return resultText(result, tool)
  }

  /**
   * List the tools the server currently exposes.
   * @param {AbortSignal} [signal] - Cancellation for the lookup.
   * @returns {Promise<object[]>} Tool descriptors (`name`, `description`, `inputSchema`).
   */
  async listTools(signal) {
    if (this.#dead) throw new Error('roadmap-kit: the MCP connection for this project is closed; retry the call')
    this.#starting ??= this.#start()
    await this.#starting
    const result = await this.#request('tools/list', {}, this.timeoutMs, signal)
    return Array.isArray(result?.tools) ? result.tools : []
  }

  /** Stop the child process and reject anything still waiting. */
  dispose() {
    if (this.#dead && this.#child === null) return
    this.#dead = true
    this.#failAll(new Error('roadmap-kit: the plugin was unloaded'))
    try {
      this.#reader?.close()
    } catch {
      // The reader can already be closed when the child died first.
    }
    const child = this.#child
    this.#child = null
    this.#reader = null
    try {
      child?.kill()
    } catch {
      // Killing an already exited child is not an error worth reporting.
    }
  }

  async #start() {
    const child = spawn(this.pythonPath, [this.serverPath, '--root', this.root], {
      cwd: this.root,
      stdio: ['pipe', 'pipe', 'pipe'],
      windowsHide: true,
    })
    this.#child = child

    child.on('error', (error) => {
      this.#dead = true
      this.#failAll(new Error(`roadmap-kit: could not start "${this.pythonPath}" (${error.message}). Set config.pythonPath or ROADMAP_KIT_PYTHON.`))
    })
    child.on('exit', (code, signal) => {
      if (this.#child !== child) return
      this.#dead = true
      const reason = code === null ? signal : code
      const detail = this.#stderrTail()
      // An idle exit is not an error: it only matters if a call was in flight.
      if (this.#pending.size > 0 || code !== 0) {
        this.#failAll(new Error(`roadmap-kit: roadmap/mcp_server.py stopped (${reason}).${detail}`))
      }
    })
    child.stderr.setEncoding('utf8')
    child.stderr.on('data', (chunk) => {
      this.#stderr = (this.#stderr + chunk).slice(-STDERR_TAIL)
    })
    this.#reader = createInterface({ input: child.stdout })
    this.#reader.on('line', (line) => this.#dispatch(line))

    const init = await this.#request('initialize', {
      protocolVersion: PROTOCOL_VERSION,
      capabilities: {},
      clientInfo: { name: this.clientName, version: this.clientVersion },
    }, HANDSHAKE_TIMEOUT_MS)
    this.serverInfo = init?.serverInfo ?? null
    this.#write({ jsonrpc: '2.0', method: 'notifications/initialized' })
  }

  #request(method, params, timeoutMs, signal) {
    const child = this.#child
    if (child === null || child.stdin.destroyed) {
      return Promise.reject(new Error('roadmap-kit: the MCP connection is not running'))
    }
    const id = ++this.#nextId
    return new Promise((resolve, reject) => {
      const entry = { ok: null, fail: null, timer: null, signal, onAbort: null }
      const settle = () => {
        this.#pending.delete(id)
        if (entry.timer !== null) clearTimeout(entry.timer)
        if (entry.onAbort !== null && signal) signal.removeEventListener('abort', entry.onAbort)
      }
      entry.ok = (value) => {
        settle()
        resolve(value)
      }
      entry.fail = (error) => {
        settle()
        reject(error)
      }
      this.#pending.set(id, entry)
      entry.timer = setTimeout(() => {
        entry.fail(new Error(`roadmap-kit: ${method} timed out after ${timeoutMs} ms.${this.#stderrTail()}`))
      }, timeoutMs)
      if (signal) {
        entry.onAbort = () => {
          const error = new Error(`roadmap-kit: ${method} was cancelled`)
          error.name = 'AbortError'
          entry.fail(error)
        }
        if (signal.aborted) {
          entry.onAbort()
          return
        }
        signal.addEventListener('abort', entry.onAbort, { once: true })
      }
      this.#write({ jsonrpc: '2.0', id, method, params }, (error) => {
        if (error instanceof Error) entry.fail(error)
      })
    })
  }

  #write(message, onError) {
    const child = this.#child
    if (child === null) return
    try {
      child.stdin.write(`${JSON.stringify(message)}\n`, (error) => onError?.(error ?? null))
    } catch (error) {
      onError?.(error)
    }
  }

  #dispatch(line) {
    const trimmed = line.trim()
    if (trimmed === '') return
    let message
    try {
      message = JSON.parse(trimmed)
    } catch {
      // A stray line on stdout is not valid JSON-RPC; keep it out of the protocol.
      return
    }
    if (message.id === undefined || message.id === null) return // notifications carry no id
    const entry = this.#pending.get(message.id)
    if (entry === undefined) return
    if (message.error) {
      const code = message.error.code === undefined ? '' : ` [${message.error.code}]`
      entry.fail(new Error(`roadmap-kit:${code} ${message.error.message ?? 'the MCP server rejected the call'}`))
      return
    }
    entry.ok(message.result)
  }

  #failAll(error) {
    for (const entry of [...this.#pending.values()]) entry.fail(error)
    this.#pending.clear()
  }

  #stderrTail() {
    const tail = this.#stderr.trim()
    return tail === '' ? '' : `\nServer stderr:\n${tail}`
  }
}

/**
 * Bridges keyed by project root, so two projects in two Sessions never share a
 * server process and a single project pays one Python start-up per Harness run.
 */
export class BridgePool {
  #bridges = new Map()

  /**
   * @param {object} options - Passed to every RoadmapBridge (plus the per-call root).
   */
  constructor(options) {
    this.options = options
  }

  /**
   * Call a tool in the server that serves one project.
   * @param {string} root - Absolute project root.
   * @param {string} tool - Raw MCP tool name.
   * @param {object} args - Tool arguments.
   * @param {AbortSignal} [signal] - Cancellation from the tool execution.
   * @returns {Promise<string>} Tool text.
   */
  async call(root, tool, args, signal) {
    let bridge = this.#bridges.get(root)
    if (bridge === undefined || bridge.dead) {
      bridge = new RoadmapBridge({ ...this.options, root })
      this.#bridges.set(root, bridge)
    }
    try {
      return await bridge.call(tool, args, signal)
    } catch (error) {
      if (bridge.dead) this.#bridges.delete(root)
      throw error
    }
  }

  /** Stop every child process; called when the plugin unloads. */
  disposeAll() {
    for (const bridge of this.#bridges.values()) bridge.dispose()
    this.#bridges.clear()
  }
}
