# Healthcare Claims and Clinical Data Platform

A learning project for a local, synthetic healthcare batch data platform. See [docs/SPEC.md](docs/SPEC.md) for the architecture and phase plan.

> **Current working agreement:** the old `AGENTS.md` instructions were superseded by the user and could not be rewritten due to file permissions. For the active teaching pace and handoff, follow this README's “Current hands-on status” and “Git and local files” sections. Keep explanations simple and practical, explain why before commands/code, and let the user run installs and learning commands one step at a time.

## Development setup

Install the pinned development tools with `uv sync --group dev`, then use `uv run ruff check .` and `uv run pytest`.
On Windows, these PowerShell commands work without installing GNU Make. Copy `.env.example` to `.env` for local configuration. Keep secrets out of the example file and Git.

## Current hands-on status

We are rebuilding the local workflow one layer at a time so each tool, file, and command is understood before moving on. The earlier implementation reached PostgreSQL and dbt Gold, but its generated files and local runtimes were cleared for this practical walkthrough. Existing downstream source code remains in the workspace; we are not treating those steps as freshly rerun.

### Source generation — complete

Synthea creates fictional healthcare records locally; it does not pull patient files from a hospital or cloud service. The user installed Eclipse Temurin JDK 17 and downloaded the Synthea 4.0.0 JAR. The JAR checksum was verified before use. `data_gen/synthea.properties` enables CSV output and places generated files under the ignored `data/` directory.

The current generation produced 18 CSV files totaling about 421.6 MB (402.1 MiB). `claims_transactions.csv` and `observations.csv` are the largest. We are now inspecting row counts, file columns, and table relationships before beginning the ingestion walkthrough.

```text
Synthea JAR + Java -> local synthetic CSVs -> monthly landing -> Bronze
                   -> validation/quarantine -> Spark Silver -> PostgreSQL -> dbt Gold
```

Only the source-generation step has been rerun since the reset. The next pipeline layers will be explained, run, and committed as we reach them. The architecture above shows the intended flow; it does not mean those layers have been rerun in this walkthrough.

## Git and local files

Commit source code, tests, configuration, and documentation as each learning milestone is completed. Do not commit generated datasets (`data/`), downloaded tools (`.tools/`), Python environments/caches, or the private `.env`. Commit `.env.example` as a template without real credentials. We stage only the files for the current milestone rather than committing every existing downstream module at once.

The new GitHub repository is `https://github.com/manoj13196/healthcare-ai-data-platform.git`. The baseline commit `d0c6944` (`chore: add Synthea source setup baseline`) is present on `origin/main`. The HTTPS remote includes the personal username `manoj13196` to keep the user's personal and office GitHub identities separate. Use Git Credential Manager/browser sign-in; never put a password or token in project files or chat.

For the architecture and learning checkpoints, see [docs/SPEC.md](docs/SPEC.md) and [docs/learning-journal.md](docs/learning-journal.md). Tool versions and measured source sizes are recorded in [docs/versions.md](docs/versions.md). Cloud services have not been used.
