"""Pydantic row contracts for Synthea encounters and claim transactions."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator

Row = dict[str, str | None]


class EncounterRow(BaseModel):
    """Validate payer and provider references at the encounter boundary."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    payer_id: str | None = Field(alias="PAYER")
    provider_id: str | None = Field(alias="PROVIDER", default=None)

    @field_validator("payer_id")
    @classmethod
    def require_known_payer(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Reject missing or unresolved payer references with stable rule names."""
        payer_ids = (info.context or {}).get("payer_ids", set())
        if not value:
            raise ValueError("missing_payer_reference")
        if value not in payer_ids:
            raise ValueError("unresolved_payer_reference")
        return value

    @field_validator("provider_id")
    @classmethod
    def require_known_provider(cls, value: str | None, info: ValidationInfo) -> str | None:
        """Allow an empty optional provider, but reject a populated unknown key."""
        provider_ids = (info.context or {}).get("provider_ids", set())
        if value and value not in provider_ids:
            raise ValueError("unresolved_provider_reference")
        return value


class ClaimTransactionRow(BaseModel):
    """Validate charge amounts and populated insurance member references."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    transaction_type: str = Field(alias="TYPE")
    amount: str | None = Field(alias="AMOUNT", default=None)
    member_id: str | None = Field(alias="PATIENTINSURANCEID", default=None)

    @field_validator("amount")
    @classmethod
    def require_valid_charge_amount(
        cls,
        value: str | None,
        info: ValidationInfo,
    ) -> str | None:
        """Require finite, non-negative numeric amounts only for CHARGE rows."""
        if info.data.get("transaction_type") != "CHARGE":
            return value
        try:
            parsed_amount = Decimal(value or "")
        except InvalidOperation as error:
            raise ValueError("invalid_charge_amount") from error
        if not parsed_amount.is_finite() or parsed_amount < 0:
            raise ValueError("invalid_charge_amount")
        return value

    @field_validator("member_id")
    @classmethod
    def require_known_member(
        cls,
        value: str | None,
        info: ValidationInfo,
    ) -> str | None:
        """Check a populated insurance member ID; a blank source field is optional."""
        member_ids = (info.context or {}).get("member_ids", set())
        if value and value not in member_ids:
            raise ValueError("unresolved_patient_insurance_reference")
        return value


def _reason_codes(error: ValidationError) -> list[str]:
    """Return stable business reason codes from Pydantic's field errors."""
    reasons = [item["msg"].removeprefix("Value error, ") for item in error.errors()]
    return sorted(reasons, key=lambda reason: reason)


def validate_encounter(
    row: Row,
    provider_ids: set[str],
    payer_ids: set[str],
) -> list[str]:
    """Return reason codes for payer/provider contract failures."""
    try:
        EncounterRow.model_validate(
            row,
            context={"provider_ids": provider_ids, "payer_ids": payer_ids},
        )
    except ValidationError as error:
        return _reason_codes(error)
    return []


def validate_claim_transaction(
    row: Row,
    payer_member_ids: set[str],
) -> list[str]:
    """Return reason codes for invalid charge amounts and member references."""
    try:
        ClaimTransactionRow.model_validate(row, context={"member_ids": payer_member_ids})
    except ValidationError as error:
        return _reason_codes(error)
    return []
