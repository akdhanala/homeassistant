# homeassistant

Receives [OwnTracks](https://owntracks.org) location updates over HTTP and stores them in Postgres.

The repo holds two applications:

- `backend/`: the FastAPI app. Run every `uv` command below from this folder.
- `frontend/`: a [React](https://react.dev) app in TypeScript, built with [Vite](https://vite.dev). It's one page that explains how the project works; its text is in `src/content.ts`.

## Run

```sh
cd backend
export HOMEASSISTANT_DATABASE_URL=postgresql://user:pass@localhost/homeassistant
export OWNTRACKS_USERS="alice-iphone:<password>,bob-pixel:<password>"
uv run uvicorn app.main:app --host 127.0.0.1
```

The database tables are created, and later migrated, on startup.

### Phones

Only phones listed in `OWNTRACKS_USERS` (comma-separated `username:password` pairs) can post. Generate a password per phone:

```sh
python -c "import secrets; print(secrets.token_urlsafe(24))"
```

In the OwnTracks app: Settings → Mode **HTTP**, URL `https://<host>/owntracks/update`, and under *Identification* enter that phone's username and password (on iOS also turn on *Authentication*). A wrong password gets a 401, which the app queues and retries, so fix it on the phone to clear the backlog.

Each location is stored in `location_history` with whatever else the phone sends, such as battery level, the regions it's in and any point of interest name; photos aren't kept. Altitude, speed, course, pressure, motion, connection and monitoring mode, plus the name and access point of the phone's Wi-Fi network, are sent only if extended data is turned on in the app's settings.

### HTTPS

Basic auth sends the password in the clear, so expose the app only through a TLS reverse proxy. With [Caddy](https://caddyserver.com), which gets a certificate automatically:

```
example.com {
    reverse_proxy localhost:8000
}
```

Uvicorn listens on `127.0.0.1` so it's reachable only through the proxy.

### Bank transactions (Plaid)

Transactions from linked banks are pulled with Plaid's [`/transactions/sync`](https://plaid.com/docs/api/products/transactions/#transactionssync) into the `transactions` table. The fields the app uses have their own columns, and `raw` has all that Plaid sent. This is optional: with `PLAID_ACCESS_TOKENS` unset, nothing syncs.

1. Install the [Plaid CLI](https://plaid.com/docs/resources/cli/) (`brew install plaid/plaid-cli/plaid`), then run `plaid login`. Get Production keys with `plaid trial`, which is free for up to 10 banks.
2. Link each bank with `plaid link --products transactions`. This gives 90 days of history.
3. Set these environment variables, in `.env` at the top of the repo and in the Vercel project settings:

   ```sh
   PLAID_CLIENT_ID=...
   PLAID_SECRET=...
   PLAID_ENV=production            # or sandbox; required
   PLAID_ACCESS_TOKENS="chase:access-production-...,amex:access-production-..."
   ```

   `PLAID_ACCESS_TOKENS` is comma-separated `alias:access_token` pairs. The alias is stored with each transaction.
4. Backfill once, locally. A first sync can be too slow to run inside a request:

   ```sh
   uv run --env-file ../.env python -m app.plaid.sync
   ```

5. Set `CRON_SECRET` in the Vercel project settings to a random string of at least 16 characters, then deploy. Vercel sends it with each scheduled sync, and without it every sync gets a 401. Changing it later also needs a redeploy.

   ```sh
   python -c "import secrets; print(secrets.token_urlsafe(24))"
   ```

6. Once it's deployed, tell Plaid where to send each bank's [webhooks](https://plaid.com/docs/api/webhooks/), using the app's production domain:

   ```sh
   uv run --env-file ../.env python -m app.plaid.webhooks https://<host>
   ```

   Plaid then sends each URL a test webhook, so look for a 200 from `/plaid/webhook/<alias>` in Vercel's logs. Backfill and run this again after adding a bank, and run it again after renaming one or changing the domain.

After that, Plaid calls `POST /plaid/webhook/<alias>` when a bank's transactions change, and the app syncs that bank. Plaid [typically checks each bank one to four times a day](https://plaid.com/docs/transactions/). The app rejects webhooks that Plaid didn't sign, or signed more than 5 minutes ago. If a sync fails, or the bank was already tried in the last 10 minutes, Plaid sends the webhook again later, for up to 24 hours.

In case webhooks are missed, a [Vercel Schedule](https://vercel.com/docs/schedules) in `vercel.json` also calls `POST /plaid/sync` to sync every bank daily at 06:00 UTC, starting up to 15 minutes late on Hobby.

If a bank fails in the daily sync, the others still sync. If the sync runs out of time (240 seconds in total), the banks it hadn't finished wait for their next webhook or the next run. Either way the run shows as failed in Vercel, and the next one picks up where each bank last succeeded. To retry sooner, run the schedule by hand from the Vercel dashboard or with `vercel schedules invoke plaid-sync`. Wait 10 minutes first: a bank tried more recently than that is skipped, and the run still succeeds.

Amounts use Plaid's sign, so positive means money out of the account.

### Apple Wallet

An iOS shortcut can send each Apple Pay tap to `POST /wallet/transactions`, which stores it in `wallet_transactions`. For now the JSON is kept as sent, in `raw`, because Apple doesn't document what the shortcut gets. Only what Postgres can't store is changed: null characters and broken Unicode become `�`, and the numbers `NaN` and infinity become the text `nan`, `inf` or `-inf`.

A row means a tap, not a charge: users report that the shortcut can run for a declined payment, or not at all.

To set it up on the iPhone:

1. Get the login header, using the phone's name and password from `OWNTRACKS_USERS`:

   ```sh
   python3 -c "import base64, getpass; print('Basic', base64.b64encode(f'{input(\"Name: \")}:{getpass.getpass()}'.encode()).decode())"
   ```

   Anyone who can see the shortcut can read the password from this, so don't share or export the shortcut.
2. In Shortcuts → Automation, add a **Wallet** automation (**Transaction** before iOS 26). Choose the cards and **Run Immediately**. Put each card in only one automation, or its taps are stored twice. If there's a Privacy setting called **Allow Running When Locked**, turn it on.
3. Add the action **Get Current Location**. A slow or failed location might stop the tap from being sent; we haven't checked. If taps go missing, remove this step first.
4. Add **Get Contents of URL** with the URL `https://<host>/wallet/transactions`, the method **POST** and a header `Authorization` with the value from step 1. Set the request body to **JSON**, with these fields, all of type Text:

   | Field | Value |
   | --- | --- |
   | `input` | Shortcut Input, as a whole |
   | `amount`, `merchant`, `card`, `name` | Shortcut Input, with that property chosen |
   | `latitude`, `longitude` | Current Location, with that property chosen |

5. Run it once with the play button and allow what it asks for. This stores a row without a purchase in it, which you can delete.

Then buy something with the phone locked, and look at what arrived:

```sql
SELECT id, received_at, jsonb_pretty(raw) FROM wallet_transactions ORDER BY id DESC LIMIT 5;
```

Check that:

- There's exactly one new row, from about when you paid.
- `amount`, `merchant`, `card` and `name` are filled in. Note how the amount is written, such as `$4.50` or `4.5`.
- `input` holds anything the other fields don't.
- `latitude` and `longitude` are where you paid.

If there's no row, look for the request in Vercel's logs. A 401 means the header is wrong, and a 422 that the body isn't a JSON object. No request at all means the shortcut didn't get that far.

### Places

A schedule in `vercel.json` calls `POST /places-refresh` daily at 09:00 UTC, also with `CRON_SECRET`. It fills the `places` table with the shops, restaurants and other places that [Overture Maps](https://docs.overturemaps.org/guides/places/) lists around the phones' recent locations, and deletes the others, except those that a [credit card report](#credit-card-reports) links to. Overture is free and needs no account.

Locations up to 2.5 km apart are grouped into a cluster, and each cluster gets the smallest box, at any angle, that holds it plus 500 m on every side. Boxes that overlap are combined into one area, so no place is loaded twice. The areas are stored in `place_clusters`.

Overture releases new data monthly, so most runs load only clusters that are new or that have outgrown their area. A new release reloads them all, with areas fitted to the clusters again. If a run fails or takes over 240 seconds, it shows as failed in Vercel, and the next one loads the clusters that are left. To retry sooner, run `vercel schedules invoke places-refresh`.

"Recently" means the last 30 days. To keep fewer places, set `PLACES_LOOKBACK_DAYS` to a lower number in the Vercel project settings, then redeploy. Postgres keeps the space of deleted places for new ones; to give it back to Neon, run `VACUUM FULL places`. A cluster that would take the table over 1,000,000 places, about 400 MB, isn't loaded, and the run fails.

### Credit card reports

Another schedule calls `POST /reporting/creditcard` daily at 12:00 UTC, also with `CRON_SECRET`. It gives each transaction that has none yet, and was synced before the last successful [places refresh](#places), a report in `credit_card_reports`, with a decision, a reason and, if a place matched, links to the place (`place_id`) and to the phone location nearest it (`location_id`). The first rule that matches decides:

1. An online purchase is `suspected`.
2. If the bank gives the charge's full address (street, city and postcode), that decides it: `ok` if a place near a phone on the day the charge was authorized has exactly that address, otherwise `suspected`. Case, accents, punctuation, the last four digits of a ZIP+4 and common street abbreviations, such as "St" for "Street", don't matter. A partial address is ignored.
3. If the merchant's name or website matches a place near a phone that day, it's `ok`. If there's no merchant name, the bank's own text for the charge is used.
4. Anything else is `suspected`, including charges from days without phone locations.

A report is final: a charge isn't checked again when it posts or when more locations arrive. So a run leaves out charges added or changed since the last successful places refresh started, as the places near them may not be loaded yet. A later run reports on those. If the refresh keeps failing, new charges get no reports until it succeeds.

## Run the frontend

This needs Node 26, the version Vercel builds with.

```sh
cd frontend
npm ci
npm run dev
```

The other scripts:

- `npm run typecheck` checks the types.
- `npm run build` checks the types, then builds the site into `dist/`. Vercel runs this too, so a type error stops both halves from deploying.
- `npm run preview` serves the last build.

## Change the database

Tables are defined as [SQLAlchemy](https://docs.sqlalchemy.org) models in `backend/app/models.py`, and [Alembic](https://alembic.sqlalchemy.org) migrations in `backend/app/migrations/versions` bring a database up to date with them. To change a table, edit its model, then generate a migration by comparing the models with an up-to-date **development** database:

```sh
export HOMEASSISTANT_DATABASE_URL=postgresql://user:pass@localhost/homeassistant
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "Add battery to location_history"
```

Read the generated file before committing it: Alembic sees a renamed column as one dropped and one added, which loses its data. If a migration changes existing rows, add a test that inserts rows at the previous revision, upgrades, and checks them. The end-to-end tests fail if the models and migrations disagree.

The app runs new migrations when it starts, so deploying is enough. A migration that fails is rolled back and stops the app from starting.

## Deploy

One Vercel project, connected to this repo, deploys `backend/` and `frontend/` together as [services](https://vercel.com/docs/services), which are in Beta. The top-level `vercel.json` defines them, so the project's Root Directory setting must be empty.

Its `rewrites` send each backend path to the backend and everything else to the frontend. When you add a backend route outside the paths listed there, add a rewrite for it above the last one; a unit test fails without it.

Only `main` is deployed, and every push to it rebuilds both services. `vercel.json` turns off Vercel's previews of other branches, which could otherwise migrate the production database. Keep the project's Ignored Build Step setting on **Only build production** too, for older branches without that file.

### Switch from the backend-only project

Do this between 12:30 and 05:30 UTC, away from the daily schedules, with nothing else pushed to `main`:

1. In the project's Build and Deployment settings, clear **Root Directory**, turn off **Skip deployment** beneath it, and save. Don't redeploy.
2. Merge the change that adds the top-level `vercel.json` right away. Merging it before step 1 would delete the schedules.
3. Check `/health`, `/`, `vercel schedules list` and `vercel schedules invoke plaid-sync`.

To undo it:

1. Use **Instant Rollback** to the deployment from just before the merge. The Hobby plan can only go back one.
2. Check that the three schedules are still there.
3. Set Root Directory back to `backend`, then revert the merge.
4. Promote the revert's deployment. After a rollback, new pushes don't go live until you promote one.

## Test

```sh
uv run pytest
```

### End-to-end tests

These run the app as a real server against Postgres 17, which [Testcontainers](https://testcontainers.com) starts in Docker. They're left out of `uv run pytest`; run them with:

```sh
uv run pytest -m e2e
```

They're skipped if Docker isn't running. With Colima, Testcontainers mounts the socket from inside the VM (`/var/run/docker.sock`), so nothing extra is needed.

The Plaid sync tests call Plaid's sandbox and read credentials only from `.env.test`, never from `.env`. Create it at the top of the repo with your **sandbox** keys:

```sh
PLAID_CLIENT_ID=...
PLAID_SECRET=...      # the sandbox secret
PLAID_ENV=sandbox     # anything else fails the tests
```

Without `.env.test` those tests are skipped. Each run links a new sandbox bank and removes it afterwards. `.gitignore` covers every `.env*` file.

## License

[MIT](LICENSE)
