"""Check Bronze CSV headers against the observed Synthea 4.0.0 contract."""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

EXPECTED_HEADERS: dict[str, tuple[str, ...]] = {
    "patients.csv": (
        "Id", "BIRTHDATE", "DEATHDATE", "SSN", "DRIVERS", "PASSPORT", "PREFIX", "FIRST",
        "MIDDLE", "LAST", "SUFFIX", "MAIDEN", "MARITAL", "RACE", "ETHNICITY", "GENDER",
        "BIRTHPLACE", "ADDRESS", "CITY", "STATE", "COUNTY", "FIPS", "ZIP", "LAT", "LON",
        "HEALTHCARE_EXPENSES", "HEALTHCARE_COVERAGE", "INCOME",
    ),
    "encounters.csv": (
        "Id", "START", "STOP", "PATIENT", "ORGANIZATION", "PROVIDER", "PAYER",
        "ENCOUNTERCLASS", "CODE", "DESCRIPTION", "BASE_ENCOUNTER_COST", "TOTAL_CLAIM_COST",
        "PAYER_COVERAGE", "REASONCODE", "REASONDESCRIPTION",
    ),
    "claims.csv": (
        "Id", "PATIENTID", "PROVIDERID", "PRIMARYPATIENTINSURANCEID",
        "SECONDARYPATIENTINSURANCEID", "DEPARTMENTID", "PATIENTDEPARTMENTID", "DIAGNOSIS1",
        "DIAGNOSIS2", "DIAGNOSIS3", "DIAGNOSIS4", "DIAGNOSIS5", "DIAGNOSIS6", "DIAGNOSIS7",
        "DIAGNOSIS8", "REFERRINGPROVIDERID", "APPOINTMENTID", "CURRENTILLNESSDATE",
        "SERVICEDATE", "SUPERVISINGPROVIDERID", "STATUS1", "STATUS2", "STATUSP", "OUTSTANDING1",
        "OUTSTANDING2", "OUTSTANDINGP", "LASTBILLEDDATE1", "LASTBILLEDDATE2", "LASTBILLEDDATEP",
        "HEALTHCARECLAIMTYPEID1", "HEALTHCARECLAIMTYPEID2",
    ),
    "claims_transactions.csv": (
        "ID", "CLAIMID", "CHARGEID", "PATIENTID", "TYPE", "AMOUNT", "METHOD", "FROMDATE",
        "TODATE", "PLACEOFSERVICE", "PROCEDURECODE", "MODIFIER1", "MODIFIER2", "DIAGNOSISREF1",
        "DIAGNOSISREF2", "DIAGNOSISREF3", "DIAGNOSISREF4", "UNITS", "DEPARTMENTID", "NOTES",
        "UNITAMOUNT", "TRANSFEROUTID", "TRANSFERTYPE", "PAYMENTS", "ADJUSTMENTS", "TRANSFERS",
        "OUTSTANDING", "APPOINTMENTID", "LINENOTE", "PATIENTINSURANCEID", "FEESCHEDULEID",
        "PROVIDERID", "SUPERVISINGPROVIDERID",
    ),
    "payers.csv": (
        "Id", "NAME", "OWNERSHIP", "ADDRESS", "CITY", "STATE_HEADQUARTERED", "ZIP", "PHONE",
        "AMOUNT_COVERED", "AMOUNT_UNCOVERED", "REVENUE", "COVERED_ENCOUNTERS",
        "UNCOVERED_ENCOUNTERS", "COVERED_MEDICATIONS", "UNCOVERED_MEDICATIONS",
        "COVERED_PROCEDURES",
        "UNCOVERED_PROCEDURES", "COVERED_IMMUNIZATIONS", "UNCOVERED_IMMUNIZATIONS",
        "UNIQUE_CUSTOMERS", "QOLS_AVG", "MEMBER_MONTHS",
    ),
    "payer_transitions.csv": (
        "PATIENT", "MEMBERID", "START_DATE", "END_DATE", "PAYER", "SECONDARY_PAYER",
        "PLAN_OWNERSHIP", "OWNER_NAME",
    ),
    "organizations.csv": (
        "Id", "NAME", "ADDRESS", "CITY", "STATE", "ZIP", "LAT", "LON", "PHONE", "REVENUE",
        "UTILIZATION",
    ),
    "providers.csv": (
        "Id", "ORGANIZATION", "NAME", "GENDER", "SPECIALITY", "ADDRESS", "CITY", "STATE", "ZIP",
        "LAT", "LON", "ENCOUNTERS", "PROCEDURES",
    ),
    "allergies.csv": (
        "START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "SYSTEM", "DESCRIPTION", "TYPE",
        "CATEGORY", "REACTION1", "DESCRIPTION1", "SEVERITY1", "REACTION2", "DESCRIPTION2",
        "SEVERITY2",
    ),
    "careplans.csv": (
        "Id", "START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "REASONCODE",
        "REASONDESCRIPTION",
    ),
    "conditions.csv": (
        "START", "STOP", "PATIENT", "ENCOUNTER", "SYSTEM", "CODE", "DESCRIPTION",
    ),
    "devices.csv": ("START", "STOP", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "UDI"),
    "imaging_studies.csv": (
        "Id", "DATE", "PATIENT", "ENCOUNTER", "SERIES_UID", "BODYSITE_CODE",
        "BODYSITE_DESCRIPTION", "MODALITY_CODE", "MODALITY_DESCRIPTION", "INSTANCE_UID", "SOP_CODE",
        "SOP_DESCRIPTION", "PROCEDURE_CODE",
    ),
    "immunizations.csv": ("DATE", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "BASE_COST"),
    "medications.csv": (
        "START", "STOP", "PATIENT", "PAYER", "ENCOUNTER", "CODE", "DESCRIPTION", "BASE_COST",
        "PAYER_COVERAGE", "DISPENSES", "TOTALCOST", "REASONCODE", "REASONDESCRIPTION",
    ),
    "observations.csv": (
        "DATE", "PATIENT", "ENCOUNTER", "CATEGORY", "CODE", "DESCRIPTION", "VALUE", "UNITS", "TYPE",
    ),
    "procedures.csv": (
        "START", "STOP", "PATIENT", "ENCOUNTER", "SYSTEM", "CODE", "DESCRIPTION", "BASE_COST",
        "REASONCODE", "REASONDESCRIPTION",
    ),
    "supplies.csv": ("DATE", "PATIENT", "ENCOUNTER", "CODE", "DESCRIPTION", "QUANTITY"),
}

REFERENCE_FILES = {
    "organizations.csv",
    "providers.csv",
    "payers.csv",
    "payer_transitions.csv",
}


@dataclass(frozen=True)
class SchemaIssue:
    """A file-level contract violation found in Bronze."""

    path: str
    code: str
    detail: str


@dataclass(frozen=True)
class SchemaReport:
    """Summary of CSVs checked and any contract violations."""

    checked_files: int
    issues: tuple[SchemaIssue, ...]

    @property
    def valid(self) -> bool:
        return not self.issues


def validate_bronze_headers(bronze_dir: Path) -> SchemaReport:
    """Check required snapshots and exact column sets without reading row data."""
    bronze_dir = bronze_dir.resolve()
    if not bronze_dir.is_dir():
        raise FileNotFoundError(f"Bronze directory not found: {bronze_dir}")

    issues: list[SchemaIssue] = []
    csv_files = sorted(bronze_dir.rglob("*.csv"))
    seen_paths = {path.relative_to(bronze_dir).as_posix() for path in csv_files}

    for file_name in sorted(REFERENCE_FILES):
        if f"reference/{file_name}" not in seen_paths:
            issues.append(
                SchemaIssue(f"reference/{file_name}", "missing_reference", "required file missing")
            )

    month_dirs = sorted(bronze_dir.glob("month=*"))
    if not month_dirs:
        issues.append(SchemaIssue(".", "missing_months", "no monthly drops found"))
    for month_dir in month_dirs:
        relative_patient = f"{month_dir.name}/patients.csv"
        if relative_patient not in seen_paths:
            issues.append(
                SchemaIssue(relative_patient, "missing_snapshot", "patient snapshot missing")
            )

    checked_files = 0
    for path in csv_files:
        relative_path = path.relative_to(bronze_dir).as_posix()
        expected = EXPECTED_HEADERS.get(path.name)
        if expected is None:
            issues.append(
                SchemaIssue(relative_path, "unknown_file", "CSV is not in the source contract")
            )
            continue

        with path.open("r", newline="", encoding="utf-8-sig") as file:
            actual = next(csv.reader(file), None)
        checked_files += 1
        if actual is None:
            issues.append(SchemaIssue(relative_path, "empty_file", "CSV has no header row"))
            continue

        duplicates = sorted({name for name in actual if actual.count(name) > 1})
        missing = sorted(set(expected) - set(actual))
        unexpected = sorted(set(actual) - set(expected))
        if duplicates:
            issues.append(SchemaIssue(relative_path, "duplicate_columns", ", ".join(duplicates)))
        if missing or unexpected:
            detail = f"missing={missing}; unexpected={unexpected}"
            issues.append(SchemaIssue(relative_path, "header_mismatch", detail))

    return SchemaReport(checked_files, tuple(issues))


def main() -> None:
    """Expose Bronze header validation as a local command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bronze_dir", type=Path, help="Bronze directory to validate")
    args = parser.parse_args()

    report = validate_bronze_headers(args.bronze_dir)
    if report.valid:
        print(f"Schema check passed for {report.checked_files} CSV files")
        return

    print(
        f"Schema check found {len(report.issues)} issue(s) "
        f"across {report.checked_files} CSV files"
    )
    for issue in report.issues:
        print(f"{issue.path}: {issue.code}: {issue.detail}")
    raise SystemExit(1)


if __name__ == "__main__":
    main()
