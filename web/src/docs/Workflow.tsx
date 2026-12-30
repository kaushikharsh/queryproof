import { useState, type ReactNode } from "react"
import type { Attempt } from "@/api"
import { ProofSheet } from "@/components/ProofSheet"
import { Sql } from "@/components/Sql"
import { Button } from "@/components/ui/button"
import recorded from "@/docs/example.json"

const [first, second] = recorded.attempts as Attempt[]

const STEPS: { name: string; text: string; show: ReactNode }[] = [
  {
    name: "Check the query",
    text: "The SQL guard reads the query with PostgreSQL's own parser. Anything other than one SELECT on the shop's tables is refused.",
    show: <Sql label="The slow query">{recorded.query}</Sql>,
  },
  {
    name: "Read the plan",
    text: "PostgreSQL runs the query and reports what it did. It read the whole table and threw away 119,900 rows to keep 100. The AI sees this plan and the table's structure, but none of the rows returned.",
    show: <Sql label="Part of the query plan">{"Seq Scan on products (actual rows=100)\n  Rows Removed by Filter: 119900"}</Sql>,
  },
  {
    name: "Test the first idea",
    text: "The obvious fix is an index on sku. It is built and measured on a throwaway copy, where it turns out not to help.",
    show: <ProofSheet attempt={first} number={1} plans={false} />,
  },
  {
    name: "Learn from the failure",
    text: "The AI is told why the test failed. It searches the PostgreSQL docs and finds that LIKE needs a different kind of index.",
    show: <Sql label="What it searched for">{recorded.steps.find((step) => step.tool === "search_docs")!.detail}</Sql>,
  },
  {
    name: "Test again",
    text: "The second index passes: the query is at least twice as fast and returns exactly the same rows.",
    show: <ProofSheet attempt={second} number={2} plans={false} />,
  },
  {
    name: "You decide",
    text: "The run stops here and is saved. Approve, and that exact index is created. Reject, and nothing changes.",
    show: <p className="font-medium">Nothing reaches the shop until you approve it.</p>,
  },
]

export function Workflow() {
  const [current, setCurrent] = useState(0)
  const step = STEPS[current]
  return (
    <div className="my-6 border bg-card">
      <ol className="grid grid-cols-2 border-b sm:grid-cols-3 xl:grid-cols-6">
        {STEPS.map((item, index) => (
          <li key={item.name} className="flex">
            <button type="button" onClick={() => setCurrent(index)} aria-current={index === current ? "step" : undefined}
              className="min-h-14 w-full px-3 py-2 text-left text-sm text-muted-foreground hover:bg-accent focus-visible:-outline-offset-2 aria-[current]:bg-accent aria-[current]:font-semibold aria-[current]:text-foreground aria-[current]:shadow-[inset_0_-3px_var(--primary)]">
              {index + 1}. {item.name}
            </button>
          </li>
        ))}
      </ol>
      <div className="space-y-4 p-4 sm:p-6 xl:min-h-112">
        <p aria-live="polite" className="max-w-[68ch]">{step.text}</p>
        {step.show}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t p-4">
        <p className="text-sm text-muted-foreground">Recorded in demo mode: scripted suggestions, real tests and timings.</p>
        <div className="flex gap-2">
          <Button variant="outline" className="h-11 border-input px-4" disabled={current === 0} onClick={() => setCurrent(current - 1)}>Previous step</Button>
          <Button className="h-11 px-4" disabled={current === STEPS.length - 1} onClick={() => setCurrent(current + 1)}>Next step</Button>
        </div>
      </div>
    </div>
  )
}
