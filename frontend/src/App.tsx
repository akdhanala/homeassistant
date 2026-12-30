import { Day } from './components/Day.tsx'
import { FlowDiagram } from './components/FlowDiagram.tsx'
import { Hero } from './components/Hero.tsx'
import { Rules } from './components/Rules.tsx'
import { Section } from './components/Section.tsx'
import { Stack } from './components/Stack.tsx'
import { Tables } from './components/Tables.tsx'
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
      <Section title="What’s stored" text={content.whatsStored} tint>
        <Tables />
      </Section>
      <Section title="How it’s built and deployed" text={content.howItsBuilt}>
        <Stack />
      </Section>
    </main>
  )
}

export default App
