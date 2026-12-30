export function Sql({ children, label }: { children: string; label: string }) {
  return (
    <pre role="group" aria-label={label} className="bg-muted p-3 font-mono text-sm leading-relaxed break-words whitespace-pre-wrap">
      <code>{children}</code>
    </pre>
  )
}
