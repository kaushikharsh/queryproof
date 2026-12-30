import { useState } from "react"
import { decide, RECORDED, type Problem, type Run, type Step } from "@/api"
import { ProofSheet } from "@/components/ProofSheet"
import { Sql } from "@/components/Sql"
import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"

function headline(run: Run) {
  const kind = run.attempts.at(-1)?.kind
  switch (run.status) {
    case "running": return "Working on your query"
    case "applying": return "Creating the index"
    case "waiting": return "This fix passed. Do you approve it?"
    case "approved":
      if (RECORDED) return "Approved, in this recording"
      return kind === "index" ? "Approved. The index is in place." : "Approved. Now change the query in your app."
    case "rejected": return "Rejected. Nothing was changed."
    case "no_fix": return "This query does not need a fix"
    case "failed": return "No fix found"
  }
}

function describe(step: Step) {
  switch (step.tool) {
    case "describe_table": return `Looked at the ${step.detail} table`
    case "column_stats": return `Checked the values in ${step.detail}`
    case "explain": return "Measured another query plan"
    case "search_docs": return `Searched the PostgreSQL docs for: ${step.detail}`
    case "propose_fix": return step.done ? "Suggested a fix" : "Testing a fix on a copy of the database"
    default: return "Finished"
  }
}

export function RunView({ run, onChange }: { run: Run; onChange: (run: Run) => void }) {
  const last = run.attempts.length - 1
  const passed = run.attempts[last]?.proof.passed && run.status !== "running"
  // The passing test moves to the top, where the decision is.
  const steps = run.steps.filter((step) => step.tool !== "no_fix_needed" && !(passed && step.attempt === last))
  const thinking = run.status === "running" && run.steps.every((step) => step.done)
  return (
    <div className="space-y-6">
      <div aria-live="polite">
        <h2 className="text-2xl font-bold">{headline(run)}</h2>
        {(run.status === "no_fix" || run.status === "failed") && <p className="mt-2 max-w-prose">{run.reason}</p>}
      </div>
      {passed && (
        <ProofSheet attempt={run.attempts[last]} number={last + 1}>
          {run.status === "waiting" && <Decision run={run} onChange={onChange} />}
          {run.status === "approved" && run.attempts[last].kind === "rewrite" && <CopyQuery sql={run.attempts[last].sql} />}
        </ProofSheet>
      )}
      {passed && <h2 className="pt-4 text-xl font-bold">How it got there</h2>}
      <ol className="space-y-6">
        <li className="space-y-2">
          <p className="text-muted-foreground">Measured this query and read its plan</p>
          <Sql label="The slow query">{run.query}</Sql>
        </li>
        {steps.map((step, index) => (
          <li key={index}>
            {step.attempt !== null
              ? <ProofSheet attempt={run.attempts[step.attempt]} number={step.attempt + 1} />
              : <p className="text-muted-foreground">{describe(step)}</p>}
            {step.note && <p className="text-fail">Refused before testing. {step.note.replace("Not tested. ", "")}</p>}
          </li>
        ))}
        {thinking && <li className="text-muted-foreground">Choosing the next step</li>}
      </ol>
    </div>
  )
}

function Decision({ run, onChange }: { run: Run; onChange: (run: Run) => void }) {
  const [problem, setProblem] = useState("")
  const [saving, setSaving] = useState(false)
  const fix = run.attempts.at(-1)!

  async function choose(approved: boolean) {
    setSaving(true)
    setProblem("")
    try {
      onChange(await decide(run, approved))
    } catch (error) {
      setProblem((error as Problem).message)
      setSaving(false)
    }
  }

  return (
    <div className="space-y-3">
      <p className="max-w-prose text-muted-foreground">
        {RECORDED
          ? "This is a recording, so your choice changes nothing. In the full app, only an approved index is created."
          : fix.kind === "index"
            ? "Approving creates the index in this website's sample shop."
            : "Approving saves the new query for you to copy. It changes nothing in the database."}
      </p>
      <div className="flex flex-wrap gap-3">
        {fix.kind === "index" ? (
          <AlertDialog>
            <AlertDialogTrigger render={<Button size="lg" disabled={saving} className="h-11 px-5 text-base" />}>Approve index</AlertDialogTrigger>
            <AlertDialogContent>
              <AlertDialogHeader>
                <AlertDialogTitle>Create this index?</AlertDialogTitle>
                <AlertDialogDescription>It speeds up this query, but takes up space and makes changes to the table a little slower.</AlertDialogDescription>
              </AlertDialogHeader>
              <Sql label="The index to create">{fix.sql}</Sql>
              <AlertDialogFooter>
                <AlertDialogCancel className="h-11">Cancel</AlertDialogCancel>
                <AlertDialogAction className="h-11" disabled={saving} onClick={() => choose(true)}>Approve index</AlertDialogAction>
              </AlertDialogFooter>
            </AlertDialogContent>
          </AlertDialog>
        ) : (
          <Button size="lg" disabled={saving} onClick={() => choose(true)} className="h-11 px-5 text-base">Approve rewrite</Button>
        )}
        <Button size="lg" variant="outline" disabled={saving} onClick={() => choose(false)} className="h-11 border-input px-5 text-base">Reject</Button>
      </div>
      {problem && <p role="alert" className="text-fail">{problem}</p>}
    </div>
  )
}

function CopyQuery({ sql }: { sql: string }) {
  const [copied, setCopied] = useState("")
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button variant="outline" size="lg" className="h-11 border-input px-5 text-base"
        onClick={() => navigator.clipboard.writeText(sql).then(() => setCopied("Copied"), () => setCopied("Could not copy. Select the text instead."))}>
        Copy new query
      </Button>
      <p aria-live="polite" className="text-sm text-muted-foreground">{copied}</p>
    </div>
  )
}
