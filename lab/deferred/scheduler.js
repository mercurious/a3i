// One service per user. Do not open another user's/profile's banks, or create a missing bank.
import { Database } from 'bun:sqlite'
import { closeSync, existsSync, lstatSync, openSync, readdirSync, renameSync, watch, writeFileSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import { Deferred, drainOne, pending } from './worker.js'

const root = join(homedir(), '.omp/agent/memories/mnemopi/banks')
const status = join(process.env.XDG_RUNTIME_DIR, 'a3i-memory.json')
const wake = join(process.env.XDG_RUNTIME_DIR, 'a3i-memory.wake')
const once = process.argv.includes('--once')
let previous = ''

function report(pending, state) {
  // The widget needs counts, never bank names, errors, input or model output.
  const path = `${status}.${process.pid}`
  writeFileSync(path, JSON.stringify({ pending, state }), { mode: 0o600 })
  renameSync(path, status)
}

function inventory() {
  let total = 0
  const ready = []
  if (existsSync(root)) {
    for (const entry of readdirSync(root, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue
      const bank = entry.name
      const file = join(root, bank, 'mnemopi.db')
      const stat = lstatSync(file, { throwIfNoEntry: false })
      if (!stat?.isFile() || stat.uid !== process.getuid()) continue
      let db
      try {
        db = new Database(file, { readonly: true })
        const { total: count, earliest } = pending(db, bank)
        total += count
        if (count && earliest <= Date.now() / 1000) ready.push({ bank, file })
      } catch (error) {
        // A bank under creation or migration must not block unrelated projects.
        console.warn(`a3i memory: bank scan failed (${error.name}); will retry`)
      } finally {
        db?.close()
      }
    }
  }
  ready.sort((a, b) => a.bank.localeCompare(b.bank))
  return { total, next: ready.find(row => row.bank.localeCompare(previous) > 0) ?? ready[0] }
}

async function run() {
  const { total, next } = inventory()
  if (!next) {
    report(total, total ? 'retry' : 'idle')
    return total ? 15000 : 60000
  }
  previous = next.bank
  const db = new Database(next.file, { readwrite: true })
  const heartbeat = setInterval(() => report(total, 'running'), 30000)
  try {
    report(total, 'running')
    const result = await drainOne(db, next.bank)
    if (once) console.log(result)
    const left = inventory().total
    report(left, left ? 'waiting' : 'idle')
    return left ? 1000 : 60000
  } catch (error) {
    if (error instanceof Deferred) {
      report(total, 'waiting')
      return 15000
    }
    report(total, 'retry')
    throw error
  } finally {
    clearInterval(heartbeat)
    db.close()
  }
}

if (once) {
  await run()
} else {
  closeSync(openSync(wake, 'a', 0o600))
  let notify, dirty = false
  watch(wake, () => { dirty = true; notify?.() })
  for (;;) {
    dirty = false
    let delay
    try {
      delay = await run()
    } catch (error) {
      // SQLite and model errors may include the user's text. Never journal them.
      console.warn(`a3i memory: ${error.name}; will retry`)
      delay = 15000
    }
    if (!dirty) await new Promise(resolve => {
      const timer = setTimeout(resolve, delay)
      notify = () => { clearTimeout(timer); resolve() }
    })
    notify = undefined
  }
}
