import { ChevronDown } from "lucide-react"
import type { ReactNode } from "react"
import type { Attempt } from "@/api"
import { Sql } from "@/components/Sql"
import { Timing } from "@/components/Timing"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"

/** One tested fix. Model text is always shown as plain text, never as links or HTML. */
export function ProofSheet({ attempt, number, plans = true, children }: { attempt: Attempt; number: number; plans?: boolean; children?: ReactNode }) {
  const { proof } = attempt
  return (
    <article className="proof-sheet space-y-4 p-4 sm:p-6" aria-label={`Test ${number}`}>
      <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h3 className="font-semibold">Test {number}: {attempt.kind === "index" ? "add an index" : "rewrite the query"}</h3>
        <p className={`font-semibold ${proof.passed ? "text-pass" : "text-fail"}`}>{proof.passed ? "Passed" : "Failed"}</p>
      </header>
      <Sql label="The suggested fix">{attempt.sql}</Sql>
      <p className={proof.passed ? "text-2xl font-bold sm:text-3xl" : "font-medium"}>{proof.reason}</p>
      <Timing proof={proof} />
      {attempt.reason && (
        <div className="max-w-prose text-muted-foreground">
          <p className="font-medium text-foreground">Why the AI suggested it</p>
          <p>{attempt.reason}</p>
        </div>
      )}
      {attempt.sources.some((source) => source.url) && (
        <p className="text-sm">
          Based on{" "}
          {attempt.sources.filter((source) => source.url).map((source, index) => (
            <span key={source.id}>
              {index > 0 && ", "}
              <a href={source.url} target="_blank" rel="noreferrer" className="text-primary underline underline-offset-4">
                {source.title} (PostgreSQL docs, new tab)
              </a>
            </span>
          ))}
        </p>
      )}
      {plans && proof.plan_before && (
        <Collapsible>
          <CollapsibleTrigger className="group flex min-h-11 items-center gap-1.5 text-sm font-medium text-primary">
            Query plans
            <ChevronDown aria-hidden className="size-4 transition-transform group-aria-expanded:rotate-180" />
          </CollapsibleTrigger>
          <CollapsibleContent className="space-y-3">
            <Plan title="Before" text={proof.plan_before} />
            {proof.plan_after && <Plan title="After" text={proof.plan_after} />}
          </CollapsibleContent>
        </Collapsible>
      )}
      {children && <footer className="border-t pt-4">{children}</footer>}
    </article>
  )
}

function Plan({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <h4 className="text-sm font-medium">{title}</h4>
      <pre tabIndex={0} role="region" aria-label={`Query plan ${title.toLowerCase()}`} className="overflow-x-auto bg-muted p-3 font-mono text-xs leading-relaxed">
        {text}
      </pre>
    </div>
  )
}
