"""Specify row-level acceptance rules with small synthetic records."""

from data_gen.row_validation import validate_claim_transaction, validate_encounter


def test_accepts_encounter_with_known_provider_and_payer() -> None:
    row = {"PROVIDER": "PROV-1", "PAYER": "PAY-1"}

    assert validate_encounter(row, {"PROV-1"}, {"PAY-1"}) == []


def test_reports_missing_payer_and_unknown_provider() -> None:
    row = {"PROVIDER": "UNKNOWN_PROVIDER", "PAYER": ""}

    assert validate_encounter(row, {"PROV-1"}, {"PAY-1"}) == [
        "missing_payer_reference",
        "unresolved_provider_reference",
    ]


def test_accepts_valid_charge_and_optional_blank_insurance_reference() -> None:
    row = {"TYPE": "CHARGE", "AMOUNT": "12.50", "PATIENTINSURANCEID": ""}

    assert validate_claim_transaction(row, {"MEMBER-1"}) == []


def test_rejects_negative_or_unparseable_charge_amount() -> None:
    for amount in ("-12.50", "not-a-number", "", "NaN"):
        row = {"TYPE": "CHARGE", "AMOUNT": amount, "PATIENTINSURANCEID": ""}
        assert validate_claim_transaction(row, set()) == ["invalid_charge_amount"]


def test_reports_unresolved_populated_insurance_reference() -> None:
    row = {"TYPE": "PAYMENT", "AMOUNT": "", "PATIENTINSURANCEID": "UNKNOWN_MEMBER"}

    assert validate_claim_transaction(row, {"MEMBER-1"}) == [
        "unresolved_patient_insurance_reference"
    ]
