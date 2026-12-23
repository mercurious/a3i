// Loaded by worker.py into an omp of its own, never into the user's sessions. It uses only the
// memory object omp documents for extensions (omp://extensions.md): status and save.
import { readFileSync } from 'node:fs'

export default function (pi) {
  pi.registerCommand('a3i-save', { description: 'Save extracted memories (a3i)', async handler(_, ctx) {
    // Print mode runs the command while the memory backend may still be opening.
    const until = Date.now() + 15000
    while (!(await ctx.memory.status()).active && Date.now() < until) await new Promise(r => setTimeout(r, 100))
    const ids = []
    for (const content of JSON.parse(readFileSync(process.env.A3I_MEMORY_ITEMS, 'utf8'))) {
      const saved = await ctx.memory.save({ content, source: 'a3i-memory', importance: 0.7 })
      ids.push(saved.stored === 1 ? saved.ids[0] : null)
    }
    console.log('A3I_SAVED ' + JSON.stringify(ids))
  } })
}
