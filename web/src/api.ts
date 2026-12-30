import * as recorded from "./recorded"

/** True on GitHub Pages, which has no server: runs there are recordings. */
export const RECORDED = import.meta.env.MODE === "pages"
export const REPOSITORY = "https://github.com/kaushikharsh/queryproof"

export type Proof = {
  passed: boolean
  reason: string
  before_ms: number | null
  after_ms: number | null
  speedup: number | null
  plan_before: string
  plan_after: string
}
export type Attempt = {
  kind: "index" | "rewrite"
  sql: string
  reason: string
  sources: { id: string; title: string; url: string }[]
  proof: Proof
}
export type Step = { tool: string; detail: string; done: boolean; attempt: number | null; note: string }
export type Run = {
  id: string
  query: string
  status: "running" | "waiting" | "applying" | "approved" | "rejected" | "no_fix" | "failed"
  reason: string
  attempts: Attempt[]
  steps: Step[]
  fix_hash: string | null
}
export type Sample = { title: string; about: string; query: string }
export type Settings = { model: string; demo: boolean }

/** A refusal or fault, worded for the person reading the page. */
export class Problem extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

const NO_ANSWER = "The QueryProof server is not answering. Check that it is still running in your terminal."

async function call<T>(path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, body === undefined ? undefined : {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    })
  } catch {
    throw new Problem(0, NO_ANSWER)
  }
  const answer = await response.json().catch(() => null)
  if (!response.ok || answer === null) throw new Problem(response.status, answer?.error?.message ?? NO_ANSWER)
  return answer
}

export const getSettings = () => RECORDED ? recorded.getSettings() : call<Settings>("/settings")
export const getSamples = () => RECORDED ? recorded.getSamples() : call<Sample[]>("/samples")
export const startRun = (query: string) => RECORDED ? recorded.startRun(query) : call<Run>("/runs", { query })
export const getRun = (id: string) => RECORDED ? recorded.getRun(id) : call<Run>(`/runs/${encodeURIComponent(id)}`)
export const decide = (run: Run, approved: boolean) =>
  RECORDED ? recorded.decide(run, approved) : call<Run>(`/runs/${run.id}/decision`, { approved, fix_hash: run.fix_hash })
