"""Run fixed parameterized SQL against the approved Gold table only."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg2

from ai_assistant.settings import DatabaseSettings

TOP_PAYER_QUERY = """
SELECT payer_id, patient_responsibility
FROM gold.agg_monthly_payer_cost
WHERE month_start = %s
ORDER BY patient_responsibility DESC, payer_id ASC
LIMIT 1
"""


def highest_patient_responsibility(
    settings: DatabaseSettings, month_start: date
) -> tuple[str, Decimal] | None:
    """Return the top payer for a month using a bind parameter for the date."""
    connection = psycopg2.connect(
        host=settings.host,
        port=settings.port,
        user=settings.user,
        password=settings.password,
        dbname=settings.database,
        connect_timeout=10,
        application_name="healthcare-ai-gold-reader",
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(TOP_PAYER_QUERY, (month_start,))
            row = cursor.fetchone()
            return (str(row[0]), row[1]) if row else None
    finally:
        connection.close()
