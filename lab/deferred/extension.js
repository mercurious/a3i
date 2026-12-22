// Private omp 19.8.10 extension. Only automatic transcript extraction is deferred.
import { Database } from 'bun:sqlite'
import { clipToWindow, DEFAULT_INPUT_CHARS } from '@oh-my-pi/pi-mnemopi/core/text-window'
import { drainOne } from './worker.js'

const installed = new WeakSet()

export async function attach(pi) {
  const session = pi.pi.AgentRegistry.global().get('Main').session
  await session.settleMemoryBackend()
  const state = session.getMnemopiSessionState()
  if (!state || state.aliasOf) throw new Error('Expected a main Mnemopi session')
  await state.opened()
  const bank = state.memory
  if (installed.has(bank)) return state

  // Below rememberScoped's redaction and above the SQLite worker. Native remember
  // inserts content, cursor and outbox together, and still runs FTS and embedding.
  const remember = bank.remember
  bank.remember = function (content, options) {
    if (options?.source !== 'coding-agent-transcript' || !options.extract || !options.extractText) {
      return remember.call(this, content, options)
    }
    const job = {
      id: crypto.randomUUID(),
      digest: new Bun.CryptoHasher('sha256').update(content).digest('hex'),
      input: clipToWindow(options.extractText, DEFAULT_INPUT_CHARS),
    }
    return remember.call(this, content, {
      ...options, extract: false, metadata: { ...options.metadata, a3iPending: job },
    })
  }
  installed.add(bank)
  return state
}

export default function (pi) {
  pi.on('before_agent_start', async (_, ctx) => {
    if (ctx.agent.kind === 'main') await attach(pi)
  })
  pi.on('session_before_shutdown', async (_, ctx) => {
    if (ctx.agent.kind !== 'main') return
    const state = await attach(pi)
    if (state.config.autoRetain) await state.consolidate({ retain: true, extract: true, sleep: false })
  })
  pi.registerCommand('drain-memory', {
    description: 'Extract one pending transcript in this bank through the private a3i governor',
    async handler(_, ctx) {
      const state = await attach(pi)
      const db = new Database(state.memory.dbPath, { readwrite: true })
      try {
        const result = await drainOne(db, state.getScopedRetainTarget().bank)
        ctx.ui.notify(`Memory: ${result}`, 'info')
      } finally {
        db.close()
      }
    },
  })
}
