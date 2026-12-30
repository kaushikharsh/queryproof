import { useState } from "react"
import { ALSO, corners, line, LINKS, part, PARTS } from "@/docs/parts"

export function Architecture() {
  const [chosen, setChosen] = useState("agent")
  const near = [...LINKS, ...ALSO].filter((link) => link.includes(chosen)).map(([a, b]) => part(a === chosen ? b : a).name)
  const { name, text } = part(chosen)
  return (
    <div className="my-6 border bg-card p-3 sm:p-6">
      <p className="mb-4 text-sm text-muted-foreground">Choose a part to see what it does. Dashed: uses an AI company outside your computer. Rounded: a database.</p>
      {(["wide", "narrow"] as const).map((layout) => (
        <div key={layout} role="group" aria-label="Architecture diagram"
          className={`relative ${layout === "wide" ? "hidden h-96 md:block" : "h-144 md:hidden"}`}>
          <svg aria-hidden viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 size-full">
            {[...LINKS].sort((a, b) => Number(a.includes(chosen)) - Number(b.includes(chosen))).map(([from, to]) => {
              const active = from === chosen || to === chosen
              return <path key={from + to} d={line(corners([from, to], layout))} fill="none" vectorEffect="non-scaling-stroke"
                stroke={active ? "var(--primary)" : "var(--input)"} strokeWidth={active ? 3 : 1.25} />
            })}
          </svg>
          {PARTS.map((item) => (
            <button key={item.id} type="button" aria-pressed={item.id === chosen} onClick={() => setChosen(item.id)}
              style={{ left: `${item[layout].x}%`, top: `${item[layout].y}%` }}
              className={`absolute h-12 -translate-x-1/2 -translate-y-1/2 border border-input bg-card px-1 text-sm leading-tight font-medium hover:bg-accent aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-primary-foreground
                ${layout === "wide" ? "w-[16%]" : "w-[38%]"} ${item.kind === "store" ? "rounded-2xl" : ""} ${item.kind === "outside" ? "border-dashed" : ""}`}>
              {item.name}
            </button>
          ))}
        </div>
      ))}
      <div aria-live="polite" className="mt-6 min-h-28 border-t pt-4">
        <p className="font-semibold">{name}</p>
        <p className="mt-1 max-w-[68ch]">{text}</p>
        <p className="mt-2 text-sm text-muted-foreground">Connected to: {near.join(", ")}</p>
      </div>
    </div>
  )
}
