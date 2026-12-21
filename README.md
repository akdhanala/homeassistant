# homeassistant

Receives [OwnTracks](https://owntracks.org) location updates over HTTP and stores them in Postgres.

## Run

```sh
export DATABASE_URL=postgresql://user:pass@localhost/homeassistant
uv run uvicorn main:app --host 0.0.0.0
```

The `location_history` table is created on startup. In the OwnTracks app, set mode to HTTP and the URL to `http://<host>:8000/owntracks/update`.

## Test

```sh
uv run pytest
```
