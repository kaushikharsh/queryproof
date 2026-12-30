export type Layout = "wide" | "narrow"
export type Place = { x: number; y: number } // centre, in percent
export type Part = { id: string; name: string; text: string; wide: Place; narrow: Place; kind?: "store" | "outside" }

// Wide reads left to right. Narrow puts the parts in one column with what each one uses beside it.
export const PARTS: Part[] = [
  { id: "site", name: "Website", wide: { x: 9, y: 50 }, narrow: { x: 29, y: 5 }, text: "This website. It shows each step as it happens and sends your decision. It never runs SQL." },
  { id: "api", name: "Web API", wide: { x: 29, y: 50 }, narrow: { x: 29, y: 17 }, text: "Starts a run in the background and reports its progress. It answers this computer only, because it has no sign-in." },
  { id: "tool", name: "Your AI tool", kind: "outside", wide: { x: 9, y: 80 }, narrow: { x: 79, y: 5 }, text: "Claude, or any other tool that supports MCP. It does the thinking itself and sends what it sees to its own AI company." },
  { id: "mcp", name: "MCP server", wide: { x: 29, y: 80 }, narrow: { x: 79, y: 17 }, text: "Gives your AI tool ways to look, search and test a fix. It has no way to approve one: you get a link to the website and decide there." },
  { id: "agent", name: "Agent", wide: { x: 49, y: 50 }, narrow: { x: 50, y: 29 }, text: "Runs the workflow: look, suggest, test, try again, then wait for you. It saves every step in the app database, and applies a fix to the shop only after you approve it." },
  { id: "model", name: "Model adapter", wide: { x: 70, y: 10 }, narrow: { x: 29, y: 43 }, text: "The only part that knows which AI company is in use. Changing provider is one line in the settings." },
  { id: "guard", name: "SQL guard", wide: { x: 70, y: 30 }, narrow: { x: 29, y: 56 }, text: "Checks your query and every fix before anything runs. It has a list of what is allowed and refuses the rest." },
  { id: "library", name: "Library", wide: { x: 70, y: 50 }, narrow: { x: 29, y: 69 }, text: "Finds sections of the PostgreSQL docs, and fixes approved earlier for similar queries. It uses the AI provider to compare meanings." },
  { id: "inspector", name: "Inspector", wide: { x: 70, y: 70 }, narrow: { x: 29, y: 82 }, text: "Answers the AI's questions about tables, statistics and plans. It signs in with an account that cannot read private columns, and never passes on rows." },
  { id: "prover", name: "Prover", wide: { x: 70, y: 90 }, narrow: { x: 29, y: 95 }, text: "Applies the fix to a copy, times the query before and after, and compares the rows. It contains no AI, so a persuasive answer cannot pass a test." },
  { id: "provider", name: "AI provider", kind: "outside", wide: { x: 91, y: 10 }, narrow: { x: 79, y: 43 }, text: "The AI company QueryProof uses. It receives your query, table structure, statistics and plans." },
  { id: "app", name: "App database", kind: "store", wide: { x: 91, y: 50 }, narrow: { x: 79, y: 69 }, text: "Holds saved runs, the documentation sections and past approved fixes. It can search by meaning with pgvector." },
  { id: "shop", name: "Sample shop", kind: "store", wide: { x: 91, y: 70 }, narrow: { x: 79, y: 82 }, text: "A made-up online shop with about 2 million rows. Only an approved index changes it." },
  { id: "copy", name: "Throwaway copy", kind: "store", wide: { x: 91, y: 90 }, narrow: { x: 79, y: 95 }, text: "A fresh copy of the shop for each test, deleted straight after. A bad fix can only harm this." },
]
export const LINKS: [string, string][] = [
  ["site", "api"], ["api", "agent"], ["tool", "mcp"], ["mcp", "agent"], ["agent", "model"], ["agent", "guard"], ["agent", "library"], ["agent", "inspector"], ["agent", "prover"],
  ["model", "provider"], ["library", "provider"], ["library", "app"], ["inspector", "shop"], ["prover", "copy"], ["shop", "copy"],
]
// Listed as connections but not drawn, to keep the lines readable.
export const ALSO: [string, string][] = [["agent", "app"], ["agent", "shop"], ["mcp", "inspector"], ["mcp", "library"]]
export const part = (id: string) => PARTS.find((item) => item.id === id)!

function forward(from: string, to: string, layout: Layout): Place[] {
  const a = part(from)[layout], b = part(to)[layout]
  if (a.x === b.x) return [a, b]
  if (from === "agent" && part(to).kind === "store") { // between the boxes, straight to a database
    const [x, y] = layout === "wide" ? [59.5, b.y - 10] : [54, 36]
    return layout === "wide"
      ? [a, { x, y: a.y }, { x, y }, { x: 80.5, y }, { x: 80.5, y: b.y }, b]
      : [a, { x: a.x, y }, { x, y }, { x, y: b.y }, b]
  }
  if (layout === "narrow" && to === "agent") return [a, { x: a.x, y: 23 }, { x: b.x, y: 23 }, b]
  if (layout === "narrow" && from === "agent") return [a, { x: 3, y: a.y }, { x: 3, y: b.y }, b] // down the left side, clear of the boxes
  const x = (a.x + b.x) / 2
  return [a, { x, y: a.y }, { x, y: b.y }, b]
}

/** The corners of the line through these parts, in either direction. */
export function corners(stops: string[], layout: Layout): Place[] {
  return stops.slice(1).flatMap((to, index) => {
    const from = stops[index]
    const known = [...LINKS, ...ALSO].some(([a, b]) => a === from && b === to)
    const points = known ? forward(from, to, layout) : forward(to, from, layout).reverse()
    return index ? points.slice(1) : points
  })
}

export const line = (points: Place[]) => `M${points.map(({ x, y }) => `${x} ${y}`).join("L")}`
