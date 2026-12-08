# Environment and versions

## Machine and initial data sizes

| Item | Value | Status |
|---|---|---|
| Operating system | Windows 11 | User reported |
| CPU | Intel Core i5-10310U | User reported |
| RAM | 16 GB | User reported |
| Free disk | 177 GB | User reported; may change over time |
| Dev population | 500 synthetic patients | Initial choice; validate generated size/runtime in Phase 0, Step 3 |
| Scale population | 5,000 synthetic patients (10x dev) | Initial choice; validate generated size/runtime in Phase 0, Step 3 |
| Generated CSV size | 421,619,657 bytes (402.1 MiB) across 18 files | Measured by the user from the Synthea 4.0.0 output on 2026-12-08 |
| Synthea population request | 500 patients | Dev generation parameter; Synthea target is living patients and may emit additional deceased records |
| Synthea seed | `20261119` | Fixed for repeatability |
| Synthea reference date | `20250101` | Fixed so generation does not depend on the date the command is rerun |

## Tool versions observed or resolved

| Tool | Version | Status |
|---|---|---|
| Python | 3.14.4 | Available interpreter observed during `uv lock`; project requirement is Python 3.11+ |
| uv | 0.11.10 | Installed command observed |
| Ruff | 0.14.14 | Installed in `.venv`; `ruff check .` passed (ignored uv cache excluded) |
| Pytest | 8.4.2 | Installed in `.venv`; local suite passed 34 tests, with four Spark tests run separately in Docker |
| pre-commit | 4.7.0 | Installed in `.venv`; hooks not run yet |
| pandas | 3.1.2 | Pinned in the dev dependency group and installed for the Phase 0 profiler exercise |
| Pydantic | 2.14.4 | Exact runtime pin; row contracts are used for Phase 2 validation |
| PySpark | 4.3.0 | Exact runtime pin; batch transformations and experiments ran in the local Linux container |
| Spark container Python | 3.13.5 | Debian Python used by Spark inside Docker; Spark unit tests passed there |
| Spark container Java | OpenJDK 21 | Installed in the local Spark image; the Windows host continues to use Java 17 for Synthea |
| dbt Core | 1.12.8 | Exact dev pin; local `dbt build` and documentation generation passed; v1 is used |
| dbt-postgres | 1.11.0 | Exact dev pin; `dbt debug` connected successfully |
| PostgreSQL | 18.3 | Local isolated cluster on loopback port 5433, data under ignored `data/postgres-local/` |
| DuckDB | 2.0.1 | Exact dev pin for the local Parquet vs PostgreSQL comparison; stable 2.0 LTS release |
| Synthea | 4.0.0 | User downloaded the tagged JAR to ignored `.tools/`; SHA-256 verified and help command ran; CSV generation is next |
| Java runtime | Eclipse Temurin 17.0.21.1+2 (64-bit) | Installed by the user via WinGet on 2026-12-08; verified with `java -version`; Synthea requires JDK 17 or newer |

## Synthea run record

- Command inputs: Synthea 4.0.0, seed `20261119`, reference date `20250101`, `-p 500`, CSV export enabled, FHIR export disabled, Java heap cap `4g`.
- Requested population: 500. Generated `patients.csv`: 575 rows (500 alive plus 75 deceased in Synthea's run summary). Synthea's population target is based on living patients; see the official [Basic Setup and Running](https://github.com/synthetichealth/synthea/wiki/Basic-Setup-and-Running) guidance.
- Output directory: `data/synthea/dev-v4.0.0-seed-20261119/csv/` (ignored by Git).
- Synthea jar SHA-256 observed locally: `ED43C20AD40BA5C3BC724503A5AF032715FE3C491620B766148E7C2361E6ECC1`.
- Generated input and settings are a reproducibility baseline. The official guide states the same seed and Synthea version should generate identical populations; we have not run a second generation to test byte-for-byte equality.

Versions and dataset sizes are learning-project starting points. Record any changes and actual measurements as we run the project. Do not claim a tool or workload has been tested until we run it.

## Official references checked

- [Synthea Basic Setup and Running](https://github.com/synthetichealth/synthea/wiki/Basic-Setup-and-Running)
- [Synthea CSV File Data Dictionary](https://github.com/synthetichealth/synthea/wiki/CSV-File-Data-Dictionary)
- [Synthea Claims, Payers, and Insurance](https://github.com/synthetichealth/synthea/wiki/Claims,-Payers,-and-Insurance)
- [Synthea Payer Data](https://github.com/synthetichealth/synthea/wiki/Payer-Data)
- [Synthea 4.0.0 release](https://github.com/synthetichealth/synthea/releases/tag/v4.0.0)
- [Eclipse Temurin 17 releases](https://adoptium.net/temurin/releases/?version=17)
- [pandas 3.1.2 release notes](https://pandas.pydata.org/pandas-docs/stable/whatsnew/v3.1.2.html)
- [Apache Spark PySpark installation](https://spark.apache.org/docs/latest/api/python/getting_started/install.html)
- [dbt Python compatibility](https://docs.getdbt.com/faqs/Core/install-python-compatibility)
- [DuckDB release calendar](https://duckdb.org/release_calendar)
- [DuckDB Python client installation](https://duckdb.org/docs/guides/python/install)
