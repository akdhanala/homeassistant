import { Hero } from './components/Hero.tsx'
import { content } from './content.ts'

function App() {
  return (
    <main>
      <Hero text={content.whatItDoes} />
    </main>
  )
}

export default App
