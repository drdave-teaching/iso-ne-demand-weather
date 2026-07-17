"""
Storage layer.

Right now we persist to two places that are easy to inspect in class:
  1. a flat CSV (append + de-duplicate)
  2. a local SQLite database (energy_weather.db)

Both go through the same `save()` function, so when we later want to write to
Google BigQuery we only add one branch here -- the fetch scripts don't change.
That is the whole point of putting storage behind one small interface.
"""

import sqlite3

import pandas as pd

from config import SQLITE_PATH


def save(df: pd.DataFrame, table: str, csv_path, dedupe_on=None) -> int:
    """Persist a dataframe to CSV + SQLite. Returns the total row count in SQLite.

    Parameters
    ----------
    df : the tidy dataframe to store
    table : SQLite table name (also logical dataset name for a future warehouse)
    csv_path : where to append the CSV mirror
    dedupe_on : list of columns that uniquely identify a row; used to avoid
                storing the same observation twice across repeated runs.
    """
    if df.empty:
        print(f"[db] nothing to save for '{table}' (empty frame)")
        return 0

    _save_csv(df, csv_path, dedupe_on)
    total = _save_sqlite(df, table, dedupe_on)
    print(f"[db] {table}: +{len(df)} rows this run -> {total} rows in SQLite")
    return total


def _save_csv(df, csv_path, dedupe_on):
    if csv_path.exists():
        existing = pd.read_csv(csv_path)
        combined = pd.concat([existing, df], ignore_index=True)
    else:
        combined = df
    if dedupe_on:
        combined = combined.drop_duplicates(subset=dedupe_on, keep="last")
    combined.to_csv(csv_path, index=False)


def _save_sqlite(df, table, dedupe_on):
    with sqlite3.connect(SQLITE_PATH) as conn:
        try:
            existing = pd.read_sql(f"SELECT * FROM {table}", conn)
            combined = pd.concat([existing, df], ignore_index=True)
        except (pd.errors.DatabaseError, sqlite3.OperationalError):
            combined = df  # table doesn't exist yet
        if dedupe_on:
            combined = combined.drop_duplicates(subset=dedupe_on, keep="last")
        combined.to_sql(table, conn, if_exists="replace", index=False)
        return len(combined)


# ---------------------------------------------------------------------------
# Placeholder for the GCP step we'll add later. Left here on purpose so the
# class can see where the warehouse write will slot in.
#
# def save_bigquery(df, dataset, table):
#     from google.cloud import bigquery
#     client = bigquery.Client()
#     ref = f"{client.project}.{dataset}.{table}"
#     client.load_table_from_dataframe(df, ref).result()
# ---------------------------------------------------------------------------
