// a3i for Pi: tells a model served by a3i about the `a3i` command, and keeps one tool result from
// filling its window. install.sh links it into ~/.pi/agent/extensions. Other providers' models
// are left alone. Why the instruction is this blunt: DOSSIER.md 16.24.
const PROVIDER = "llama.cpp"

const INSTRUCTION = `You run on this machine, served by a3i, its local inference engine.
- When asked about your model, context window, speed, slowness or limits, first run \`a3i\` with bash, then answer from its output. Never answer these from general knowledge.
- Before you read or list a folder, or read a file you do not know, first run \`a3i size PATH\` with bash. Never run \`ls -R\` or \`find\` on a whole folder: the list alone can fill your window.
- A long tool result is cut. Read a large file in parts, with offset and limit.`

// One result may take an eighth of the window, at the 2.5 bytes a token bin/a3i reckons with.
// Pi's own cap is 50 KB, over half of a 32,768 window.
const SHARE = 8
const BYTES_PER_TOKEN = 2.5

const bytes = (text) => Buffer.byteLength(text)

// Whole lines from the start (or the end), up to max bytes; a line longer than that is cut.
function take(lines, max, fromEnd = false) {
  const kept = []
  let used = 0
  for (let i = 0; i < lines.length; i++) {
    const line = lines[fromEnd ? lines.length - 1 - i : i]
    used += bytes(line) + 1
    if (used > max) break
    kept.push(line)
  }
  if (kept.length) return fromEnd ? kept.reverse() : kept
  const line = Buffer.from(lines[fromEnd ? lines.length - 1 : 0])
  return [(fromEnd ? line.subarray(-max) : line.subarray(0, max)).toString()]
}

export function cap(text, max, tool, input = {}) {
  if (bytes(text) <= max) return text
  const lines = text.split("\n")
  if (tool === "read") {
    const kept = take(lines, max)
    const next = (input.offset ?? 1) + kept.length
    return `${kept.join("\n")}\n\n[Cut here to save your window. To go on, read the same path with offset=${next}.]`
  }
  // A command says what it did at either end.
  const head = take(lines, max / 2)
  const tail = take(lines, max / 2, true)
  const cut = Math.max(0, lines.length - head.length - tail.length)
  return `${head.join("\n")}\n\n[${cut} lines cut here to save your window. Ask for less: one folder, head, grep, or a3i size PATH.]\n\n${tail.join("\n")}`
}

export default function (pi) {
  pi.on("before_agent_start", (event, ctx) => {
    const options = event.systemPromptOptions
    if (ctx.model?.provider === PROVIDER) {
      options.sections = { ...options.sections, a3i: INSTRUCTION }
    } else if (options.sections?.a3i) {
      delete options.sections.a3i
    }
  })

  pi.on("tool_result", (event, ctx) => {
    // A result that another tool asked for goes to that tool, not into the window.
    if (ctx.model?.provider !== PROVIDER || !ctx.model.contextWindow || event.parentToolCallId) return
    const max = Math.floor((ctx.model.contextWindow / SHARE) * BYTES_PER_TOKEN)
    let changed = false
    const content = event.content.map((part) => {
      if (part.type !== "text") return part
      const text = cap(part.text, max, event.toolName, event.input)
      if (text === part.text) return part
      changed = true
      return { ...part, text }
    })
    if (changed) return { content }
  })
}
