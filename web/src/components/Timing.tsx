import type { Proof } from "@/api"

export function milliseconds(ms: number) {
  return `${ms >= 100 ? ms.toFixed(0) : ms >= 1 ? ms.toFixed(1) : ms.toFixed(3)} ms`
}

/** Before and after, drawn to the same scale: the shorter bar is the finding. */
export function Timing({ proof }: { proof: Proof }) {
  if (proof.before_ms === null || proof.after_ms === null) return null
  const longest = Math.max(proof.before_ms, proof.after_ms)
  const rows = [
    { name: "Before", ms: proof.before_ms, ink: "bg-foreground/70" },
    { name: "After", ms: proof.after_ms, ink: proof.passed ? "bg-pass" : "bg-fail" },
  ]
  return (
    <dl className="grid grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-2">
      {rows.map((row) => (
        <div key={row.name} className="contents">
          <dt className="text-sm">{row.name}</dt>
          <dd aria-hidden className="h-5">
            <div className={`draw-bar h-full min-w-0.5 ${row.ink}`} style={{ width: `${(row.ms / longest) * 100}%` }} />
          </dd>
          <dd className="text-right text-sm tabular-nums">{milliseconds(row.ms)}</dd>
        </div>
      ))}
    </dl>
  )
}
