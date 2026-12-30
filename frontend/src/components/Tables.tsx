import './Tables.css'

// From backend/app/models.py: the report's columns that point at other tables.
const LINKS = [
  { column: 'transaction_id', table: 'transactions', holds: 'Bank transactions from Plaid' },
  { column: 'place_id', table: 'places', holds: 'Shops, restaurants and other places', ifMatched: true },
  { column: 'location_id', table: 'location_history', holds: 'Where each phone was, and when', ifMatched: true },
]
const OTHERS = [
  { table: 'plaid_sync', holds: 'How far each bank has synced' },
  { table: 'place_clusters', holds: 'The areas whose places are loaded' },
  { table: 'places_refresh', holds: 'When the last successful places refresh began' },
]

export function Tables() {
  return (
    <div className="tables">
      <div className="report">
        <h3><code>credit_card_reports</code></h3>
        <p>A decision and a reason for each charge, linked to:</p>
      </div>
      <ul className="links">
        {LINKS.map(({ column, table, holds, ifMatched }) => (
          <li key={column}>
            <div className="column">
              <code>{column}</code>
              {ifMatched && <small>if a place matched</small>}
            </div>
            <div className="target">
              <h3><code>{table}</code></h3>
              <p>{holds}</p>
            </div>
          </li>
        ))}
      </ul>
      <ul className="others">
        {OTHERS.map(({ table, holds }) => (
          <li key={table}>
            <h3><code>{table}</code></h3>
            <p>{holds}</p>
          </li>
        ))}
      </ul>
    </div>
  )
}
