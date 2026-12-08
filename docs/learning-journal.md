# Learning journal

## Session checkpoint — 2026-12-01

- User requested short bullet explanations and one running record for questions, answers, problems, and fixes. Updated `AGENTS.md` and `docs/SPEC.md` accordingly; do not keep per-step progress in multiple logs.
- Current layer map: local Synthea CSV source/raw → intake validation/quarantine → bronze unchanged copy → Spark silver → Postgres/dbt gold → later Phase 9 S3/Athena and Snowflake. Only generated CSVs and the draft source contract exist today; downstream layers are planned. Overall design is hybrid: Spark before warehouse load is ETL at that boundary; dbt in the warehouse is ELT.
- Phase 0 remaining: assistant implemented `data_gen/profile.py`; user runs `uv run ruff check .` and `uv run pytest` and shares output. The 2,336 unmatched insurance IDs are documented as a Phase 2 validation/quarantine follow-up, not a Phase 0 blocker.
- No cloud resources are running.
- Test-run issue: pytest initially could not import `data_gen.profile` because the repo root was not configured on pytest's import path and `data_gen` had no package marker. Added `pythonpath = ["."]` in pytest config and `data_gen/__init__.py`; user reran Ruff and pytest successfully.
- User said `phase done` after reporting Ruff and pytest passed. Phase 0 is closed. Added short comments/docstrings to explain the profiler, its test fixture, and pytest's import-path setting. No cloud resources are running.

## Phase 1 — source-to-Silver design (completed 2026-12-07)

- User clarified desired order: preserve original source, validate/quarantine, create clean Silver data, and defer Gold reporting tables until after Silver is complete. Agreed; Gold design/implementation now belongs in Phase 5 after Silver and warehouse staging.
- Naming: use schema/namespace separation instead of table prefixes (e.g. `silver.patients`, not `silver_patients`). Planned architecture stores Silver in Iceberg; Postgres receives `staging` tables, with dbt Gold later in `marts`.
- Source understanding: 18 generated CSVs. Patient-to-encounter, claim-to-transactions, payer-to-coverage, provider/organization-to-encounter, and clinical-event links reviewed. Clinical data stays in Silver initially; only move subsets into Gold when reporting questions require them.
- Reordered the learning plan per user's request: finish source -> validation/quarantine -> Silver before designing/implementing Gold. Updated Phase 1 to a short source-to-Silver design checkpoint; Gold schema decisions are deferred to Phase 5 after Silver exists. Silver starts as Parquet; Iceberg is the later Phase 7 upgrade.
- Recommended receiving a monthly drop by copying the unchanged files into Bronze and recording checksums before schema/row validation; malformed files still remain available for inspection, and bad rows are copied to quarantine with reasons. Phase 2 plan now reflects this order.
- User approved the Bronze-before-validation order and asked to begin development; Phase 1 design is complete. No cloud resources are running.

## Phase 2 — monthly drops and ingestion (in progress)

- Step 1 implementation started: added `data_gen/splitter.py` and fixture tests in `tests/test_splitter.py`. The splitter copies four organization/provider/payer/coverage reference CSVs unchanged once, includes a patient snapshot in each month, streams 13 event CSVs into `month=YYYY-MM` folders, and keeps missing/malformed event dates in `undated/` for later validation. It stages output in a temporary sibling and publishes only on success; existing output is never overwritten.
- User's first Ruff run flagged missing blank lines in the future-import block and between third-party/local imports. Fixed both import layouts; user reran Ruff and the focused splitter tests successfully.
- First full-data splitter run failed at final publication on Windows (`PermissionError` renaming absolute temporary path to relative `data/landing/dev-v1`). Inspection confirmed the destination was not created and temp output was cleaned, so source data remains safe. Resolved `output_dir` to an absolute path before staging/publish and added a relative-output-path regression test; user must rerun checks before retrying the full dataset.
- The full-range splitter run completed but produced a long list of active months; the user shared its first/last months and a December count.
- Added inclusive `--start-month`/`--end-month` filtering and a compact CLI summary; undated rows remain retained regardless of the filter. Added fixture tests for inclusive filtering and skipped-row counts; user confirmed Ruff and splitter tests passed after correcting a misplaced date-parsing block.
- Ruff caught a misplaced date-parsing block that left `value` undefined in the month-window helper. Restored it to `_month_partition`; user reran Ruff and splitter tests successfully.
- User ran the filtered splitter successfully for `2023-12` through `2025-01`: 14 event months, 111,419 event rows included, 1,170,219 dated event rows outside the window skipped from this landing output; no undated rows were reported. Original Synthea files remain unchanged.
- Added `data_gen/fault_injector.py` plus fixture tests. It copies clean landing data into a new output, injects four seeded defects (duplicate encounter, missing payer, orphan provider, negative charge), and writes `fault_manifest.json`; clean input is untouched and an existing output is refused. No packages added. The new module/tests have not been run yet.
- User fixed the fault-injector import-format issue and ran the injector successfully: it reported four seeded faults and created `data/deliveries/dev-faulted-v1/fault_manifest.json`. The focused fault-injector test result was not reported.
- Added `data_gen/bronze.py` and fixture tests in `tests/test_bronze.py`. Bronze capture streams exact bytes into a temporary copy, records per-file SHA-256 and sizes in `bronze_manifest.json`, then publishes the folder only after copying succeeds. It refuses overwrite and has no new dependency. Tests have not been run by the user.
- Current next action: user runs Ruff and the focused fault-injector/Bronze tests, then captures `data/deliveries/dev-faulted-v1` into `data/bronze/dev-faulted-v1`. Schema validation/quarantine and run-log idempotency still remain in Phase 2. No cloud resources are running.
- The development window gives a month of lookback for 2024 readmission checks plus the January cutoff spillover. Future reruns use a new output path; do not overwrite existing outputs.
- Fault injection uses Python standard library only; no installation required. Next: user runs Ruff and `tests/test_fault_injector.py`; after they pass, run it on `data/landing/dev-recent-v1`, inspect its manifest, then add Bronze checksum handling before schema/row validation.
- Phase 2 Done when remains: validation, quarantine, idempotent run tracking, and schema detection tests. Silver is Phase 3. No cloud resources are running.

## Phase 0 checkpoint — data contracts, validation, and privacy

### My answers

1. A data contract is an agreement between the data sender and receiver about what type of data is needed and what type of data the source sends.
2. A bad row, such as an age of -10 or text in a numeric phone field, should be quarantined so it can be fixed before being used in later steps.
3. PII is personal information or demographics used to identify a patient. A pseudonymized key is a number or identifier representing records, like a primary key, unique for every patient.

### Review notes

- **Data contract:** Correct. It should also specify columns, types, meanings, required fields, valid ranges, relationships, and how violations are handled.
- **Quarantine vs. repair:** Correct to quarantine an impossible age or unparseable phone value. A repair is appropriate only when the correction is deterministic and safe (for example, trimming whitespace); otherwise isolate the row and record the reason. Quarantine means it is held out pending a decision or correction, not silently discarded.
- **PII vs. pseudonymized key:** Correct that direct identifiers and demographics can identify someone. A pseudonymous key can link a patient's records without showing their name, but it is not necessarily numeric and not automatically anonymous. Its uniqueness scope should be defined (here, stable per patient), and access to any re-identification mechanism must be restricted.

## Phase 0, Step 2 checkpoint — sizing and recovery

### My answers

1. Preserve a copy so we can restart after a failure or use the raw file later to confirm the processed data.
2. Confirm successful pipeline output and row counts before marking a month complete.
3. Check for duplicates and keep a flag showing whether the same chunk came again so we can skip it.

### Review notes

- Correct: keeping raw input durable supports safe retries and audit/reconciliation.
- Correct: validate output and row counts before marking a month complete; the run log should also capture status and rejected rows.
- A duplicate flag can help, but by itself it can be unsafe if the process crashes between writing output and updating the flag. Use an idempotent write keyed by a stable file/chunk identity, and mark completion only after the write and checks succeed. Then a retry is safe even if the same chunk is processed again.

## Phase 0, Step 3 prediction — reproducibility

### My answer

If the data is the same, we expect the output to be the same on multiple runs.

### Review note

Correct. Keeping generated input and settings fixed lets us compare pipeline runs and attribute output differences to code changes. We will verify Synthea's specific seed behavior from official documentation.

## Phase 0, Step 3 teach-back — where the files came from

### My explanation

We downloaded CSV files with patient and insurance data, etc. We used a command to download data from Synthea because we have the Synthea runner in tools, and it generates the data. The generated files are in the `data` folder under a Synthea folder.

### Review notes

- Correct: the generated data includes patients, insurance, and other healthcare records, and it is stored under the project's `data/synthea/...` folder.
- Correction: we downloaded the **Synthea program** (the jar) and portable Java runtime into `.tools/`. The command then **generated** the CSV files locally; it did not download those CSV files from a Synthea data service.
- There is no Python pull/ingestion module yet. The later Python code will read and split these locally generated files.

### Corrected teach-back

We downloaded the Synthea runner and then ran it to generate the CSV files.

### Review

Correct. The Synthea runner and Java runtime are the downloaded software; the CSV records were generated locally by running them.

## Phase 0, Step 4 teach-back — encounter to patient link

### My explanation

We have a patient column where the ID is present; that ID refers to `patients.Id`.

### Review

Correct: `encounters.csv.PATIENT` is intended to reference `patients.csv.Id`. A streaming scan checked all 40,079 generated encounters and found zero populated patient IDs without a matching patient row. The same scan found zero unmatched patient IDs in claims and claim transactions, zero transaction claim IDs without a matching claim, and zero encounter payer IDs without a matching payer. Empty fields still need field-specific interpretation; blank does not automatically mean a bad row.

### Missing-value teach-back

Some fields may be optional on a form, so their value can be empty without making the record invalid. We need to decide whether an empty value is allowed by checking the field's meaning and record type.

### Date option teach-back

`-e` sets the end date of the simulation. We reran Synthea with both `-r 20250101` and `-e 20250101` in a separate output directory. This pinned clinical service dates through 2024-12-31, while encounter/transaction intervals could finish shortly after midnight on January 1. Payer coverage end dates can extend later and need a different rule.

### Learning pace preference

I asked to move faster into development, with more realistic examples and fewer stop-and-quiz turns. Group related inspection and coding tasks, explain the results together, and reserve checkpoint questions for meaningful milestones.

## Phase 0 hand-written piece — pandas profiler

### Spec

Implement `profile_dataframe(frame: pd.DataFrame) -> pd.DataFrame` in `data_gen/profile.py` as a pure function (no file or network I/O). Return one row per input column, preserving input column order, with columns `column`, `null_rate`, `min`, and `max`. `null_rate` is the fraction of rows pandas considers missing, from 0.0 to 1.0. For a column with values, min/max use pandas' comparable-value ordering; for text such as `visit_type`, that is lexical order and is descriptive only, not a business-valid range. An all-missing column has null rate 1.0 and missing min/max. Do not mutate the input DataFrame.

### Test-first fixture

`tests/test_profile.py` now checks a small synthetic DataFrame with a numeric age, a transaction-type string, and an all-missing optional field. It specifies null rates, extrema, output shape/order, and no input mutation. Implement the function in your own words, then tell me when it is ready so we can review it and run the focused test.

## Phase 2 checkpoint � Bronze capture and schema validation

- Current: Phase 2, Step 3 (file/header validation); Bronze capture is complete for the user's faulted delivery.
- Finished: user ran `data_gen.bronze`; reported 180 copied files and 40,458,750 bytes, with `bronze_manifest.json`. Added `data_gen/schema_validation.py` for expected CSV headers, required reference files, patient snapshots, and unknown/empty/mismatched CSV detection. Added `tests/test_schema_validation.py` fixtures for a valid contract, renamed/missing header columns, and duplicates.
- Next: user runs Ruff and focused tests, then runs the schema validator against `data/bronze/dev-faulted-v1`; after that implement row checks and quarantine with reason codes.
- Open questions: later design decisions still needed for quarantine row format and whether a malformed file blocks just its monthly drop or all processing. Current injected faults are row-level; no header fault was inserted into the user's Bronze copy.
- Cloud status: none; all work remains local and uses synthetic Synthea data.

- Follow-up: user reported Ruff issues in `schema_validation.py`. Reformatted the imports and wrapped the long lines. Local Ruff executable reports `All checks passed!` (with access-denied warnings while scanning some ignored paths); the attempted `uv run` autofix could not initialize the uv cache in this environment. User should rerun `uv run ruff check .` to confirm from their PowerShell session.

## Phase 2 � row validation rules

- Current: Phase 2, Step 4; implemented pure rules for encounter references and claim transaction amount/insurance references.
- Finished: user confirmed 9 previous focused tests passed and schema validation passed for 179 Bronze CSVs. Added `data_gen/row_validation.py` and `tests/test_row_validation.py`. Rules flag a missing/unresolved encounter payer, an unresolved populated provider, a negative/malformed/non-finite CHARGE amount, and an unresolved populated patient-insurance member ID. Blank transaction insurance IDs remain allowed. Bronze is still immutable.
- Next: user runs Ruff and the focused row-validation tests. Then connect these rules to a streaming file processor that writes accepted rows and preserves rejected original rows with reason codes in quarantine; detect duplicate encounter IDs as stateful validation.
- Open questions: no production-scale scan or quarantine output has been run yet. The 2,336 known source insurance-reference discrepancies are treated as row-level quarantine candidates when populated and unmatched; report their count separately from the four injected faults.
- Cloud status: none; local synthetic files only.

- Row-validation follow-up: user reported the pure-rule Ruff and tests passed. Added `data_gen/row_processor.py` to stream a schema-checked Bronze drop into a fresh atomic output directory with `accepted/`, `quarantine/records.csv`, and `validation_manifest.json`. Quarantine stores source path, CSV row number, JSON reason codes, and the original row. It detects malformed row widths and duplicate encounter IDs, and invokes the encounter/transaction rules. Other CSV tables currently pass through after row-width checks only; this limited scope is called out in the manifest. Added fixture tests for routing, original-row preservation, counts, and refusing overwrite. Local targeted Ruff passed; tests and actual Bronze processing are not yet run. User should run focused tests, then the CLI and share measured counts.

- User ran the streaming validator on `data/bronze/dev-faulted-v1`: reported 179 CSV files processed, 141,908 rows written under accepted, and 4 rows quarantined under `data/validated/dev-faulted-v1`. The quarantine count matches the four seeded faults, but the reason codes still need comparison with `fault_manifest.json`; counts alone do not prove the faults were correctly classified. Accepted count includes passthrough tables that only received row-width checks; table-specific rules currently cover encounters and claim transactions. Next: inspect quarantine reason codes and compare to seeded fault types, then begin idempotent run tracking.

## Session checkpoint — 2026-12-07, Phases 2–5 local pipeline

- **User direction:** complete the local pipeline through PostgreSQL and dbt Gold in one work block; the user will request the teaching walkthrough afterward.
- **Current phase/step:** Phase 5 complete for the measured local dataset; stop before Phase 6 (Airflow).
- **Finished:** Spark Silver wrote 19 Parquet tables for the 14-month selection; accepted encounter and transaction counts matched Phase 2 (2,997 and 44,987). Direct patient and payer member identifiers are split or salted-hashed. PostgreSQL bulk `COPY` loaded 19 tables and reconciled every count; dbt built 15 models, ran 30 tests and a month-by-month SCD2 snapshot. Final `dbt build`: 46/46 passed; docs generated. Local pytest: 34 passed, four Spark tests skipped on Windows and passed in the Linux Spark container. Ruff and `uv lock --check` passed.
- **Measured:** four seeded faults yielded four quarantined rows; Bronze was 40,458,750 bytes. Spark, PostgreSQL and DuckDB measurements are recorded in `docs/experiments.md`.
- **Problems solved:** Windows Spark Parquet output runs in the pinned Linux container; loader maps CSV columns using actual headers (Spark moves partition columns to the end); invalid month casts were corrected; the Silver privacy review replaced payer member IDs with member keys. A false “orphan transaction” Gold test was removed because the selected date window can include a transaction whose claim date is outside that window; this is a boundary condition, not a confirmed invalid row.
- **Decisions and limits:** snapshot validity dates now use each source snapshot month. Payer changes create history; this run did not inject an address change. The actual dbt fact remains a regular incremental table; a separate monthly-partitioned copy in `ops` was used for the pruning experiment. `restricted` access is revoked from `PUBLIC`, but the local loader/dbt role owns that schema; a separate restricted-data role is still needed for production-grade least privilege.
- **Next:** when the user is ready, explain the flow from Synthea source through landing/Bronze/validation, Spark Silver, Postgres and dbt Gold in small connected sections with exact commands and file purposes. Do not repeat setup or start Airflow until requested.
- **Open questions:** none needed to continue the walkthrough. Future decision: whether to implement a partitioned dbt fact or keep the measured partitioned comparison copy as the Phase 4 exercise.
- **Cloud status:** no cloud accounts or services. Local PostgreSQL is reachable on `127.0.0.1:5433`; Docker Desktop and the local Spark image are present for future runs.
## Session checkpoint — 2026-12-07, hands-on rebuild reset

- **User direction:** remove generated datasets, local runtime/dependency installs, and project-created tools so we can rebuild and install them one at a time with practical explanations.
- **Current learning position:** the prior implementation reached Phase 5 (local PostgreSQL + dbt Gold), but the user chose to reset generated/runtime artifacts and repeat the pipeline hands-on. Next practical step is the local Synthea source setup/generation; no Phase 6 or cloud work has started.
- **Finished this session:** stopped the project PostgreSQL server cleanly; removed `data/`, `.venv/`, `.tools/`, `target/`, `logs/`, `.ruff_cache/`, and the project-created Docker image `healthcare-spark:4.3.0`. Updated `scripts/postgres.ps1` so a later database recreation can reuse existing private `.env` credentials without replacing or displaying them.
- **Access limits:** Windows ACLs prevented removal of `.uv-cache/` and `.pytest-tmp/`; user may need to delete those two project-local folders manually. Do not claim they were removed.
- **Preserved:** source code, tests, docs, `pyproject.toml`, `uv.lock`, `.env.example`, and private `.env`. No secrets were displayed. No cloud resources exist.
- **Next:** begin hands-on source setup. Explain what Synthea is, that it generates synthetic CSVs locally (it does not provide a hosted patient-data pull), what Java/runtime is needed, where the generated files land, and let the user run the install/generation commands one step at a time.
## Session checkpoint — 2026-12-08, source generator restart

- **Current practical step:** revisit Phase 0, Step 3 after the requested artifact reset. Verify Java, then reinstall/run Synthea under the user's control and generate a small fixed-seed CSV dataset.
- **Finished today:** reviewed the Phase 0 requirements and official Synthea instructions; confirmed the generated data and `.tools` folder are absent while source code and `uv.lock` remain. No install or generation command has been run by the assistant.
- **Next user action:** run `java -version` and `Get-Command java -ErrorAction SilentlyContinue`; use the result to choose the next install step.
- **Open:** choose the exact Synthea version/population/date window for the repeat run after confirming the Java runtime. Existing machine profile: 16 GB RAM, Intel i5-10310U, Windows 11, 177 GB free disk (reported earlier).
- **Cloud status:** none; this step is local and synthetic only.
- **Source-step follow-up (2026-12-08):** Java check reported `java` is not recognized, so no Java runtime is currently available on PATH. Project baseline from `docs/versions.md` is Eclipse Temurin JDK 17 with Synthea 4.0.0; next user action is install Temurin 17, then verify in a fresh PowerShell window. No other tool or library was installed.
- **Java install result (2026-12-08):** user installed Eclipse Temurin JDK 17.0.21.102 via WinGet; installer reported hash verification and successful installation. `java -version` still failed in the same PowerShell session, so next check is a fresh terminal and the installed Java executable/PATH before installing Synthea.
- **Java verification (2026-12-08):** user opened a new terminal and confirmed Temurin OpenJDK 17.0.21.1+2. Updated `docs/versions.md`. Next install step is download the tagged Synthea 4.0.0 executable JAR into ignored `.tools/` and verify its SHA-256 before running it.
- **Synthea download verified (2026-12-08):** user downloaded the v4.0.0 executable JAR into ignored `.tools/synthea-v4.0.0/`; SHA-256 matched the recorded release digest `ED43C20AD40BA5C3BC724503A5AF032715FE3C491620B766148E7C2361E6ECC1`. Next, run Synthea's help option as a smoke check before configuring CSV output or generating records.
- **Synthea smoke check and CSV configuration (2026-12-08):** user ran `java -jar ... -h`; the JAR displayed valid usage and did not generate data. Added tracked `data_gen/synthea.properties`: enable CSV, disable unused FHIR JSON, write under ignored `data/synthea/dev-v4.0.0-seed-20261119/`, and start CSV output fresh on rerun. Updated `docs/versions.md`. Next user action is inspect the config and run the pinned 500-person, fixed-seed/reference-date generation command; then verify actual CSV names and sizes. No Python packages added.
- **Synthea source generated and measured (2026-12-08):** user listed 18 CSV files in `data/synthea/dev-v4.0.0-seed-20261119/csv`. Their sizes total 421,619,657 bytes (402.1 MiB). Largest files are `claims_transactions.csv` (240,685,023 bytes) and `observations.csv` (94,114,793 bytes). Updated `docs/versions.md` with this observed baseline. This confirms that patient count alone does not describe workload; event-level table sizes dominate. Next: count data rows across files with a streaming PowerShell pipeline, then inspect table grains, headers, and key relationships. Data generation is complete; source inspection remains in Phase 0, Step 4.