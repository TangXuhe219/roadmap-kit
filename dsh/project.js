/**
 * Project discovery for the DeepSeek Harness adapter.
 *
 * roadmap-kit stores one roadmap per project (docs/roadmap/tracks.json). The MCP
 * server resolves it from --root or by walking up from its own cwd; a plugin has
 * no cwd of its own, so it asks the calling Session for its directory and walks
 * up the same way. Nothing is cached here: the Session can change directory
 * between two tool calls, and a cached root would then belong to another project.
 *
 * @module dsh/project
 */
import { statSync } from 'node:fs'
import path from 'node:path'

/** The file whose presence marks a project root, relative to that root. */
const MARKER = path.join('docs', 'roadmap', 'tracks.json')

/**
 * Report whether a directory is a roadmap-kit project root.
 * @param {string} directory - Absolute path to test.
 * @returns {boolean} True when the roadmap marker file exists there.
 */
export function isProjectRoot(directory) {
  try {
    return statSync(path.join(directory, MARKER)).isFile()
  } catch {
    return false
  }
}

/**
 * Yield a directory and every ancestor, nearest first, ending at the filesystem root.
 * @param {string} start - Directory to begin at.
 * @returns {Generator<string>} Absolute directories, nearest first.
 */
export function* ancestors(start) {
  let current = path.resolve(start)
  for (;;) {
    yield current
    const parent = path.dirname(current)
    if (parent === current) return
    current = parent
  }
}

/**
 * Resolve the calling Session's current directory.
 *
 * The harness owns this state; the plugin only borrows it. When the working
 * directory service or the Agent is unavailable (standalone service calls), the
 * process cwd is the best remaining answer.
 *
 * @param {object} ctx - Cordis context of the plugin.
 * @param {object|undefined} agent - The calling Agent, as tools receive it.
 * @param {AbortSignal|undefined} signal - Cancellation for the directory lookup.
 * @returns {Promise<string>} Absolute directory the Session is working in.
 */
export async function sessionDirectory(ctx, agent, signal) {
  const workingDirectory = ctx.get?.('workingDirectory')
  if (agent !== undefined && workingDirectory && typeof workingDirectory.ensure === 'function') {
    try {
      const cwd = await workingDirectory.ensure(agent, signal)
      if (typeof cwd === 'string' && cwd !== '') return cwd
    } catch {
      // A missing or cancelled directory is not fatal: fall back to the process cwd,
      // which is what a standalone MCP row would use anyway.
    }
  }
  return process.cwd()
}

/**
 * Resolve the roadmap root for one tool call.
 *
 * @param {object} options - Resolution inputs.
 * @param {object} options.ctx - Cordis context of the plugin.
 * @param {string|null} options.root - Configured root that overrides discovery.
 * @param {object|undefined} options.agent - The calling Agent.
 * @param {AbortSignal|undefined} options.signal - Cancellation for the lookup.
 * @returns {Promise<{root: string|null, cwd: string, configured: boolean}>} The root
 *   (null when this project has no roadmap) and the directory it was derived from.
 */
export async function resolveProject({ ctx, root, agent, signal }) {
  if (root) return { root, cwd: root, configured: true }
  const cwd = await sessionDirectory(ctx, agent, signal)
  for (const candidate of ancestors(cwd)) {
    if (isProjectRoot(candidate)) return { root: candidate, cwd, configured: false }
  }
  return { root: null, cwd, configured: false }
}

/**
 * Build the error a tool reports when the project has no roadmap yet.
 * @param {string} cwd - Directory the search started from.
 * @returns {string} An actionable message naming the missing file.
 */
export function missingProjectMessage(cwd) {
  return `roadmap-kit: no docs/roadmap/tracks.json found from ${cwd} upward. `
    + 'Create docs/roadmap/ (see example/docs/roadmap/ in the roadmap-kit repository, or run the '
    + 'roadmap-kit CLI once in this project), or point the plugin at a fixed project with config.root.'
}
