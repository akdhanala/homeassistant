import './Day.css'

// The schedules in vercel.json.
const JOBS = [
  { hour: 6, name: 'Bank sync', does: 'Fetches what changed at every linked bank.' },
  { hour: 9, name: 'Places refresh', does: 'Loads places around the phones’ recent locations, 30 days by default.' },
  { hour: 12, name: 'Credit card report', does: 'Judges charges synced before the last successful places refresh began.' },
]

export function Day() {
  return (
    <div className="day">
      <div className="hours" aria-hidden="true">
        {JOBS.map(({ hour }) => (
          <i key={hour} style={{ left: `${(hour / 24) * 100}%` }} />
        ))}
        <span>00:00</span>
        <span>24:00</span>
      </div>
      <ol>
        {JOBS.map(({ hour, name, does }) => (
          <li key={hour}>
            <time>{String(hour).padStart(2, '0')}:00</time>
            <h3>{name}</h3>
            <p>{does}</p>
          </li>
        ))}
      </ol>
      <p className="note">Vercel starts each job. Times are in UTC.</p>
    </div>
  )
}
