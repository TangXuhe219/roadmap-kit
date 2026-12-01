#!/usr/bin/env node
/**
 * Run the adapter tests on every Node version the CI matrix covers.
 *
 * Why not `node --test "dsh/tests/*.test.mjs"`: npm passes the pattern to Node
 * unexpanded, and Node 20 has no glob support for --test paths, so the pattern
 * is looked up as a literal file name and the run fails. Discovery belongs here,
 * where it can also pick up a test file added later without touching the script.
 *
 * @module scripts/run-tests
 */
import { spawnSync } from 'node:child_process'
import { readdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const testsDir = new URL('../dsh/tests/', import.meta.url)
const files = readdirSync(testsDir)
  .filter((name) => name.endsWith('.test.mjs'))
  .sort()
  .map((name) => fileURLToPath(new URL(name, testsDir)))

if (files.length === 0) {
  console.error('run-tests: no dsh/tests/*.test.mjs files found')
  process.exit(1)
}

const result = spawnSync(process.execPath, ['--test', ...files], { stdio: 'inherit' })
process.exit(result.status ?? 1)
