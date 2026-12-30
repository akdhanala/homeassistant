import type { ReactNode } from 'react'
import { Prose } from './Prose.tsx'

type Props = { title: string; text: string; tint?: boolean; children: ReactNode }

/** A full-width band: the title and text on one side, what they explain on the other. */
export function Section({ title, text, tint = false, children }: Props) {
  return (
    <section className={tint ? 'band tint' : 'band'}>
      <div className="columns">
        <div>
          <h2>{title}</h2>
          <Prose text={text} />
        </div>
        <div>{children}</div>
      </div>
    </section>
  )
}
