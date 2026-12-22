"""Pydantic schema for Insurance Certificate / Policy."""
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class InsuranceCertificateSchema(BaseModel):
    policy_number: str = Field(default="", description="Insurance Policy / Certificate Number")
    lc_reference: str = Field(default="", description="Letter of Credit Reference")
    insurance_company: str = Field(default="", description="Underwriter / Insurance Company")
    insured_party: str = Field(default="", description="Insured Party / Assured")
    beneficiary: Optional[str] = Field(default=None, description="Loss Payee / Beneficiary")
    currency: str = Field(default="", description="Currency of Insurance (ISO 4217)")
    insured_amount: Optional[Decimal] = Field(default=None, description="Total Insured Amount")
    coverage_percentage: Optional[Decimal] = Field(default=None, description="Coverage percentage (e.g. 110%)")
    coverage_type: str = Field(default="", description="Coverage Type / Institute Cargo Clauses (A/B/C)")
    institute_cargo_clauses: List[str] = Field(default_factory=list, description="Clauses included, e.g. ICC(A), War, Strikes")
    effective_date: Optional[str] = Field(default=None, description="Effective Date of Coverage (YYYY-MM-DD)")
    expiry_date: Optional[str] = Field(default=None, description="Expiry Date")
    claims_payable_location: Optional[str] = Field(default=None, description="Place where claims are payable")
    shipment_details: Optional[str] = Field(default=None, description="Vessel / Voyage / Route")
