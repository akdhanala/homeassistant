import './Stack.css'

const PARTS = [
  { part: 'Backend', tools: 'FastAPI', detail: 'Python 3.14' },
  { part: 'Frontend', tools: 'React', detail: 'TypeScript, built with Vite' },
  { part: 'Database', tools: 'Postgres on Neon', detail: 'Migrations run when the app starts' },
  { part: 'Hosting', tools: 'Vercel', detail: 'One project; each push to main deploys both halves' },
]

export function Stack() {
  return (
    <dl className="stack">
      {PARTS.map(({ part, tools, detail }) => (
        <div key={part}>
          <dt>{part}</dt>
          <dd>
            <strong>{tools}</strong>
            {detail}
          </dd>
        </div>
      ))}
    </dl>
  )
}
