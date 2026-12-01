#!/usr/bin/env node
/**
 * Preflight for publishing the bundle "dsh-roadmap-kit".
 *
 * It checks what the publish path actually depends on, in the order it fails:
 * the manifest the community catalog's static review reads (name, dsh.bundle.patch,
 * a committed patch file), the display resources the plugin manager reads, and the
 * file list npm would upload. Nothing here needs network access or a Harness.
 *
 * Usage: npm run preflight
 * Exit code 1 means "do not publish yet"; warnings do not block.
 *
 * @module scripts/check-plugin-package
 */
import { execSync } from 'node:child_process'
import { existsSync, readFileSync, statSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const failures = []
const warnings = []

/** Record a satisfied check. */
function ok(message) {
  console.log(`  ok    ${message}`)
}

/** Record a blocking problem. */
function fail(message) {
  failures.push(message)
  console.log(`  FAIL  ${message}`)
}

/** Record a problem that does not block a release. */
function warn(message) {
  warnings.push(message)
  console.log(`  warn  ${message}`)
}

/** Read and parse a JSON file, reporting instead of throwing. */
function readJson(relativePath) {
  const absolute = path.join(ROOT, relativePath)
  if (!existsSync(absolute)) {
    fail(`${relativePath} is missing`)
    return null
  }
  try {
    return JSON.parse(readFileSync(absolute, 'utf8'))
  } catch (error) {
    fail(`${relativePath} is not valid JSON: ${error.message}`)
    return null
  }
}

console.log('manifest')
const pkg = readJson('package.json')
if (pkg !== null) {
  const name = pkg.name
  if (typeof name !== 'string' || !/^[a-z0-9][a-z0-9._-]*$/.test(name)) fail(`package name "${name}" is not a publishable npm name`)
  else ok(`name ${name}`)

  if (!/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$/.test(pkg.version ?? '')) fail(`version "${pkg.version}" is not semver`)
  else ok(`version ${pkg.version}`)

  if (typeof pkg.license !== 'string' || pkg.license === '') fail('license is missing')
  else ok(`license ${pkg.license}`)

  // The catalog's static review reads exactly this field and then the patch file.
  const patch = pkg.dsh?.bundle?.patch
  if (typeof patch !== 'string' || patch.trim() === '') fail('dsh.bundle.patch is missing: the community catalog will not list the bundle as installable')
  else if (!existsSync(path.join(ROOT, patch))) fail(`dsh.bundle.patch points at ${patch}, which is not committed`)
  else ok(`dsh.bundle.patch ${patch}`)

  for (const key of ['.', './icon', './locale/*.json']) {
    if (pkg.exports?.[key] === undefined) fail(`exports["${key}"] is missing: the plugin manager reads it`)
  }
  if (pkg.dsh?.client !== undefined) {
    // A declared Client half without a resolvable entry is a panel that never loads.
    const client = pkg.exports?.['./client']
    // Same two forms the client registry accepts: a string, or an object with a
    // string `default`.
    const clientPath = typeof client === 'string' ? client : client?.default
    if (typeof clientPath !== 'string') fail('dsh.client is declared but exports["./client"] is missing or not a path')
    else if (!existsSync(path.join(ROOT, clientPath))) fail(`exports["./client"] points at ${clientPath}, which is missing`)
    else ok(`client entry ${clientPath}`)
  }
  if (pkg.exports?.['./package.json'] === undefined) warn('exports["./package.json"] is missing; some resolvers read it')

  for (const entry of ['dsh/', 'roadmap/', 'skills/']) {
    if (!Array.isArray(pkg.files) || !pkg.files.includes(entry)) fail(`files does not include "${entry}": an installed plugin would be broken`)
  }
}

console.log('bundle patch')
const patchPath = pkg?.dsh?.bundle?.patch
if (typeof patchPath === 'string' && existsSync(path.join(ROOT, patchPath))) {
  const lines = readFileSync(path.join(ROOT, patchPath), 'utf8').split('\n')
  if (!lines.some((line) => /^-\s*insert:/.test(line))) fail(`${patchPath} has no "- insert:" entry: the bundle would add no row`)
  lines.forEach((line, index) => {
    if (line.trim().startsWith('#')) return // prose is not a hazard
    const where = `${patchPath}:${index + 1}`
    // An unquoted scalar containing ": " is a YAML mapping separator, which is
    // exactly how a ternary in a config value breaks the whole overlay.
    const value = /^\s+(?:[\w-]+|"[^"]+"|'[^']+'):\s+(.+)$/.exec(line)?.[1]
    if (value !== undefined && !/^['"|>]/.test(value) && value.includes(': ')) {
      fail(`${where} has an unquoted value containing ": " — quote it or use the profile patch`)
    }
    // A bundle overlay is parsed on every startup; an expression in it makes the
    // package unhot-mountable and turns a typo into a startup denial.
    if (/!!js\b/.test(line)) fail(`${where} uses !!js — put machine-specific values in the profile patch instead`)
  })
  if (failures.length === 0) ok(`${patchPath} is a plain insert`)
}

console.log('display resources')
const iconPath = path.join(ROOT, pkg?.icon ?? 'icon.svg')
if (!existsSync(iconPath)) fail('icon.svg is missing: the plugin manager falls back to generic artwork')
else {
  const { size } = statSync(iconPath)
  if (size > 256 * 1024) fail(`icon is ${size} bytes, above the 256 KiB limit`)
  else ok(`icon ${size} bytes`)
}
for (const locale of ['en', 'zh']) {
  const payload = readJson(`locale/${locale}.json`)
  if (payload === null) continue
  if (typeof payload.meta?.title !== 'string' || payload.meta.title === '') fail(`locale/${locale}.json has no meta.title`)
  if (typeof payload.meta?.description !== 'string' || payload.meta.description === '') fail(`locale/${locale}.json has no meta.description`)
  if (payload.meta?.title && payload.meta?.description) ok(`locale/${locale}.json`)
}

console.log('runtime files')
const skillPath = path.join(ROOT, 'skills', 'roadmap-kit', 'SKILL.md')
if (!existsSync(skillPath)) fail('skills/roadmap-kit/SKILL.md is missing: the plugin registers this skill')
else {
  // A Windows checkout delivers CRLF; every check below compares against LF.
  const skill = readFileSync(skillPath, 'utf8').replace(/\r\n/g, '\n')
  if (!skill.startsWith('---\n') || !/^name:\s*roadmap-kit$/m.test(skill)) fail('SKILL.md frontmatter does not declare name: roadmap-kit')
  else if (!/^description:\s*\S+/m.test(skill)) fail('SKILL.md frontmatter has no description')
  else ok('SKILL.md frontmatter')
}
if (!existsSync(path.join(ROOT, 'roadmap', 'mcp_server.py'))) fail('roadmap/mcp_server.py is missing: the plugin proxies it')
else ok('roadmap/mcp_server.py')

console.log('changelog')
const changelog = existsSync(path.join(ROOT, 'CHANGELOG.md')) ? readFileSync(path.join(ROOT, 'CHANGELOG.md'), 'utf8') : ''
if (changelog === '') fail('CHANGELOG.md is missing')
else if (pkg?.version && !changelog.includes(`[${pkg.version}]`)) warn(`CHANGELOG.md has no [${pkg.version}] section`)
else ok('CHANGELOG.md mentions this version')

console.log('npm package contents')
try {
  const raw = execSync('npm pack --dry-run --json', { cwd: ROOT, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
  const packed = JSON.parse(raw)[0]
  const files = new Set((packed.files ?? []).map((entry) => entry.path))
  const required = [
    'package.json',
    'cordis.patch.yml',
    'dsh/index.js',
    'dsh/bridge.js',
    'dsh/tools.js',
    'dsh/project.js',
    'roadmap/mcp_server.py',
    'skills/roadmap-kit/SKILL.md',
    'icon.svg',
    'locale/en.json',
    'locale/zh.json',
    ...(pkg?.dsh?.client === undefined ? [] : ['lib/client.js']),
  ]
  for (const entry of required) {
    if (!files.has(entry)) fail(`the tarball misses ${entry}`)
  }
  for (const forbidden of ['projects.json', 'docs/roadmap/landings.jsonl', 'node_modules']) {
    for (const entry of files) {
      if (entry === forbidden || entry.startsWith(`${forbidden}/`)) fail(`the tarball would publish ${forbidden}`)
    }
  }
  ok(`tarball ${files.size} files, ${(packed.size / 1024).toFixed(0)} KiB`)
} catch (error) {
  fail(`npm pack --dry-run failed: ${error.message.split('\n')[0]}`)
}

console.log('')
if (failures.length > 0) {
  console.log(`${failures.length} blocking problem(s); do not publish yet.`)
  process.exit(1)
}
console.log(warnings.length > 0 ? `preflight passed with ${warnings.length} warning(s).` : 'preflight passed.')
