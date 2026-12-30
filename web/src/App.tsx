import { lazy, Suspense, useEffect, useState, type MouseEvent } from "react"
import { TryIt } from "@/try/TryIt"

const Documentation = lazy(() => import("@/docs/Documentation"))
const HOME = import.meta.env.BASE_URL, DOCS = `${HOME}docs`
const PAGES = [
  { path: HOME, name: "Try it" },
  { path: DOCS, name: "Documentation" },
]

export default function App() {
  const [path, setPath] = useState(location.pathname)
  const docs = path === DOCS

  useEffect(() => {
    const update = () => setPath(location.pathname)
    addEventListener("popstate", update)
    return () => removeEventListener("popstate", update)
  }, [])
  useEffect(() => {
    document.title = docs ? "Documentation | QueryProof" : "QueryProof"
  }, [docs])

  function open(event: MouseEvent, to: string) {
    if (event.metaKey || event.ctrlKey || event.shiftKey) return // let the browser open a new tab
    event.preventDefault()
    if (to === path) return
    history.pushState(null, "", to)
    setPath(to)
    scrollTo(0, 0)
  }

  return (
    <>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:bg-card focus:px-4 focus:py-3">
        Skip to content
      </a>
      <header className="sticky top-0 z-20 border-b bg-background">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-2 px-4 sm:px-6">
          <a href={HOME} onClick={(event) => open(event, HOME)} className="flex min-h-11 items-center gap-2.5 text-lg font-bold">
            <span aria-hidden className="grid w-6 gap-1">
              <span className="h-1.5 bg-foreground" />
              <span className="h-1.5 w-1.5 bg-pass" />
            </span>
            <span className="max-[359px]:sr-only">QueryProof</span>
          </a>
          <nav aria-label="Pages" className="flex sm:gap-1">
            {PAGES.map((page) => (
              <a key={page.path} href={page.path} onClick={(event) => open(event, page.path)}
                aria-current={path === page.path ? "page" : undefined}
                className="flex min-h-11 items-center px-2 whitespace-nowrap text-muted-foreground hover:text-foreground aria-[current]:font-semibold aria-[current]:text-foreground aria-[current]:shadow-[inset_0_-3px_var(--primary)]">
                {page.name}
              </a>
            ))}
          </nav>
        </div>
      </header>
      <main id="main" tabIndex={-1} className="mx-auto max-w-6xl px-4 pt-8 pb-24 outline-none sm:px-6 sm:pt-12">
        {docs ? <Suspense fallback={<p>Loading the documentation.</p>}><Documentation /></Suspense> : <TryIt />}
      </main>
    </>
  )
}
