// Disposable RPC driver only. Never load in a real profile.
import assert from 'node:assert/strict'
import { Database } from 'bun:sqlite'
import { attach } from './extension.js'
import { categories, drainOne } from './worker.js'

export default function (pi) {
  pi.registerCommand('proof', { description: 'Exercise a disposable deferred memory bank', async handler(_, ctx) {
    const { POC, STEP } = process.env
    try {
      assert(POC?.startsWith('/tmp/a3i-outbox.') && process.env.HOME === `${POC}/home`)
      const state = await attach(pi)
      const bank = state.getScopedRetainTarget().bank
      assert(state.memory.dbPath.startsWith(`${POC}/home/.omp/agent/memories/mnemopi/banks/`))
      const db = new Database(state.memory.dbPath, { readwrite: true })
      const jobs = () => db.query(`SELECT id,json_extract(metadata_json,'$.a3iPending') AS pending,
        json_extract(metadata_json,'$.a3iReceipt.count') AS count,
        json_extract(metadata_json,'$.retained_through_user_turn') AS cursor
        FROM working_memory ORDER BY rowid`).all()
      const facts = () => db.query('SELECT value,source_memory_id FROM memoria_facts').all()
      const search = async () => (await ctx.memory.search('Windlass staging server port', { limit: 10 })).items
      if (STEP === 'retain') {
        const messages = [
          { role: 'user', content: 'Remember this permanent project setting: the Windlass staging server listens on TCP port 7283.' },
          { role: 'assistant', content: 'My unrelated example uses port 5891.' },
        ]
        await state.retainMessages(messages, state.sessionId, { retainedThroughUserTurn: 1 })
        await state.retainMessages(messages, state.sessionId, { retainedThroughUserTurn: 1 })
        await state.retainMessages([{ role: 'user', content: 'Hi!' }], state.sessionId, { retainedThroughUserTurn: 2 })
        assert((await search()).some(item => item.source === 'coding-agent-transcript' && item.content.includes('7283')))
        assert.deepEqual(jobs().map(j => j.cursor), [1, 2])
        assert(!jobs()[0].pending.includes('5891'))
        assert.equal(facts().length, 0)
      } else if (STEP === 'offline') {
        assert((await search()).some(item => item.content.includes('7283')))
        const before = jobs()
        await assert.rejects(drainOne(db, bank), /connect|fetch|HTTP/i)
        assert.equal(JSON.parse(jobs()[0].pending).input, JSON.parse(before[0].pending).input)
        assert.equal(jobs()[0].count, null)
        assert(!JSON.parse(jobs()[0].pending).lease)
        // Advance just this disposable retry, without waiting a minute.
        db.exec(`UPDATE working_memory SET metadata_json=json_remove(metadata_json,'$.a3iPending.until')`)
        for (const [finish_reason, content] of [['stop', ''], ['stop', '{}'], ['stop', 'not JSON'],
          ['length', '{"facts":[],"instructions":[],"preferences":[],"timelines":[]}']]) {
          assert.throws(() => categories({ choices: [{ finish_reason, message: { content } }] }))
        }
      } else if (STEP === 'crash') {
        // Kill the process after a real insert, before the receipt and commit.
        db.function('interrupt_write', () => process.kill(process.pid, 'SIGKILL'))
        db.exec(`CREATE TEMP TRIGGER interrupt AFTER INSERT ON main.memoria_facts
          BEGIN SELECT interrupt_write(); END`)
        const result = await drainOne(db, bank)
        assert.fail(`Expected crash, got ${result}`)
      } else if (STEP === 'recover') {
        assert.equal(facts().length, 0)
        assert(JSON.parse(jobs()[0].pending).result.facts.some(x => x.includes('7283')))
        assert.equal(await drainOne(db, bank), 'stored 1')
        assert.equal(facts()[0].source_memory_id, jobs()[0].id)
        assert.equal(jobs()[0].pending, null)
        assert.equal(jobs()[0].count, 1)
        assert((await search()).some(item => item.source === 'facts' && item.content.includes('7283')))
      } else if (STEP === 'empty') {
        assert.equal(await drainOne(db, bank), 'stored 0')
        assert.deepEqual(jobs().map(j => j.count), [1, 0])
        assert.equal(await drainOne(db, bank), 'idle')
        assert.equal(facts().length, 1)
      } else if (STEP === 'reopen') {
        assert.equal(await drainOne(db, bank), 'idle')
        assert.deepEqual(jobs().map(j => j.count), [1, 0])
        assert.equal(facts().length, 1)
        assert((await search()).some(item => item.source === 'facts' && item.content.includes('7283')))
      } else assert.fail('Unknown step')
      console.log('PROOF_DONE', STEP, JSON.stringify({ jobs: jobs().map(j => j.count), facts: facts().length }))
      db.close()
    } catch (e) { console.log('PROOF_ERROR', String(e), e.stack) }
  } })
}
