CREATE TABLE IF NOT EXISTS location_history (
    id          BIGSERIAL PRIMARY KEY,
    username    TEXT NOT NULL,
    latitude    DOUBLE PRECISION NOT NULL,
    longitude   DOUBLE PRECISION NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL
);

-- One row per linked bank (alias from PLAID_ACCESS_TOKENS). `cursor` is
-- where the next /transactions/sync call resumes; NULL means from scratch.
CREATE TABLE IF NOT EXISTS plaid_sync (
    alias           TEXT PRIMARY KEY,
    cursor          TEXT,
    last_attempt_at TIMESTAMPTZ NOT NULL,
    last_synced_at  TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS transactions (
    transaction_id  TEXT PRIMARY KEY,
    alias           TEXT NOT NULL,
    account_id      TEXT NOT NULL,
    date            DATE NOT NULL,
    authorized_date DATE,
    -- Plaid's sign: positive is money out of the account.
    amount          NUMERIC(14, 2) NOT NULL,
    currency        TEXT,
    name            TEXT NOT NULL,
    merchant_name   TEXT,
    category        TEXT,
    category_detail TEXT,
    pending         BOOLEAN NOT NULL,
    raw             JSONB NOT NULL,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS transactions_date ON transactions (date);
