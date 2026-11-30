/**
 * The model-facing tools this plugin contributes to the DeepSeek Harness tool
 * registry. Each definition proxies one tool of roadmap/mcp_server.py, so the
 * names, arguments and gates are the MCP ones minus the `project` parameter:
 * a Harness Session works in one project, so the root comes from its directory
 * instead of from a registry key.
 *
 * Every tool returns the server's text content unchanged (the board and check
 * tools answer with JSON), which keeps the CLI, the MCP server and this adapter
 * documenting one contract instead of three.
 *
 * @module dsh/tools
 */

/** Item statuses accepted by the Python core; keep in sync with roadmap/common.py. */
const STATUSES = ['blocked', 'ready', 'in-progress', 'verifying', 'done']

/** Repository-relative paths, used by touch and landing. */
const FILES = {
  type: 'array',
  items: { type: 'string' },
  description: 'Repository-relative paths, e.g. "src/app.py" or "tests/test_app.py".',
}

/** Every tool answers with text; the model reads it exactly as an MCP client would. */
const TEXT_OUTPUT = {
  schema: { type: 'string' },
  render: (_args, value) => [{ type: 'text', text: value }],
}

/**
 * Build the tool definitions for one plugin instance.
 * @param {object} options - Wiring for the definitions.
 * @param {(tool: string, args: object, exec: object) => Promise<string>} options.call
 *   Performs one tool call for the Session that is executing it.
 * @param {number} options.timeoutMs - Cooperative timeout reported to the executor.
 * @returns {object[]} Definitions ready for `ctx.tools.register`.
 */
export function createToolDefinitions({ call, timeoutMs }) {
  const run = (tool) => async (args, exec) => call(tool, args ?? {}, exec)
  const definition = (name, description, properties, required, { write = false } = {}) => ({
    name,
    description,
    parameters: {
      type: 'object',
      properties,
      required,
      additionalProperties: false,
    },
    timeoutMs,
    // Read tools can share a step with anything; write tools mutate files in the
    // project, so the executor must not batch them with other calls.
    isConcurrencySafe: () => !write,
    output: TEXT_OUTPUT,
    execute: run(name),
  })

  return [
    definition(
      'roadmap_board',
      'Read the roadmap board of the current project: tracks, milestones, every item with its status, '
        + 'dependencies and write_scope, and the computed parallel batches. Call this before starting work; '
        + 'items in one batch have disjoint write scopes and can proceed in parallel.',
      {},
      [],
    ),
    definition(
      'roadmap_check',
      'Run the roadmap validator for the current project. Errors must be zero before delivery; with strict, '
        + 'warnings fail too. Returns the exit code and the validator output.',
      { strict: { type: 'boolean', description: 'Treat warnings as failures (release gate).' } },
      [],
    ),
    definition(
      'roadmap_next_id',
      'Issue the next free item id for a track. Never hand-pick ids: hand-picked numbers collide, which is '
        + 'the failure this tool exists to prevent.',
      { track: { type: 'string', description: 'Lane slug, e.g. "APP".' } },
      ['track'],
    ),
    definition(
      'roadmap_touch',
      'Report which roadmap items a set of repository-relative files hits, with stale flags. Read-only; use it '
        + 'before claiming that a change is unrelated to the roadmap.',
      { files: FILES },
      ['files'],
    ),
    definition(
      'roadmap_create_item',
      'Create a new item skeleton (frontmatter plus Value and Ordering rationale stubs). The same gates as the '
        + 'CLI apply: a blocked item needs defer_trigger.',
      {
        track: { type: 'string', description: 'Lane slug, e.g. "APP".' },
        title: { type: 'string', description: 'One perceivable sentence, no solution design.' },
        scope: { type: 'string', description: 'write_scope globs, comma-separated.' },
        priority: { type: 'integer', description: '1 is highest; default 3.' },
        deps: { type: 'string', description: 'Item ids, comma-separated.' },
        refs: { type: 'string', description: 'Reference ids (ADR-N and similar), comma-separated.' },
        evidence: { type: 'string', description: 'Acceptance evidence type; default TBD.' },
        status: { type: 'string', enum: STATUSES },
        defer_trigger: { type: 'string', description: 'Re-open condition, required for blocked.' },
      },
      ['track', 'title', 'scope'],
      { write: true },
    ),
    definition(
      'roadmap_set_status',
      'Advance one item\'s status. A blocked item needs a re-open condition; done needs machine-checkable '
        + 'evidence recorded on the item. Shipped code is at best verifying.',
      {
        id: { type: 'string', description: 'Item id, e.g. "RM-APP-004".' },
        status: { type: 'string', enum: STATUSES },
        defer_trigger: { type: 'string', description: 'Re-open condition; written when blocking an item that has none.' },
      },
      ['id', 'status'],
      { write: true },
    ),
    definition(
      'roadmap_landing',
      'Record what a session changed: map the changed files to items, advance their statuses (touching a scope '
        + 'means in-progress, touching tests means verifying), and optionally complete items whose evidence is '
        + 'machine-checkable. Call this at the end of a work session with the files you actually wrote.',
      {
        files: FILES,
        session: { type: 'string', description: 'Session id, when the harness provides one.' },
        tests: { type: 'string', description: 'Test conclusion, e.g. "pytest 12/12".' },
        completed: { type: 'string', description: 'Comma-separated item ids actually finished.' },
        apply: { type: 'boolean', description: 'Write the record; false is a dry run.' },
      },
      ['files'],
      { write: true },
    ),
  ]
}
