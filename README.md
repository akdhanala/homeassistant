# homeassistant

Receives [OwnTracks](https://owntracks.org) location updates over HTTP and stores them in Postgres.

## Run

```sh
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

Transactions from linked banks are pulled with Plaid's [`/transactions/sync`](https://plaid.com/docs/api/products/transactions/#transactionssync) into the `transactions` table. This is optional: with `PLAID_ACCESS_TOKENS` unset, nothing syncs.

1. Install the [Plaid CLI](https://plaid.com/docs/resources/cli/) (`brew install plaid/plaid-cli/plaid`), then run `plaid login`. Get Production keys with `plaid trial`, which is free for up to 10 banks.
2. Link each bank with `plaid link --products transactions`. This gives 90 days of history.
3. Set these environment variables, in `.env` locally and in the Vercel project settings:

   ```sh
   PLAID_CLIENT_ID=...
   PLAID_SECRET=...
   PLAID_ENV=production            # or sandbox; required
   PLAID_ACCESS_TOKENS="chase:access-production-...,amex:access-production-..."
   ```

   `PLAID_ACCESS_TOKENS` is comma-separated `alias:access_token` pairs. The alias is stored with each transaction.
4. Backfill once, locally. A first sync can be too slow to run inside a request:

   ```sh
   uv run --env-file .env python -m app.plaid.sync
   ```

5. Set `CRON_SECRET` in the Vercel project settings to a random string of at least 16 characters, then deploy. Vercel sends it with each scheduled sync, and without it every sync gets a 401. Changing it later also needs a redeploy.

   ```sh
   python -c "import secrets; print(secrets.token_urlsafe(24))"
   ```

After that, a [Vercel Schedule](https://vercel.com/docs/schedules) in `vercel.json` calls `POST /plaid/sync` every 6 hours (UTC), starting up to 15 minutes late on Hobby. Plaid [typically checks each bank one to four times a day](https://plaid.com/docs/transactions/), so syncing more often gains little.

If a bank fails, the others still sync. If the sync runs out of time (240 seconds in total), the banks it hadn't finished wait for the next run. Either way the run shows as failed in Vercel, and the next one picks up where each bank last succeeded. To retry sooner, run the schedule by hand from the Vercel dashboard or with `vercel schedules invoke plaid-sync`. Wait 10 minutes first: a bank tried more recently than that is skipped, and the run still succeeds.

Amounts use Plaid's sign, so positive means money out of the account.

## Change the database

Tables are defined as [SQLAlchemy](https://docs.sqlalchemy.org) models in `app/models.py`, and [Alembic](https://alembic.sqlalchemy.org) migrations in `app/migrations/versions` bring a database up to date with them. To change a table, edit its model, then generate a migration by comparing the models with an up-to-date **development** database:

```sh
export HOMEASSISTANT_DATABASE_URL=postgresql://user:pass@localhost/homeassistant
uv run alembic upgrade head
uv run alembic revision --autogenerate -m "Add battery to location_history"
```

Read the generated file before committing it: Alembic sees a renamed column as one dropped and one added, which loses its data. If a migration changes existing rows, add a test that inserts rows at the previous revision, upgrades, and checks them. The end-to-end tests fail if the models and migrations disagree.

The app runs new migrations when it starts, so deploying is enough. A migration that fails is rolled back and stops the app from starting.

## Let Claude query the data

Claude Code can query three views in the `claude` schema, through the [DBHub](https://github.com/bytebase/dbhub) MCP server set up in `.mcp.json`. The views leave out coordinates, Wi-Fi and region names, amounts, merchants and IDs. They do show when phones moved and when purchases happened, and query results are sent to Anthropic and kept in Claude Code's local transcripts.

You need Node, for `npx`. Set it up once the app has started with the views in place:

1. Create a login that can read only those views. Run this as the user the app connects as, so that views added later are covered too. Use SQL, not your database host's dashboard, which may give the login more access.

   ```sql
   CREATE ROLE claude_reader LOGIN PASSWORD '<password>';
   ALTER ROLE claude_reader SET default_transaction_read_only = on;
   ALTER ROLE claude_reader SET statement_timeout = '10s';
   GRANT USAGE ON SCHEMA claude TO claude_reader;
   GRANT SELECT ON ALL TABLES IN SCHEMA claude TO claude_reader;
   ALTER DEFAULT PRIVILEGES IN SCHEMA claude GRANT SELECT ON TABLES TO claude_reader;
   ```

2. Put that login's URL, and nothing else, in `.env.claude`:

   ```sh
   CLAUDE_DATABASE_URL=postgresql://claude_reader:<password>@<host>/<database>
   ```

3. Start Claude Code from the root of the repo and approve the `homeassistant-db` server.
4. Ask Claude to run `SELECT * FROM public.transactions LIMIT 1`. It should fail with "permission denied"; if it doesn't, `.env.claude` has the wrong login.

This limits only queries made through that login. If `.env` on the same computer has the app's own database URL, a script Claude runs could still load it.

A migration that drops a column used by a view, or changes its type, has to drop and recreate the view. Alembic doesn't notice changes to views, so write those by hand.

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

The Plaid sync tests call Plaid's sandbox and read credentials only from `.env.test`, never from `.env`. Create it with your **sandbox** keys:

```sh
PLAID_CLIENT_ID=...
PLAID_SECRET=...      # the sandbox secret
PLAID_ENV=sandbox     # anything else fails the tests
```

Without `.env.test` those tests are skipped. Each run links a new sandbox bank and removes it afterwards. `.gitignore` covers every `.env*` file.

## License

[MIT](LICENSE)
