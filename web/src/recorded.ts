// The site on GitHub Pages has no server. It plays back saved runs through the same functions as api.ts.
import { Problem, type Run, type Sample, type Settings } from "./api"
import recorded from "./recorded.json"

const STEP_MS = 1800 // half to show a step under way, half to read its result

const started = new Map<string, number>()
const decided = new Map<string, Run["status"]>()

export const getSettings = async (): Promise<Settings> => ({ model: "", demo: true })
export const getSamples = async (): Promise<Sample[]> => recorded

export function startRun(query: string): Promise<Run> {
  const id = String(recorded.findIndex((sample) => sample.query === query) + 1)
  started.set(id, Date.now())
  decided.delete(id)
  return getRun(id)
}

export async function getRun(id: string): Promise<Run> {
  const sample = recorded[Number(id) - 1]
  if (!sample) throw new Problem(404, "There is no such recording. Pick a sample query.")
  const run = { ...sample.run, id } as Run
  if (!started.has(id)) started.set(id, Date.now()) // the page was reloaded
  const position = (Date.now() - started.get(id)!) / STEP_MS
  if (position >= run.steps.length + 0.5) return { ...run, status: decided.get(id) ?? run.status }
  const finished = Math.floor(position)
  const steps = run.steps.slice(0, Math.floor(position + 0.5)).map((step, index) =>
    index < finished ? step : { ...step, done: false, attempt: null, note: "" })
  const attempts = run.attempts.slice(0, steps.filter((step) => step.attempt !== null).length)
  return { ...run, status: "running", reason: "", steps, attempts, fix_hash: null }
}

export function decide(run: Run, approved: boolean): Promise<Run> {
  decided.set(run.id, approved ? "approved" : "rejected")
  return getRun(run.id)
}
