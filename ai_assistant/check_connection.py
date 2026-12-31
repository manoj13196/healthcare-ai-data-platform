"""Verify the AI role can read the approved monthly payer Gold table."""

from __future__ import annotations

from pathlib import Path

import psycopg2

from ai_assistant.settings import load_database_settings


def check_connection() -> None:
    """Connect as ai_reader and run a fixed, read-only verification query."""
    settings = load_database_settings(Path(__file__).resolve().parents[1])
    connection = None
    try:
        connection = psycopg2.connect(
            host=settings.host,
            port=settings.port,
            user=settings.user,
            password=settings.password,
            dbname=settings.database,
            connect_timeout=10,
            application_name="healthcare-ai-readonly-check",
        )
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_user, current_database()")
            user, database = cursor.fetchone()
            cursor.execute("SELECT COUNT(*) FROM gold.agg_monthly_payer_cost")
            row_count = cursor.fetchone()[0]
    except psycopg2.Error as exc:
        raise RuntimeError(
            "AI database check failed; verify the local AI_DATABASE_* settings and "
            "the ai_reader grants. The password is not displayed."
        ) from exc
    finally:
        if connection is not None:
            connection.close()

    print(f"Connected to {database} as {user}.")
    print(f"Read access confirmed: gold.agg_monthly_payer_cost has {row_count} rows.")


def main() -> None:
    """Run the local AI database permission check."""
    check_connection()


if __name__ == "__main__":
    main()
