/**
 * dsh-roadmap-kit: roadmap-kit as a DeepSeek Harness plugin.
 *
 * The plugin contributes two things and nothing else:
 *   1. seven native tools that proxy roadmap/mcp_server.py for the Session's own
 *      project (the MCP server stays the single implementation of the gates);
 *   2. the roadmap-kit skill, registered in memory from skills/roadmap-kit/SKILL.md,
 *      so the workflow arrives with the plugin instead of a per-agent install.
 *
 * What this buys over adding the MCP server by hand: the project root follows the
 * Session's directory, so one install serves every repository, and a project
 * without docs/roadmap/ answers with an actionable error instead of a dead server.
 *
 * @module dsh-roadmap-kit
 */
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { BoardServer, DEFAULT_BOARD_PORT } from './board.js'
import { BridgePool } from './bridge.js'
import { missingProjectMessage, resolveProject } from './project.js'
import { createToolDefinitions } from './tools.js'
import { DEFAULT_WRITE_TOOLS, TouchTracker } from './touches.js'

/** Absolute package root; roadmap/ and skills/ are read from here. */
export const PACKAGE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

/** The skill this plugin registers, read from the repository copy. */
const SKILL_PATH = path.join(PACKAGE_ROOT, 'skills', 'roadmap-kit', 'SKILL.md')

/**
 * Appended to the registered skill only: what this plugin already does, so the
 * model spends its turn on the work instead of repeating the bookkeeping.
 */
const PLUGIN_NOTE = `

## In this profile

The DeepSeek Harness plugin records touched files and lands them at the end of a
turn by itself. Call \`roadmap_landing\` only to report a test conclusion or to
declare \`completed\` items, and you may read \`roadmap_board\` at any time.
`

/** Tools hidden when config.readOnly is set. */
const WRITE_TOOLS = new Set(['roadmap_create_item', 'roadmap_set_status', 'roadmap_landing'])

/** Row id this bundle inserts; also the plugin name Cordis reports. */
export const name = 'roadmap-kit'

/** The tool registry must exist before the plugin can register into it. */
export const inject = ['tools']

/**
 * Register the tools and the skill for one plugin instance.
 * @param {object} ctx - Cordis context with `tools` injected.
 * @param {object} [config] - The row's config; unknown fields are ignored.
 */
export function apply(ctx, config = {}) {
  const options = resolveOptions(config)
  const pool = new BridgePool(options)

  const call = async (tool, args, exec) => {
    const project = await resolveProject({
      ctx,
      root: options.root,
      agent: exec.agent,
      signal: exec.signal,
    })
    if (project.root === null) throw new Error(missingProjectMessage(project.cwd))
    return pool.call(project.root, tool, args, exec.signal)
  }

  const registered = []
  for (const definition of createToolDefinitions({ call, timeoutMs: options.timeoutMs })) {
    if (options.readOnly && WRITE_TOOLS.has(definition.name)) continue
    ctx.tools.register(definition)
    registered.push(definition.name)
  }

  const board = startBoard(ctx, options)
  if (board !== null) ctx.effect(() => () => board.stop(), 'roadmap-kit board')

  const tracker = createTracker(ctx, options, pool)
  if (tracker !== null) {
    // The Harness contains listener failures; the casts keep a bug here from
    // reaching the turn that triggered it.
    ctx.on('tools/result', (exec, result) => {
      try {
        tracker.onToolResult(exec, result)
      } catch (error) {
        ctx.logger?.warn?.(`roadmap-kit: touch tracking failed: ${error.message}`)
      }
    })
    ctx.on('session/event', (session, event) => {
      try {
        tracker.onSessionEvent(session, event)
      } catch (error) {
        ctx.logger?.warn?.(`roadmap-kit: landing failed: ${error.message}`)
      }
    })
  }

  registerSkill(ctx)

  ctx.logger?.info?.(
    `roadmap-kit: ${registered.length} tools registered (${options.readOnly ? 'read-only' : 'read-write'}), `
      + `touches ${tracker === null ? 'off' : options.autoLand ? 'on (lands at turn end)' : 'on (record only)'}, `
      + `server ${options.serverPath}`,
  )

  // Children live as long as the plugin row does; a reload replaces them.
  ctx.effect(() => () => pool.disposeAll(), 'roadmap-kit bridges')
}

/**
 * Start the board server the Web panel frames, or null when the row disables it.
 *
 * Failure is a warning, not a failed activation: the tools work without a board,
 * and a profile without a roadmap has nothing to show yet.
 * @param {object} ctx - Cordis context of the plugin.
 * @param {object} options - Resolved plugin options.
 * @returns {BoardServer|null} The server handle, or null when disabled.
 */
function startBoard(ctx, options) {
  if (!options.board) return null
  // serve.py serves either the registry beside it or the --root this row names.
  // An npm-installed package cannot carry a registry (it is read-only), so without
  // boardRoot there is nothing to show; say so once instead of failing every load.
  const registry = path.join(PACKAGE_ROOT, 'projects.json')
  if (options.boardRoot === null && !existsSync(registry)) {
    ctx.logger?.info?.('roadmap-kit: board panel needs config.boardRoot (or a projects.json next to the package); not starting it')
    return null
  }
  const server = new BoardServer({
    pythonPath: options.pythonPath,
    scriptPath: path.join(PACKAGE_ROOT, 'roadmap', 'serve.py'),
    port: options.boardPort,
    root: options.boardRoot,
    logger: ctx.logger,
  })
  server.start()
    .then((result) => {
      ctx.logger?.info?.(`roadmap-kit: board ${result.reused ? 'already running' : 'started'} at ${result.url}`)
    })
    .catch((error) => {
      ctx.logger?.warn?.(`roadmap-kit: board not started (${error.message}); the panel will be empty`)
    })
  return server
}

/**
 * Build the session tracker, or null when there is nothing to track.
 *
 * Read-only means "writes nothing", and both halves of tracking write into the
 * repository, so read-only also turns tracking off rather than half-enabling it.
 * @param {object} ctx - Cordis context of the plugin.
 * @param {object} options - Resolved plugin options.
 * @param {import('./bridge.js').BridgePool} pool - Bridges, one per project root.
 * @returns {TouchTracker|null} The tracker, or null when tracking is off.
 */
function createTracker(ctx, options, pool) {
  if (options.readOnly || !options.touches) return null
  return new TouchTracker({
    writeTools: new Set(options.writeTools),
    autoLand: options.autoLand,
    logger: ctx.logger,
    land: (root, args) => pool.call(root, 'roadmap_landing', args),
  })
}

/**
 * Normalize the row's config into concrete settings.
 * @param {object} config - Raw row config from cordis.patch.yml.
 * @returns {{pythonPath: string, serverPath: string, root: string|null,
 *   timeoutMs: number, readOnly: boolean, touches: boolean, autoLand: boolean,
 *   writeTools: string[]}} Resolved options.
 */
function resolveOptions(config) {
  const pythonPath = nonEmpty(config.pythonPath)
    ?? nonEmpty(process.env.ROADMAP_KIT_PYTHON)
    ?? (process.platform === 'win32' ? 'python' : 'python3')
  const serverPath = path.resolve(nonEmpty(config.serverPath) ?? path.join(PACKAGE_ROOT, 'roadmap', 'mcp_server.py'))
  const configuredRoot = nonEmpty(config.root)
  const timeoutMs = Number.isFinite(config.timeoutMs) && config.timeoutMs > 0 ? config.timeoutMs : 60000
  const writeTools = Array.isArray(config.writeTools)
    && config.writeTools.length > 0
    && config.writeTools.every((name) => typeof name === 'string' && name.trim() !== '')
    ? config.writeTools
    : DEFAULT_WRITE_TOOLS
  const boardPort = Number.isInteger(config.boardPort) && config.boardPort > 0 && config.boardPort < 65536
    ? config.boardPort
    : DEFAULT_BOARD_PORT
  const boardRoot = nonEmpty(config.boardRoot)
  return {
    pythonPath,
    serverPath,
    root: configuredRoot === null ? null : path.resolve(configuredRoot),
    timeoutMs,
    readOnly: config.readOnly === true,
    touches: config.touches !== false,
    autoLand: config.autoLand !== false,
    writeTools,
    board: config.board !== false,
    boardPort,
    boardRoot: boardRoot === null ? null : path.resolve(boardRoot),
  }
}

/**
 * Read a trimmed non-empty string, or null.
 * @param {unknown} value - Candidate value from config or the environment.
 * @returns {string|null} The value, or null when it is not usable.
 */
function nonEmpty(value) {
  if (typeof value !== 'string') return null
  const trimmed = value.trim()
  return trimmed === '' ? null : trimmed
}

/**
 * Register the bundled skill so the workflow is available without install.py.
 *
 * Skills are optional in a profile, and the registry may load after this row:
 * when the context can defer on a service, wait for it instead of racing it.
 * @param {object} ctx - Cordis context of the plugin.
 */
function registerSkill(ctx) {
  if (typeof ctx.inject === 'function') {
    // Runs once the skills registry is available; never runs when the profile has none.
    ctx.inject(['skills'], (scoped) => registerSkillNow(scoped))
    return
  }
  registerSkillNow(ctx)
}

/**
 * Register the skill against a context that is known to have the registry.
 * @param {object} ctx - Cordis context with `skills` available.
 */
function registerSkillNow(ctx) {
  const skills = ctx.get?.('skills')
  if (!skills || typeof skills.register !== 'function') {
    ctx.logger?.debug?.('roadmap-kit: no skill registry in this profile; skill not registered')
    return
  }
  try {
    const { description, content } = splitFrontmatter(readFileSync(SKILL_PATH, 'utf8'))
    if (description === '' || content === '') {
      ctx.logger?.warn?.(`roadmap-kit: ${SKILL_PATH} has no usable frontmatter; skill not registered`)
      return
    }
    skills.register({
      name: 'roadmap-kit',
      description,
      // The file stays harness-neutral; only the registered copy says what this
      // plugin does on its own, so the model does not duplicate automatic work.
      content: content + PLUGIN_NOTE,
      invocation: { modelInvocable: true, userInvocable: true },
    })
  } catch (error) {
    ctx.logger?.warn?.(`roadmap-kit: skill not registered: ${error.message}`)
  }
}

/**
 * Split a SKILL.md into its frontmatter description and its body.
 * @param {string} raw - File contents.
 * @returns {{description: string, content: string}} Parsed parts; empty on a
 *   malformed header, which the caller reports and skips.
 */
export function splitFrontmatter(raw) {
  // A Windows checkout (core.autocrlf) delivers CRLF, and the marker check below
  // compares against LF: normalize first or the skill silently never registers.
  const text = raw.replace(/^\uFEFF/, '').replace(/\r\n/g, '\n')
  if (!text.startsWith('---\n')) return { description: '', content: '' }
  const end = text.indexOf('\n---', 4)
  if (end === -1) return { description: '', content: '' }
  const front = text.slice(4, end)
  const content = text.slice(end + 4).replace(/^[\r\n]+/, '')
  const match = front.match(/^description:\s*(.+)$/m)
  return { description: match === null ? '' : match[1].trim(), content }
}
