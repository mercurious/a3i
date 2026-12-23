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

export class Deferred extends Error {}

const port = process.env.A3I_MEMORY_PORT || '8088'
if (!/^[0-9]+$/.test(port)) throw new Error('Invalid A3I_MEMORY_PORT')
const base = `http://127.0.0.1:${port}`

async function extract(input) {
  const model = process.env.A3I_MEMORY_MODEL
  if (!model) throw new Error('Set A3I_MEMORY_MODEL')
  // Never submit to an older governor which would ignore the priority header.
  const status = await fetch(`${base}/a3i/status`, { redirect: 'error', signal: AbortSignal.timeout(3000) })
  if (!status.ok || (await status.json()).background_supported !== true) {
    throw new Error('Missing governor background admission')
  }
  const response = await fetch(`${base}/v1/chat/completions`, {
    method: 'POST', redirect: 'error', signal: AbortSignal.timeout(120000),
    headers: { 'Content-Type': 'application/json', 'X-A3I-Priority': 'background' },
    body: JSON.stringify({
      model, temperature: 0, max_tokens: 2048, reasoning_effort: model.startsWith('gemma-4-') ? 'none' : 'low',
      response_format: { type: 'json_schema', json_schema: { name: 'memory', strict: true, schema } },
      messages: [
        { role: 'system', content: 'Extract only persistent facts, preferences, instructions and dated events (timelines) explicitly stated by the user. Preserve exact names, ports, paths and language. Each item is one self-contained statement. Put each item in exactly one category and never restate it in another. Instructions are only standing rules for how the assistant should behave or work. A request to remember something is not itself an instruction: store what is to be remembered, without "remember that", in the category that fits it. Ignore greetings, acknowledgments, transient plans and examples. Use empty arrays for all categories with no qualifying information.' },
        { role: 'user', content: input },
      ],
    }),
  })
  if (!response.ok) {
    await response.body?.cancel()
    if (response.status === 429) throw new Deferred('Foreground work has priority')
    throw new Error(`Memory extraction HTTP ${response.status}`)
  }
  return categories(await response.json())
}

const active = `source = 'coding-agent-transcript' AND superseded_by IS NULL
  AND (valid_until IS NULL OR julianday(valid_until) > julianday('now'))`

export function pending(db, bank) {
  return db.query(`SELECT count(*) AS total,
    min(coalesce(json_extract(metadata_json,'$.a3iPending.until'),0)) AS earliest
    FROM working_memory WHERE session_id=? AND ${active}
    AND json_extract(metadata_json,'$.a3iPending.id') IS NOT NULL`).get(bank)
}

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
      const retry = error instanceof Deferred ? 0 : 60
      db.query(`UPDATE working_memory SET metadata_json=json_set(
        json_remove(metadata_json,'$.a3iPending.lease'),'$.a3iPending.until',unixepoch()+?)
        WHERE id=? AND json_extract(metadata_json,'$.a3iPending.lease')=?`).run(retry, id, lease)
      throw error
    }
    const ready = JSON.stringify({ id: job.id, digest: job.digest, result })
    const saved = db.query(`UPDATE working_memory SET metadata_json=json_set(metadata_json,'$.a3iPending',json(?))
      WHERE id=? AND ${active} AND json_extract(metadata_json,'$.a3iPending.lease')=?`).run(ready, id, lease)
    if (!saved.changes) return 'stale'
  }
  return publish(db, bank, id, job.id)
}
