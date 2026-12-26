// a3i for Pi and omp: tells a model served by a3i about the `a3i` command and, in Pi, keeps one tool
// result from filling its window (omp has its own cap). install.sh links it into the extensions
// folder of both. Other providers' models are left alone. Why it is this blunt: DOSSIER.md 16.24.
import { statSync } from "node:fs"
import { homedir } from "node:os"
import { extname, resolve } from "node:path"

const PROVIDER = "llama.cpp"

const INSTRUCTION = `You run on this machine, served by a3i, its local inference engine. Your window is small. The machine is a Mac that runs Fedora Asahi Linux with systemd, not macOS.
- When asked about your model, context window, speed, slowness or limits, first run \`a3i\` with bash, then answer from its output. Never answer these from general knowledge.
- For a health check of this machine, first run \`a3i health\` with bash and report what it shows.
- For the default boot disk (macOS or Asahi Linux, "bless", after a macOS update), first run \`a3i boot\` with bash. It prints the exact command to use. Do not make one up.
- Report only what a command showed you. A command that failed showed nothing: say it was not checked.
`

// omp's own listing of a folder is short already; what it lacks is tokens.
const OMP_SIZE = "- To know whether a file or a folder fits in your window, or what takes up disk space, run `a3i size PATH` with bash: it gives the tokens and the space on disk, largest first."

// At the end of omp's 10,000 tokens the instruction lost to a web search. Beside the request it holds.
const OMP_NOTES = [
  [/\bbless|\b(default|startup) (boot|disk)|\bboot (disk|volume|order|default)|\bboots? (by default|into)|macos (software )?update/i, "a3i boot"],
  [/\bhealth ?check|\bfailed services?|\bwrong with (this|my) (mac|machine|laptop|computer|system)/i, "a3i health"],
]
const note = (prompt) => OMP_NOTES.filter(([about]) => about.test(prompt ?? ""))
  .map(([, command]) => `Run \`${command}\` with bash before any other tool, and before a web search. It knows this machine. Then follow what it prints.`).join("\n")

// Pi's own prompt says to use bash "for file operations like ls, rg, find". Against that the
// instruction alone changed nothing: it takes the snippet and the rule as well.
const PI_SIZE = `- To see what is in a folder, run \`a3i size PATH\` with bash, not \`ls\` or \`find\`: it lists the folder with each entry's space on disk, largest first, and the tokens it would cost you, and says what fits. It takes a file too.
- To find what takes up disk space, go by its "on disk" column, never by tokens, and run it again on the largest folder.
- A long tool result is cut. Read a large file in parts, with offset and limit.`
const PI_BASH = "Execute bash commands (a3i health to check this machine, a3i boot for the default boot disk, a3i size to list a folder or see what fills the disk, rg to search, git, etc.)"
const PI_RULES = [
  "To look at a folder, run `a3i size PATH` with bash instead of ls or find",
  "To check this machine's health, services, logs or memory, run `a3i health` with bash before any other command",
  "To see or change which system this Mac starts by default (macOS or Asahi Linux), run `a3i boot` with bash before any other command, then the command it prints",
]

// One result may take an eighth of the window, at the 2.5 bytes a token bin/a3i reckons with.
// Pi's own cap is 50 KB, over half of a 32,768 window.
const SHARE = 8
const BYTES_PER_TOKEN = 2.5
// bin/a3i's table: where 2.5 is far off.
const BYTES_PER_TOKEN_OF = Object.fromEntries([
  ...[".json", ".jsonl"].map((ext) => [ext, 1.7]),
  ...[".rs", ".c", ".h", ".cpp", ".py", ".js", ".ts", ".go", ".sh", ".qml"].map((ext) => [ext, 3.0]),
])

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

// The size of the file a read was cut from, for the note.
function whole(input, cwd) {
  try {
    const path = resolve(cwd ?? ".", input.path.replace(/^~(?=\/|$)/, homedir()))
    const perToken = BYTES_PER_TOKEN_OF[extname(path).toLowerCase()] ?? BYTES_PER_TOKEN
    return ` The whole file is about ${Math.floor(statSync(path).size / perToken)} tokens.`
  } catch {
    return ""
  }
}

export function cap(text, max, tool, input = {}, cwd) {
  if (bytes(text) <= max) return text
  const lines = text.split("\n")
  if (tool === "read") {
    const kept = take(lines, max)
    const next = (input.offset ?? 1) + kept.length
    return `${kept.join("\n")}\n\n[Cut here to save your window.${whole(input, cwd)} To go on, read the same path with offset=${next}.]`
  }
  // A command says what it did at either end.
  const head = take(lines, max / 2)
  const tail = take(lines, max / 2, true)
  const cut = Math.max(0, lines.length - head.length - tail.length)
  return `${head.join("\n")}\n\n[${cut} lines cut here to save your window. Ask for less: one folder, head, grep, or a3i size PATH.]\n\n${tail.join("\n")}`
}

export default function (pi) {
  let inPi = false

  pi.on("before_agent_start", (event, ctx) => {
    const options = event.systemPromptOptions   // Pi's alone; omp hands over the prompt's blocks
    inPi = Boolean(options)
    const ours = ctx.model?.provider === PROVIDER
    if (!inPi) {
      if (!ours) return
      const content = note(event.prompt)
      return {
        systemPrompt: [event.systemPrompt, INSTRUCTION + OMP_SIZE].flat(),
        ...(content && { message: { customType: "a3i", content, display: false } }),
      }
    }
    if (ours) {
      options.sections = { ...options.sections, a3i: INSTRUCTION + PI_SIZE }
      options.toolSnippets = { ...options.toolSnippets, bash: PI_BASH }
      options.promptGuidelines = [...(options.promptGuidelines ?? []), ...PI_RULES]
    } else if (options.sections?.a3i) {
      delete options.sections.a3i
    }
  })

  pi.on("tool_result", (event, ctx) => {
    // A result that another tool asked for goes to that tool, not into the window.
    if (!inPi || ctx.model?.provider !== PROVIDER || !ctx.model.contextWindow || event.parentToolCallId) return
    const max = Math.floor((ctx.model.contextWindow / SHARE) * BYTES_PER_TOKEN)
    let changed = false
    const content = event.content.map((part) => {
      if (part.type !== "text") return part
      const text = cap(part.text, max, event.toolName, event.input, ctx.cwd)
      if (text === part.text) return part
      changed = true
      return { ...part, text }
    })
    if (changed) return { content }
  })
}
