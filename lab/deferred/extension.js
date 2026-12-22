// omp 19.8.10. The service, not the interactive client, owns inference.
import { writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { homedir } from 'node:os'
import { clipToWindow, DEFAULT_INPUT_CHARS } from '@oh-my-pi/pi-mnemopi/core/text-window'

const installed = new WeakSet()

export async function attach(pi) {
  const session = pi.pi.AgentRegistry.global().get('Main').session
  await session.settleMemoryBackend()
  const state = session.getMnemopiSessionState()
  if (!state || state.aliasOf || state.config.llmMode !== 'smol') return
  await state.opened()
  const bank = state.memory
  // Never enqueue a profile or custom bank that this user's worker cannot see.
  const root = join(homedir(), '.omp/agent/memories/mnemopi/banks')
  if (bank.dbPath !== join(root, state.getScopedRetainTarget().bank, 'mnemopi.db')) return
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
    }).then(id => {
      // Only a wakeup. A missed notification is covered by the periodic scan.
      if (process.env.XDG_RUNTIME_DIR) {
        try {
          writeFileSync(join(process.env.XDG_RUNTIME_DIR, 'a3i-memory.wake'), '', { mode: 0o600 })
        } catch (error) {
          console.warn(`a3i memory: wakeup failed (${error.code}); pending scan will retry`)
        }
      }
      return id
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
    if (state?.config.autoRetain) await state.consolidate({ retain: true, extract: true, sleep: false })
  })
}
