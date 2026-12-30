import { beforeEach, expect, test, vi } from "vitest"
import samples from "./recorded.json"
import { decide, getRun, startRun } from "./recorded"

beforeEach(() => { vi.useFakeTimers() })

test("every recording plays from its first step to exactly what was recorded", async () => {
  for (const { query, run: recorded } of samples) {
    const { id, status, steps } = await startRun(query)
    expect([status, steps]).toEqual(["running", []])
    vi.advanceTimersByTime(1000)
    const early = await getRun(id)
    expect([early.status, early.steps.length, early.steps[0].done, early.attempts, early.reason]).toEqual(["running", 1, false, [], ""])
    vi.advanceTimersByTime(60_000)
    expect(await getRun(id)).toEqual({ ...recorded, id })
  }
})

test("a result is never shown before its test has finished", async () => {
  for (const { query } of samples) {
    const { id } = await startRun(query)
    for (let i = 0; i < 60; i++) {
      const run = await getRun(id)
      expect(run.attempts.length).toBe(run.steps.filter((step) => step.attempt !== null).length)
      vi.advanceTimersByTime(250)
    }
  }
})

test("a decision is kept until the recording is played again", async () => {
  const { query } = samples.find(({ run }) => run.status === "waiting")!
  const { id } = await startRun(query)
  vi.advanceTimersByTime(60_000)
  expect((await decide(await getRun(id), false)).status).toBe("rejected")
  expect((await getRun(id)).status).toBe("rejected")
  expect((await startRun(query)).status).toBe("running")
})

test("an unknown recording is reported, as the server would", async () => {
  await expect(getRun("nothing")).rejects.toMatchObject({ status: 404 })
})
