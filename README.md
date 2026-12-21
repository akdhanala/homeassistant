# homeassistant

Receives [OwnTracks](https://owntracks.org) location updates over HTTP and stores them in Postgres.

## Run

```sh
export HOMEASSISTANT_DATABASE_URL=postgresql://user:pass@localhost/homeassistant
export OWNTRACKS_USERS="alice-iphone:<password>,bob-pixel:<password>"
uv run uvicorn main:app --host 127.0.0.1
```

The `location_history` table is created on startup.

### Phones

Only phones listed in `OWNTRACKS_USERS` (comma-separated `username:password` pairs) can post. Generate a password per phone:

```sh
python -c "import secrets; print(secrets.token_urlsafe(24))"
```

In the OwnTracks app: Settings → Mode **HTTP**, URL `https://<host>/owntracks/update`, and under *Identification* enter that phone's username and password (on iOS also turn on *Authentication*). A wrong password gets a 401, which the app queues and retries, so fix it on the phone to clear the backlog.

### HTTPS

Basic auth sends the password in the clear, so expose the app only through a TLS reverse proxy. With [Caddy](https://caddyserver.com), which gets a certificate automatically:

```
example.com {
    reverse_proxy localhost:8000
}
```

Uvicorn listens on `127.0.0.1` so it's reachable only through the proxy.

## Test

```sh
uv run pytest
```
