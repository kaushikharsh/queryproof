import { useEffect, useRef, useState, type FormEvent } from "react"
import { getRun, getSamples, getSettings, Problem, RECORDED, REPOSITORY, startRun, type Run, type Sample, type Settings } from "@/api"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { RunView } from "@/try/RunView"

const POLL_MS = 400
const working = (run: Run | null) => run?.status === "running" || run?.status === "applying"

export function TryIt() {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [samples, setSamples] = useState<Sample[]>([])
  const [query, setQuery] = useState("")
  const [runId, setRunId] = useState(() => new URLSearchParams(location.search).get("run"))
  const [run, setRun] = useState<Run | null>(null)
  const [problem, setProblem] = useState("")
  const [starting, setStarting] = useState(false)
  const result = useRef<HTMLElement>(null)
  const justStarted = useRef(false)

  useEffect(() => {
    Promise.all([getSettings(), getSamples()]).then(([settings, samples]) => {
      setSettings(settings)
      setSamples(samples)
      setQuery((current) => current || samples[0].query)
    }, (error: Problem) => setProblem(error.message))
  }, [])

  // On a phone the result is below the form, so bring it into view once it is there.
  useEffect(() => {
    if (!justStarted.current) return
    justStarted.current = false
    if (matchMedia("(max-width: 1023px)").matches) result.current?.scrollIntoView({ behavior: "smooth" })
  }, [runId])

  // Follow the run in the address bar, so reloading the page keeps it.
  useEffect(() => {
    if (!runId) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    async function follow() {
      let again = true
      try {
        const latest = await getRun(runId!)
        if (stopped) return
        setRun(latest)
        setProblem("")
        again = working(latest)
      } catch (error) {
        if (stopped) return
        setProblem((error as Problem).message)
        again = (error as Problem).status !== 404
      }
      if (again) timer = setTimeout(follow, POLL_MS)
    }
    follow()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [runId])

  async function start(event: FormEvent) {
    event.preventDefault()
    setStarting(true)
    setProblem("")
    try {
      const next = await startRun(query)
      history.replaceState(null, "", `${import.meta.env.BASE_URL}?run=${next.id}`)
      setRun(next)
      setRunId(next.id)
      justStarted.current = true
    } catch (error) {
      setProblem((error as Problem).message)
    } finally {
      setStarting(false)
    }
  }

  const busy = starting || working(run)
  return (
    <>
      <h1 className="max-w-2xl text-3xl font-bold tracking-tight sm:text-5xl">Fix a slow query and see the proof</h1>
      <p className="mt-4 max-w-prose text-lg text-muted-foreground">
        An AI suggests a fix. QueryProof tests it on a copy of the database, then waits for you to approve it.
      </p>
      {RECORDED && (
        <p className="mt-4 max-w-prose">
          This online demo plays back real runs, recorded on 30 December 2026. To test your own query, <a href={`${REPOSITORY}#install`} className="text-primary underline underline-offset-4">run QueryProof on your computer</a>.
        </p>
      )}
      <div className="mt-10 grid gap-10 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:gap-14">
        <form onSubmit={start} className="space-y-6">
          <fieldset disabled={busy} className="min-w-0">
            <legend className="mb-2 font-semibold">Pick a sample query</legend>
            <div className="border-y">
              {samples.map((sample) => (
                <label key={sample.title}
                  className="flex min-h-11 cursor-pointer items-start gap-3 border-b px-2 py-3 last:border-b-0 hover:bg-accent has-checked:bg-accent has-focus-visible:outline-2 has-focus-visible:outline-ring">
                  <input type="radio" name="sample" checked={query === sample.query} onChange={() => setQuery(sample.query)}
                    className="mt-1 size-4 accent-primary outline-none" />
                  <span>
                    <span className="block font-medium">{sample.title}</span>
                    <span className="block text-sm text-muted-foreground">{sample.about}</span>
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
          <div>
            <label htmlFor="query" className="mb-2 block font-semibold">{settings?.demo ? "The query" : "Or write your own"}</label>
            <Textarea id="query" value={query} onChange={(event) => setQuery(event.target.value)} rows={6} spellCheck={false}
              autoCapitalize="off" required maxLength={20_000} readOnly={settings?.demo} disabled={busy}
              aria-describedby="query-help" className="bg-card font-mono text-base leading-relaxed md:text-sm" />
            <p id="query-help" className="mt-2 text-sm text-muted-foreground">
              {RECORDED
                ? "The AI's suggestions, the tests and the timings are all from the recorded run. The pauses between steps are not."
                : settings?.demo
                ? "Demo mode: suggestions are scripted for these samples, so no AI is called. The tests and timings are real."
                : "One SELECT on the sample shop. Your query goes to the AI provider, so leave out anything private."}
            </p>
          </div>
          <Button type="submit" size="lg" disabled={busy || !query.trim()} className="h-11 w-full text-base">
            {RECORDED ? (busy ? "Playing the recording" : "Play the recording") : busy ? "Finding a fix" : "Find a fix"}
          </Button>
        </form>
        <section ref={result} aria-label="Result" className={`min-w-0 scroll-mt-20 ${run ? "max-lg:min-h-dvh" : ""}`}>
          {problem && (
            <Alert variant="destructive" className="mb-6 bg-card">
              <AlertTitle>That did not work</AlertTitle>
              <AlertDescription>{problem}</AlertDescription>
            </Alert>
          )}
          {run ? <RunView run={run} onChange={setRun} /> : (
            <div className="border border-dashed border-input p-6 text-muted-foreground sm:p-10">
              <p className="font-medium text-foreground">Each test will appear here</p>
              <p className="mt-1 max-w-prose">
                You will see what the AI looked at, every fix it tried, and how fast the query ran before and after.
              </p>
            </div>
          )}
        </section>
      </div>
    </>
  )
}
