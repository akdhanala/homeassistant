import psycopg
from psycopg.types.json import Jsonb


class TransactionRepository:
    """The `transactions` table: bank transactions from Plaid."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def upsert_many(self, alias: str, rows: list[dict]) -> None:
        """Insert or update rows shaped like `app.plaid.sync.to_row`."""
        if not rows:
            return
        with self.conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO transactions (transaction_id, alias, account_id, date,"
                " authorized_date, amount, currency, name, merchant_name, category,"
                " category_detail, pending, raw)"
                " VALUES (%(transaction_id)s, %(alias)s, %(account_id)s, %(date)s,"
                " %(authorized_date)s, %(amount)s, %(currency)s, %(name)s,"
                " %(merchant_name)s, %(category)s, %(category_detail)s, %(pending)s, %(raw)s)"
                " ON CONFLICT (transaction_id) DO UPDATE SET"
                " alias = EXCLUDED.alias, account_id = EXCLUDED.account_id,"
                " date = EXCLUDED.date, authorized_date = EXCLUDED.authorized_date,"
                " amount = EXCLUDED.amount, currency = EXCLUDED.currency,"
                " name = EXCLUDED.name, merchant_name = EXCLUDED.merchant_name,"
                " category = EXCLUDED.category, category_detail = EXCLUDED.category_detail,"
                " pending = EXCLUDED.pending, raw = EXCLUDED.raw, updated_at = now()",
                [{**row, "alias": alias, "raw": Jsonb(row["raw"])} for row in rows],
            )

    def delete_many(self, transaction_ids: list[str]) -> None:
        if transaction_ids:
            self.conn.execute(
                "DELETE FROM transactions WHERE transaction_id = ANY(%s)", (transaction_ids,)
            )
