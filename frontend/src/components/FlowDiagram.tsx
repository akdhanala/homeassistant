import './FlowDiagram.css'

type Arrow = { label: string; from: 'source' | 'backend' }
type Source = { name: string; detail: string; arrows: Arrow[] }

// An arrow starts at whoever starts the transfer.
const SOURCES: Source[] = [
  { name: 'Phones', detail: 'OwnTracks app', arrows: [{ label: 'locations', from: 'source' }] },
  {
    name: 'Plaid',
    detail: 'bank data',
    arrows: [
      { label: 'webhook', from: 'source' },
      { label: 'fetches changes', from: 'backend' },
    ],
  },
  {
    name: 'Overture Maps',
    detail: 'open map data',
    arrows: [{ label: 'fetches places', from: 'backend' }],
  },
]

const DESCRIPTION =
  'Three sources feed a FastAPI backend, which reads and writes one Postgres database. ' +
  'Phones send locations. ' +
  'Plaid calls a webhook when bank transactions change, and the backend then fetches them. ' +
  'The backend also downloads places from Overture Maps. Vercel starts three daily jobs in the backend.'

const TOP = 92 // of the first source
const ROW = 98 // from one source to the next
const BOX = 74 // a source's height
const BOTTOM = TOP + (SOURCES.length - 1) * ROW + BOX

function Box(props: { x: number; y: number; w: number; h: number; name: string; detail: string; kind?: string }) {
  const { x, y, w, h, name, detail, kind = 'source' } = props
  const middle = { x: x + w / 2, textAnchor: 'middle' as const }
  return (
    <g className={kind}>
      <rect x={x} y={y} width={w} height={h} rx="10" />
      <text {...middle} y={y + h / 2 - 3} className="name">{name}</text>
      <text {...middle} y={y + h / 2 + 16}>{detail}</text>
    </g>
  )
}

/** The diagram, with the database beside the backend or, on phones, below it. */
function Drawing({ tall }: { tall: boolean }) {
  const id = tall ? 'tall' : 'wide'
  const sourceWidth = tall ? 116 : 170
  const backend = tall ? { x: 232, w: 108 } : { x: 330, w: 170 }
  const center = backend.x + backend.w / 2
  const database = tall ? { x: 232, y: BOTTOM + 58, w: 108 } : { x: 606, y: (TOP + BOTTOM - BOX) / 2, w: 134 }
  const [left, right] = [sourceWidth + 5, backend.x - 5]
  const head = `url(#${id}-head)`
  return (
    <svg
      className={id}
      viewBox={tall ? `0 0 340 ${database.y + BOX + 2}` : `0 0 742 ${BOTTOM + 2}`}
      role="img"
      aria-label={DESCRIPTION}
    >
      <defs>
        <marker id={`${id}-head`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto">
          <path d="M0 0 8 4 0 8z" fill="context-stroke" />
        </marker>
      </defs>
      <Box kind="vercel" x={backend.x} y={1} w={backend.w} h={52} name="Vercel" detail="3 daily jobs" />
      <path className="arrow" d={`M${center} 55V${TOP - 4}`} markerEnd={head} />
      <Box kind="backend" x={backend.x} y={TOP} w={backend.w} h={BOTTOM - TOP} name="Backend" detail="FastAPI" />
      {SOURCES.map(({ name, detail, arrows }, row) => {
        const y = TOP + row * ROW
        return (
          <g key={name}>
            <Box x={1} y={y} w={sourceWidth} h={BOX} name={name} detail={detail} />
            {arrows.map(({ label, from }, i) => {
              const at = y + BOX / 2 + (arrows.length > 1 ? i * 34 - 12 : 4)
              const [start, end] = from === 'source' ? [left, right] : [right, left]
              return (
                <g key={label} className={from === 'source' ? 'calls' : 'fetches'}>
                  <path className="arrow" d={`M${start} ${at}H${end}`} markerEnd={head} />
                  <text x={(left + right) / 2} y={at - 8} textAnchor="middle">{label}</text>
                </g>
              )
            })}
          </g>
        )
      })}
      <path
        className="arrow"
        d={tall ? `M${center} ${BOTTOM + 8}V${database.y - 5}` : `M${backend.x + backend.w + 8} ${(TOP + BOTTOM) / 2}H${database.x - 5}`}
        markerEnd={head}
      />
      <Box kind="database" {...database} h={BOX} name="Postgres" detail="on Neon" />
    </svg>
  )
}

export function FlowDiagram() {
  return (
    <figure className="flow">
      <Drawing tall={false} />
      <Drawing tall />
      <figcaption className="note">
        Each arrow starts at whoever starts the transfer: <span className="calls">sources that call the backend</span>,
        or <span className="fetches">the backend fetching</span>.
      </figcaption>
    </figure>
  )
}
