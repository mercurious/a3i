import { storeExtractedFactCategories } from '@oh-my-pi/pi-mnemopi/core/beam/consolidate'

const fields = ['facts', 'preferences', 'instructions', 'timelines']
const schema = {
  type: 'object', additionalProperties: false, required: fields,
  properties: Object.fromEntries(fields.map(key => [key, { type: 'array', items: { type: 'string' } }])),
}

// The normal best-effort parser treats failures and valid empty answers alike.
// Require a complete response and explicit arrays, even for an empty extraction.
export function categories(response) {
  const choice = response.choices?.[0]
  if (response.error || choice?.finish_reason !== 'stop' || choice.message?.refusal ||
      choice.message?.tool_calls?.length || typeof choice.message?.content !== 'string') {
    throw new Error('Incomplete memory completion')
  }
  const result = JSON.parse(choice.message.content)
  if (!result || Object.keys(result).length !== fields.length || fields.some(key =>
    !Array.isArray(result[key]) || result[key].some(value => typeof value !== 'string' || !value.trim()))) {
    throw new Error('Invalid memory categories')
  }
  return result
}

async function extract(input) {
  const model = process.env.A3I_MEMORY_MODEL
  if (!model) throw new Error('Set A3I_MEMORY_MODEL for the private router')
  const response = await fetch('http://127.0.0.1:18735/v1/chat/completions', {
    method: 'POST', redirect: 'error', signal: AbortSignal.timeout(120000),
    headers: { 'Content-Type': 'application/json', 'X-A3I-Priority': 'background' },
    body: JSON.stringify({
      model, temperature: 0, max_tokens: 2048, reasoning_effort: model.startsWith('gemma-4-') ? 'none' : 'low',
      response_format: { type: 'json_schema', json_schema: { name: 'memory', strict: true, schema } },
      messages: [
        { role: 'system', content: 'Extract only persistent facts, preferences, instructions and dated events (timelines) explicitly stated by the user. Preserve exact names, ports, paths and language. Each item is one self-contained statement. Do not repeat items. Ignore greetings, acknowledgments, transient plans and examples. Use empty arrays for all categories with no qualifying information.' },
        { role: 'user', content: input },
      ],
    }),
  })
  if (!response.ok) throw new Error(`Memory extraction HTTP ${response.status}`)
  return categories(await response.json())
}

const active = `source = 'coding-agent-transcript' AND superseded_by IS NULL
  AND (valid_until IS NULL OR julianday(valid_until) > julianday('now'))`

// The response is durable before projecting it. A crash in the transaction
// leaves it ready to replay, not a half-written set of facts or a second call.
export function publish(db, bank, id, token) {
  return db.transaction(() => {
    const row = db.query(`SELECT content, json_extract(metadata_json, '$.a3iPending') AS pending
      FROM working_memory WHERE session_id=? AND id=? AND ${active}`).get(bank, id)
    const job = JSON.parse(row?.pending ?? 'null')
    if (job?.id !== token || !job.result) return 'stale'
    if (job.digest !== new Bun.CryptoHasher('sha256').update(row.content).digest('hex')) return 'edited'
    const count = storeExtractedFactCategories({ db, sessionId: bank }, { ...job.result, kg: [] }, 0, id)
    const receipt = JSON.stringify({ id: token, count, completed: new Date().toISOString() })
    db.query(`UPDATE working_memory SET metadata_json = json_set(
      json_remove(metadata_json, '$.a3iPending'), '$.a3iReceipt', json(?))
      WHERE session_id=? AND id=?`).run(receipt, bank, id)
    return `stored ${count}`
  }).immediate()
}

export async function drainOne(db, bank) {
  db.exec('PRAGMA busy_timeout=3000')
  const lease = crypto.randomUUID()
  const row = db.transaction(() => {
    const next = db.query(`SELECT id,content,json_extract(metadata_json,'$.a3iPending') AS pending
      FROM working_memory WHERE session_id=? AND ${active}
      AND json_extract(metadata_json,'$.a3iPending.id') IS NOT NULL
      AND coalesce(json_extract(metadata_json,'$.a3iPending.until'),0) <= unixepoch()
      ORDER BY rowid LIMIT 1`).get(bank)
    if (!next) return
    const job = JSON.parse(next.pending)
    if (job.digest !== new Bun.CryptoHasher('sha256').update(next.content).digest('hex')) {
      db.query(`UPDATE working_memory SET metadata_json=json_remove(metadata_json,'$.a3iPending')
        WHERE id=?`).run(next.id)
      return { edited: true }
    }
    if (!job.result) {
      db.query(`UPDATE working_memory SET metadata_json=json_set(metadata_json,
        '$.a3iPending.lease',?, '$.a3iPending.until',unixepoch()+150) WHERE id=?`).run(lease, next.id)
    }
    return { id: next.id, job }
  }).immediate()
  if (!row) return 'idle'
  if (row.edited) return 'edited'
  const { id, job } = row
  if (!job.result) {
    let result
    try {
      result = await extract(job.input)
    } catch (error) {
      db.query(`UPDATE working_memory SET metadata_json=json_remove(metadata_json,
        '$.a3iPending.lease','$.a3iPending.until') WHERE id=? AND json_extract(metadata_json,'$.a3iPending.lease')=?`).run(id, lease)
      throw error
    }
    const ready = JSON.stringify({ id: job.id, digest: job.digest, result })
    const saved = db.query(`UPDATE working_memory SET metadata_json=json_set(metadata_json,'$.a3iPending',json(?))
      WHERE id=? AND ${active} AND json_extract(metadata_json,'$.a3iPending.lease')=?`).run(ready, id, lease)
    if (!saved.changes) return 'stale'
  }
  return publish(db, bank, id, job.id)
}
