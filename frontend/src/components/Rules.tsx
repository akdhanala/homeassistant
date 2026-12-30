import './Rules.css'

type Outcome = { decision: 'ok' | 'suspected'; when?: string }

// RULES in backend/app/reporting/rules.py, in the same order.
const RULES: { check: string; outcomes: Outcome[] }[] = [
  { check: 'It’s an online purchase', outcomes: [{ decision: 'suspected' }] },
  {
    check: 'The bank gives its full address',
    outcomes: [
      { decision: 'ok', when: 'a nearby place has it' },
      { decision: 'suspected', when: 'none does' },
    ],
  },
  { check: 'A nearby place has the merchant’s name', outcomes: [{ decision: 'ok' }] },
  { check: 'A nearby place has the merchant’s website', outcomes: [{ decision: 'ok' }] },
  { check: 'None of these', outcomes: [{ decision: 'suspected' }] },
]

export function Rules() {
  return (
    <>
      <ol className="rules">
        {RULES.map(({ check, outcomes }) => (
          <li key={check}>
            <h3>{check}</h3>
            <div>
              {outcomes.map(({ decision, when }) => (
                <p key={decision}>
                  <strong className={decision}>{decision}</strong>
                  {when && ` if ${when}`}
                </p>
              ))}
            </div>
          </li>
        ))}
      </ol>
      <p className="note">
        The first rule that decides wins. Nearby means within 500 m of a phone’s location on the
        day the charge was authorized, or within its GPS accuracy if that’s larger.
      </p>
    </>
  )
}
