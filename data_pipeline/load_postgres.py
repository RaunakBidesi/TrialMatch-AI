
#!/usr/bin/env python3

"""Bulk-load generated CSVs into the isolated trialmatch_project schema."""

import argparse
import csv
import os
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "trialmatch_project"
sys.path.insert(0, str(ROOT))
from data_pipeline.schemas import check_schema, schema_sql  # noqa: E402

TABLES = [
    "facility",
    "provider",
    "patient",
    "encounter",
    "trial",
    "eligibility_criterion",
    "clinical_event",
    "clinical_note",
    "genomic_result",
    "screening_result",
    "screening_evidence",
    "app_user",
]



def main():
    global SCHEMA
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--schema",
        default=SCHEMA,
        help="target schema: trialmatch_project (default) or a temporary trialmatch_scale_* copy (plan1.1 S7)"
    )
    parser.add_argument(
        "--input",
        default=str(ROOT / "data_pipeline" / "output")
    )
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="Clear existing academic tables before loading."
    )
    parser.add_argument(
        "--reset-schema",
        metavar="SCHEMA_NAME",
        help="DESTRUCTIVE: drop and recreate the target schema (needed once when moving from the "
             "v1 table layout). The value must be exactly the target schema name to confirm."
    )
    args = parser.parse_args()
    SCHEMA = check_schema(args.schema)                 # validated before .env is read or anything connects
    if args.reset_schema is not None and args.reset_schema != SCHEMA:
        raise SystemExit(f"--reset-schema must be given the exact schema name '{SCHEMA}'")
    load_dotenv(ROOT / ".env", override=True)

    dsn = os.getenv("PROJECT_DATABASE_URL", "").strip()

    if not dsn:
        raise SystemExit("PROJECT_DATABASE_URL is missing from .env")

    base = Path(args.input)

    missing = [
        table for table in TABLES
        if not (base / f"{table}.csv").exists()
    ]

    if missing:
        raise SystemExit("Missing CSV files: " + ", ".join(missing))

    with psycopg.connect(
        dsn,
        sslmode=os.getenv("PROJECT_DATABASE_SSLMODE", "require")
    ) as conn:

        if args.reset_schema:
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(SCHEMA)))
            print(f"Dropped schema {SCHEMA}; recreating.")
        # Ensure schema exists.
        conn.execute(
            schema_sql((ROOT / "data_pipeline" / "sql" / "schema.sql").read_text(), SCHEMA),
            prepare=False
        )
        conn.commit()

        with conn.cursor() as cur:

            # Clear only the academic schema's tables when requested.
            if args.truncate:
                cur.execute(
                    sql.SQL("TRUNCATE TABLE {} CASCADE").format(
                        sql.SQL(", ").join(
                            sql.Identifier(SCHEMA, table)
                            for table in TABLES
                        )
                    )
                )
                print("Existing academic data cleared.")

            for table in TABLES:
                path = base / f"{table}.csv"

                loaded = 0

                with path.open(
                    "r",
                    newline="",
                    encoding="utf-8"
                ) as file:

                    reader = csv.reader(file)
                    columns = next(reader)

                    copy_stmt = sql.SQL(
                        "COPY {}.{} ({}) FROM STDIN"
                    ).format(
                        sql.Identifier(SCHEMA),
                        sql.Identifier(table),
                        sql.SQL(", ").join(
                            sql.Identifier(col) for col in columns
                        )
                    )

                    with cur.copy(copy_stmt) as copy:
                        for row in reader:

                            if len(row) != len(columns):
                                raise ValueError(
                                    f"{table}: row {loaded + 2} has "
                                    f"{len(row)} values; expected "
                                    f"{len(columns)}"
                                )

                            # Empty CSV fields are absent values: store SQL NULL (not '').
                            copy.write_row([None if value == "" else value for value in row])
                            loaded += 1

                print(f"Loaded {table}: {loaded:,} rows")

            # Create indexes after loading.
            cur.execute(
                schema_sql((ROOT / "data_pipeline" / "sql" / "indexes.sql").read_text(), SCHEMA),
                prepare=False
            )

        # Commit only after all tables and indexes succeed.
        conn.commit()

    print("\nSUCCESS: All tables loaded and indexes created.")


if __name__ == "__main__":
    main()
