import { useEffect, type ComponentProps, type ReactNode } from "react"
import Markdown from "react-markdown"
import remarkGfm from "remark-gfm"
import guide from "../../../docs/guide.md?raw"
import { Architecture } from "@/docs/Architecture"
import { Journey } from "@/docs/Journey"
import { Workflow } from "@/docs/Workflow"

const sections = guide.replace(/<!--[\s\S]*?-->/g, "").split(/^## /m).slice(1).map((part) => {
  const [title, ...body] = part.split("\n")
  return { id: title.toLowerCase().replace(/[^a-z0-9]+/g, "-"), title, body: body.join("\n") }
})

// The guide draws these three as Mermaid for GitHub. Here they are interactive.
function Pre({ children }: { children?: ReactNode }) {
  const code = (children as { props?: ComponentProps<"code"> } | undefined)?.props
  if (code?.className === "language-mermaid") {
    const drawing = String(code.children)
    return drawing.startsWith("sequenceDiagram") ? <Journey /> : drawing.startsWith("flowchart TD") ? <Workflow /> : <Architecture />
  }
  return <pre tabIndex={0} className="max-w-3xl overflow-x-auto bg-muted p-4 text-sm leading-relaxed">{children}</pre>
}

const components: ComponentProps<typeof Markdown>["components"] = {
  pre: ({ children }) => <Pre>{children}</Pre>,
  table: ({ children }) => <div tabIndex={0} role="region" aria-label="Table" className="overflow-x-auto"><table className="w-full min-w-xl text-sm">{children}</table></div>,
  // Installing is covered in the README, which is outside the website.
  a: ({ href, children }) => href?.startsWith("http") ? <a href={href}>{children}</a> : <>{children}</>,
}

export default function Documentation() {
  // The page loads after the browser has looked for the section in the address, so go there now.
  useEffect(() => {
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView()
  }, [])
  return (
    <>
    <h1 className="mb-10 text-3xl font-bold tracking-tight sm:text-5xl">How QueryProof works</h1>
    <div className="gap-14 lg:grid lg:grid-cols-[13rem_minmax(0,1fr)]">
      <nav aria-label="On this page" className="mb-10 lg:sticky lg:top-24 lg:mb-0 lg:max-h-[calc(100dvh-7rem)] lg:self-start lg:overflow-y-auto">
        <p className="mb-2 font-semibold">On this page</p>
        <ul className="grid grid-cols-2 gap-x-4 lg:block">
          {sections.map((section) => (
            <li key={section.id}>
              <a href={`#${section.id}`} className="flex min-h-11 items-center text-muted-foreground hover:text-foreground hover:underline lg:min-h-9">{section.title}</a>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0">
        {sections.map((section) => (
          <section key={section.id} id={section.id} aria-labelledby={`${section.id}-title`} className="mt-12 border-t pt-8 first:mt-0">
            <h2 id={`${section.id}-title`} className="mb-4 text-2xl font-bold">{section.title}</h2>
            <div className="guide leading-relaxed">
              <Markdown remarkPlugins={[remarkGfm]} components={components}>{section.body}</Markdown>
            </div>
          </section>
        ))}
      </div>
    </div>
    </>
  )
}
