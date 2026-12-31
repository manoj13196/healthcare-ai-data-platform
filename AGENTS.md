# Project guidance for AI coding assistants

## Project overview

This repository builds a local batch data platform from fictional Synthea healthcare records. Current flow:

Synthea CSV -> monthly landing -> Bronze copy and checksum manifest -> schema and row validation/quarantine -> Spark Silver Parquet -> PostgreSQL staging and restricted schemas -> dbt Gold models.

The current run has completed through dbt Gold. AI analytics work should use approved Gold outputs only.

## Main code map

- `data_gen/synthea.properties`: local Synthea CSV output settings.
- `data_gen/splitter.py`: streams source events into monthly folders.
- `data_gen/bronze.py`: creates immutable file copies and SHA-256 manifest.
- `data_gen/schema_validation.py`: checks expected file layout and CSV headers.
- `data_gen/row_validation.py` and `row_processor.py`: validates rows and writes accepted/quarantine outputs.
- `data_gen/silver.py` and `silver_transforms.py`: runs Spark transformations and writes Silver Parquet.
- `data_gen/postgres_csv_export.py` and `postgres_loader.py`: exports Parquet for PostgreSQL COPY and loads database tables.
- `models/`, `snapshots/`, `macros/`, `dbt_project.yml`, and `profiles.yml`: dbt sources, transformations, snapshots, and tests.
- `scripts/spark-module.ps1`: builds/runs Spark in a resource-limited Linux Docker container on Windows.
- `scripts/dbt.ps1` and `scripts/psql.ps1`: run local database tools using private settings from `.env`.
- `ai_assistant/settings.py`: loads separate AI database credentials and local Ollama settings.
- `ai_assistant/question.py`: asks local Ollama to classify supported question intent as JSON.
- `ai_assistant/queries.py` and `ask.py`: run a fixed, parameterized query against the approved Gold table and format the result.

See `README.md` for setup and pipeline commands.

## Data and privacy rules

- Use Synthea synthetic records only; never add real patient data.
- Keep `.env`, generated `data/`, downloaded `.tools/`, and local environments out of Git.
- Read database settings from `DATABASE_HOST`, `DATABASE_PORT`, `DATABASE_USER`, `DATABASE_PASSWORD`, and `DATABASE_NAME`; Silver also requires `PATIENT_ID_SALT`. Never print or request their values.
- AI database access must use the separate `AI_DATABASE_*` settings and the least-privilege `ai_reader` role. Keep the pipeline's `DATABASE_*` settings unchanged.
- `restricted` patient identifiers are not available to analytics or AI features.
- Any AI feature must use read-only access to an explicit allowlist of Gold models. Do not execute arbitrary model-generated SQL or send restricted identifiers to an external model.
- Keep inference on local Ollama. The model may extract intent and filters only; Python owns the SQL and validates every filter before querying.

## Development conventions

- Keep transformations separate from file, database, and network I/O.
- Preserve Bronze as the replayable source; record validation failures with reasons rather than silently dropping rows.
- Make pipeline runs idempotent and reconcile row counts between stages.
- Explain meaningful changes in plain language, why they are needed, and how to run them. Use one practical example and proceed one stage at a time.
- The user runs installation and learning commands. Explain the command and expected result before asking them to run it.
- Do not add dependencies, contact external services, or spend money without explicit approval.
- Do not stage all files blindly. Keep personal notes and generated data out of Git.

## Local checks

```powershell
uv run ruff check .
uv run pytest
```
