import { Day } from './components/Day.tsx'
import { FlowDiagram } from './components/FlowDiagram.tsx'
import { Hero } from './components/Hero.tsx'
import { Rules } from './components/Rules.tsx'
import { Section } from './components/Section.tsx'
import { content } from './content.ts'

function App() {
  return (
    <main>
      <Hero text={content.whatItDoes} />
      <Section title="How the data flows" text={content.howTheDataFlows}>
        <FlowDiagram />
      </Section>
      <Section title="A day in the backend" text={content.aDayInTheBackend} tint>
        <Day />
      </Section>
      <Section title="How a charge is judged" text={content.howAChargeIsJudged}>
        <Rules />
      </Section>
    </main>
  )
}

export default App
