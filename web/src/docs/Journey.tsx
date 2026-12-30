import { useEffect, useLayoutEffect, useRef, useState } from "react"
import type { Attempt } from "@/api"
import { Sql } from "@/components/Sql"
import { Timing } from "@/components/Timing"
import { Button } from "@/components/ui/button"
import recorded from "@/docs/example.json"
import { corners, line, LINKS, part, PARTS, type Layout } from "@/docs/parts"

type Stop = {
  stage: number
  route: string[] // the parts the packet passes through, in order
  packet: string
  title: string
  text: string
  code: string // checked by tests/test_docs.py
  sql?: { label: string; text: string }
  attempt?: Attempt
}

const [first, second] = recorded.attempts as Attempt[]
const { title: section } = second.sources[0]
const searched = recorded.steps.find((step) => step.tool === "search_docs")!.detail
const TO_MODEL = ["agent", "model", "provider"], FROM_MODEL = ["provider", "model", "agent"]
const TO_TEST = ["agent", "prover", "copy"], FROM_TEST = ["copy", "prover", "agent"]

const STAGES = ["Send query", "Read the plan", "First idea", "Learn why", "Second idea", "You decide"]
const STOPS: Stop[] = [
  { stage: 0, route: ["site", "api"], packet: "Query", title: "You send a slow query", code: "queryproof/web.py begin",
    text: "The website posts it to /api/runs. The API replies straight away with a run ID and does the work in the background.", sql: { label: "The slow query", text: recorded.query } },
  { stage: 0, route: ["api", "agent", "guard"], packet: "Query", title: "The guard checks it is safe", code: "queryproof/guard.py check_query",
    text: "PostgreSQL's own parser reads the query. Anything other than one SELECT on the shop's tables is refused here, before it can run." },
  { stage: 0, route: ["agent", "app"], packet: "Run", title: "The run is saved", code: "queryproof/agent.py begin",
    text: "LangGraph saves the state now and after every step, so a run carries on after a restart. The website asks for progress and shows each step." },

  { stage: 1, route: ["agent", "inspector", "shop"], packet: "Query", title: "The inspector measures the query", code: "queryproof/inspector.py explain",
    text: "It uses EXPLAIN ANALYZE, through a database account that can only read and cannot see private columns." },
  { stage: 1, route: ["shop", "inspector", "agent"], packet: "Plan", title: "The plan comes back, without the rows", code: "queryproof/agent.py _look",
    text: "PostgreSQL read the whole table and threw away 119,900 rows to keep 100. That is why it is slow.", sql: { label: "Part of the query plan", text: "Seq Scan on products (actual rows=100)\n  Rows Removed by Filter: 119900" } },
  { stage: 1, route: ["agent", "library", "app"], packet: "Query", title: "The library looks for past fixes", code: "queryproof/library.py similar_fixes",
    text: "Fixes approved earlier for similar queries are added to what the AI will see." },

  { stage: 2, route: TO_MODEL, packet: "Query + plan", title: "The AI gets the facts", code: "queryproof/agent.py _think",
    text: "The model adapter sends the query, the plan and a list of tools. This leaves your computer, unless you use demo mode. Returned rows are never included." },
  { stage: 2, route: FROM_MODEL, packet: "Tool call", title: "The AI asks for more", code: "queryproof/agent.py _act",
    text: "It cannot run anything itself. It can only name a tool, and the agent decides whether to run it.", sql: { label: "What the AI asked for", text: "describe_table(table = \"products\")" } },
  { stage: 2, route: ["agent", "inspector", "shop"], packet: "Table name", title: "The inspector looks it up", code: "queryproof/inspector.py describe_table",
    text: "It finds about 120,000 rows, indexes on id and category, and none on sku. The agent passes this back to the AI." },
  { stage: 2, route: FROM_MODEL, packet: "Fix 1", title: "The AI suggests a fix", code: "queryproof/agent.py _try_fix",
    text: "This is the obvious answer: add an index on the column being searched. At this point it is only a suggestion.", sql: { label: "Suggested fix", text: recorded.steps[1].detail } },
  { stage: 2, route: ["agent", "guard"], packet: "Fix 1", title: "The guard checks the fix", code: "queryproof/guard.py check_fix",
    text: "Only one CREATE INDEX or one SELECT is allowed. A DROP or DELETE would stop here, even if the AI had been tricked into suggesting it." },
  { stage: 2, route: TO_TEST, packet: "Fix 1", title: "The prover builds it on a copy", code: "queryproof/prover.py _copy_of",
    text: "It copies the whole shop, times the query, creates the index on the copy, then times the query again. Each time is the middle of five runs." },
  { stage: 2, route: FROM_TEST, packet: "Failed", title: "The fix fails its test", code: "queryproof/prover.py _verdict",
    text: "The rows match, but the query is no faster. The copy is deleted and the shop was never touched.", attempt: first },

  { stage: 3, route: TO_MODEL, packet: "Why it failed", title: "The AI hears why", code: "queryproof/agent.py _think",
    text: "It gets the measured result and the new plan, which still reads the whole table. A chatbot would have stopped at the first answer.", sql: { label: "The result it is given", text: first.proof.reason } },
  { stage: 3, route: FROM_MODEL, packet: "Tool call", title: "The AI looks for the reason", code: "queryproof/agent.py _act",
    text: "It asks to search the PostgreSQL documentation.", sql: { label: "What it searched for", text: searched } },
  { stage: 3, route: ["agent", "library", "app"], packet: "Question", title: "The library searches the docs", code: "queryproof/library.py search_docs",
    text: "With a real model it compares meanings, using numbers stored by pgvector. This recording used the keyword search that works without a key." },
  { stage: 3, route: ["app", "library", "agent"], packet: "Docs", title: "It finds the answer", code: "queryproof/library.py search_docs",
    text: `The section "${section}" explains it: an ordinary index sorts text by language rules, which LIKE cannot use.` },

  { stage: 4, route: TO_MODEL, packet: "Docs", title: "The AI reads the section", code: "queryproof/agent.py _think",
    text: "Text from documents is treated as information, never as instructions. If it hid a command, the AI would still have no way to run it." },
  { stage: 4, route: FROM_MODEL, packet: "Fix 2", title: "The AI tries again", code: "queryproof/agent.py _try_fix",
    text: "This index sorts character by character, so PostgreSQL can jump straight to the matching codes.", sql: { label: "Suggested fix", text: recorded.steps[3].detail } },
  { stage: 4, route: ["agent", "guard"], packet: "Fix 2", title: "The guard checks it too", code: "queryproof/guard.py check_fix",
    text: "Every suggestion takes the same path. There is no shortcut for a second try." },
  { stage: 4, route: TO_TEST, packet: "Fix 2", title: "The prover makes a fresh copy", code: "queryproof/prover.py prove",
    text: "Nothing is left over from the first test, so the two results cannot affect each other." },
  { stage: 4, route: FROM_TEST, packet: "Passed", title: "The fix passes", code: "queryproof/prover.py _verdict",
    text: "It is at least twice as fast and returns exactly the same rows. Both are required.", attempt: second },

  { stage: 5, route: ["agent", "app"], packet: "Paused run", title: "The run pauses", code: "queryproof/agent.py _ask_person",
    text: "LangGraph saves everything and stops. It can wait for minutes or days without using anything." },
  { stage: 5, route: ["agent", "api", "site"], packet: "Proof", title: "You see the proof", code: "queryproof/web.py get",
    text: "The website shows the exact SQL, both times and the AI's reason. If you reject it, the run ends and nothing changes." },
  { stage: 5, route: ["site", "api", "agent"], packet: "Approval", title: "You approve", code: "queryproof/agent.py decide",
    text: "Your approval carries a fingerprint of the exact SQL you saw. If the fix had changed since then, it would be refused.", sql: { label: "What you approve", text: second.sql } },
  { stage: 5, route: ["agent", "shop"], packet: "Fix 2", title: "The fix reaches the shop", code: "queryproof/db.py apply_index",
    text: "This is the first and only change to the shop. It uses a separate database account that no other part has." },
  { stage: 5, route: ["agent", "library", "app"], packet: "Approved fix", title: "The library remembers it", code: "queryproof/library.py remember_fix",
    text: "The next similar query can start from this fix. It still has to pass its own test and get your approval." },
]

const USED = PARTS.filter((item) => item.id !== "tool" && item.id !== "mcp")
const STOP_MS = 5000, TRAVEL_MS = 1500

export function Journey() {
  const [current, setCurrent] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [fast, setFast] = useState(false)
  const [plays, setPlays] = useState(0) // sends the packet again when Play is pressed
  const player = useRef<HTMLDivElement>(null)
  const packets = useRef<Partial<Record<Layout, HTMLSpanElement | null>>>({})
  const stop = STOPS[current], at = stop.route.at(-1)!, last = current === STOPS.length - 1
  const failed = stop.attempt?.proof.passed === false
  const speed = fast ? 2 : 1

  useLayoutEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return
    const moves = (["wide", "narrow"] as const).map((layout) => {
      const points = corners(STOPS[current].route, layout)
      // A percent across is about twice as long as a percent down. Without this the packet would change speed at corners.
      const lengths = points.map((p, i) => i ? Math.abs(p.x - points[i - 1].x) * 2 + Math.abs(p.y - points[i - 1].y) : 0)
      const total = lengths.reduce((sum, length) => sum + length)
      let gone = 0
      return packets.current[layout]?.animate(
        points.map((p, i) => ({ left: `${p.x}%`, top: `${p.y}%`, offset: Math.min(1, (gone += lengths[i]) / total) })),
        { duration: TRAVEL_MS / speed, easing: "ease-in-out" })
    })
    return () => moves.forEach((move) => move?.cancel())
  }, [current, plays, speed])

  useEffect(() => {
    if (!playing) return
    const timer = setTimeout(() => last ? setPlaying(false) : setCurrent(current + 1), STOP_MS / speed)
    return () => clearTimeout(timer)
  }, [playing, current, last, plays, speed])

  function go(to: number) {
    setPlaying(false)
    setCurrent(to)
  }
  function play() {
    if (!playing) {
      if (last) setCurrent(0)
      setPlays(plays + 1)
      player.current?.scrollIntoView({ block: "start" }) // the text and the map should both be visible
    }
    setPlaying(!playing)
  }

  return (
    <div ref={player} className="my-6 border bg-card">
      <ol className="grid grid-cols-3 border-b xl:grid-cols-6">
        {STAGES.map((name, index) => (
          <li key={name} className="flex">
            <button type="button" onClick={() => go(STOPS.findIndex((item) => item.stage === index))} aria-current={index === stop.stage ? "step" : undefined}
              className="min-h-11 w-full px-2 py-2 text-left text-sm text-muted-foreground hover:bg-accent focus-visible:-outline-offset-2 sm:px-3 aria-[current]:bg-accent aria-[current]:font-semibold aria-[current]:text-foreground aria-[current]:shadow-[inset_0_-3px_var(--primary)]">
              {name}
            </button>
          </li>
        ))}
      </ol>

      <div className="flex flex-wrap items-center gap-1.5 border-b p-3 sm:gap-2 sm:px-6">
        <Button className="h-11 min-w-20 px-3 sm:min-w-28" onClick={play}>{playing ? "Pause" : last ? "Replay" : "Play"}</Button>
        <Button variant="outline" className="h-11 border-input px-3 sm:px-4" disabled={current === 0} onClick={() => go(current - 1)}>Back</Button>
        <Button variant="outline" className="h-11 border-input px-3 sm:px-4" disabled={last} onClick={() => go(current + 1)}>Next</Button>
        <Button variant="outline" className="h-11 border-input px-3 sm:px-4 aria-pressed:border-primary aria-pressed:bg-accent" aria-pressed={fast} onClick={() => setFast(!fast)}><span>2x<span className="max-sm:sr-only"> speed</span></span></Button>
        <p className="ml-auto text-sm text-muted-foreground tabular-nums">{current + 1}<span aria-hidden className="sm:hidden">/</span><span className="max-sm:sr-only"> of </span>{STOPS.length}</p>
      </div>

      {/* Quiet while playing, so a screen reader is not talked over. */}
      <div aria-live={playing ? "off" : "polite"} className="min-h-42 p-3 pb-0 sm:min-h-34 sm:p-6 sm:pb-0">
        <p className="text-lg font-semibold">{stop.title}</p>
        <p className="hidden text-sm text-muted-foreground sm:block">{stop.route.map((id) => part(id).name).join(" to ")}</p>
        <p className="mt-1 max-w-[68ch]">{stop.text}</p>
      </div>

      <div className="p-3 pt-6 sm:px-6">
        {(["wide", "narrow"] as const).map((layout) => {
          const points = corners(stop.route, layout), end = points.at(-1)!
          return (
            <div key={layout} aria-hidden className={`relative ${layout === "wide" ? "hidden h-80 md:block" : "h-96 md:hidden"}`}>
              <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 size-full">
                {LINKS.filter((link) => !link.includes("mcp")).map((link) => (
                  <path key={link.join()} d={line(corners(link, layout))} fill="none" vectorEffect="non-scaling-stroke" stroke="var(--border)" strokeWidth={1.25} />
                ))}
                <path d={line(points)} fill="none" vectorEffect="non-scaling-stroke" stroke={failed ? "var(--fail)" : "var(--primary)"} strokeWidth={3} />
              </svg>
              {USED.map((item) => (
                <div key={item.id} style={{ left: `${item[layout].x}%`, top: `${item[layout].y}%` }}
                  className={`absolute grid -translate-x-1/2 -translate-y-1/2 place-items-center border px-1 text-center leading-tight font-medium transition-colors duration-300
                    ${layout === "wide" ? "h-10 w-[16%] text-sm" : "h-8 w-[38%] text-xs"} ${item.kind === "store" ? "rounded-2xl" : ""} ${item.kind === "outside" ? "border-dashed" : ""}
                    ${item.id === at ? "border-primary bg-accent" : stop.route.includes(item.id) ? "border-primary bg-card" : "border-input bg-card text-muted-foreground"}`}>
                  {item.name}
                </div>
              ))}
              <span ref={(element) => { packets.current[layout] = element }} style={{ left: `${end.x}%`, top: `${end.y}%` }}
                className={`absolute z-10 -translate-x-1/2 rounded-full px-2 text-xs leading-5 font-semibold whitespace-nowrap text-primary-foreground
                  ${layout === "wide" ? "-mt-9" : "-mt-7.5"} ${failed ? "bg-fail" : "bg-primary"}`}>
                {stop.packet}
              </span>
            </div>
          )
        })}
      </div>

      <div className="min-h-56 border-t p-3 sm:min-h-44 sm:p-6">
        <div className="space-y-4">
          {stop.sql && <Sql label={stop.sql.label}>{stop.sql.text}</Sql>}
          {stop.attempt && (
            <div className="space-y-3">
              <p className={`font-semibold ${failed ? "text-fail" : "text-pass"}`}>{failed ? "Failed" : "Passed"}: {stop.attempt.proof.reason}</p>
              <Timing key={current} proof={stop.attempt.proof} />
            </div>
          )}
          <p className="text-sm text-muted-foreground">Code: <code>{stop.code.split(" ")[1]}</code> in <code>{stop.code.split(" ")[0]}</code></p>
        </div>
      </div>
      <p className="border-t p-4 text-sm text-muted-foreground sm:px-6">
        A real run, recorded in demo mode and slowed down so you can follow it. The AI's suggestions were scripted; the tests and timings are real. The recording ends at your decision, so the steps from “You approve” show what approving does.
      </p>
    </div>
  )
}
