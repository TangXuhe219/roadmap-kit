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
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { BridgePool } from './bridge.js'
import { missingProjectMessage, resolveProject } from './project.js'
import { createToolDefinitions } from './tools.js'

/** Absolute package root; roadmap/ and skills/ are read from here. */
export const PACKAGE_ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')

/** The skill this plugin registers, read from the repository copy. */
const SKILL_PATH = path.join(PACKAGE_ROOT, 'skills', 'roadmap-kit', 'SKILL.md')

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

  registerSkill(ctx)

  ctx.logger?.info?.(
    `roadmap-kit: ${registered.length} tools registered (${options.readOnly ? 'read-only' : 'read-write'}), `
      + `server ${options.serverPath}`,
  )

  // Children live as long as the plugin row does; a reload replaces them.
  ctx.effect(() => () => pool.disposeAll(), 'roadmap-kit bridges')
}

/**
 * Normalize the row's config into concrete settings.
 * @param {object} config - Raw row config from cordis.patch.yml.
 * @returns {{pythonPath: string, serverPath: string, root: string|null,
 *   timeoutMs: number, readOnly: boolean}} Resolved options.
 */
function resolveOptions(config) {
  const pythonPath = nonEmpty(config.pythonPath)
    ?? nonEmpty(process.env.ROADMAP_KIT_PYTHON)
    ?? (process.platform === 'win32' ? 'python' : 'python3')
  const serverPath = path.resolve(nonEmpty(config.serverPath) ?? path.join(PACKAGE_ROOT, 'roadmap', 'mcp_server.py'))
  const configuredRoot = nonEmpty(config.root)
  const timeoutMs = Number.isFinite(config.timeoutMs) && config.timeoutMs > 0 ? config.timeoutMs : 60000
  return {
    pythonPath,
    serverPath,
    root: configuredRoot === null ? null : path.resolve(configuredRoot),
    timeoutMs,
    readOnly: config.readOnly === true,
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
      content,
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
function splitFrontmatter(raw) {
  const text = raw.replace(/^\uFEFF/, '')
  if (!text.startsWith('---\n')) return { description: '', content: '' }
  const end = text.indexOf('\n---', 4)
  if (end === -1) return { description: '', content: '' }
  const front = text.slice(4, end)
  const content = text.slice(end + 4).replace(/^[\r\n]+/, '')
  const match = front.match(/^description:\s*(.+)$/m)
  return { description: match === null ? '' : match[1].trim(), content }
}
