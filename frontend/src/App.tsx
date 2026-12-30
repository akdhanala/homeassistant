import { FlowDiagram } from './components/FlowDiagram.tsx'
import { Hero } from './components/Hero.tsx'
import { Section } from './components/Section.tsx'
import { content } from './content.ts'

function App() {
  return (
    <main>
      <Hero text={content.whatItDoes} />
      <Section title="How the data flows" text={content.howTheDataFlows}>
        <FlowDiagram />
      </Section>
    </main>
  )
}

export default App
