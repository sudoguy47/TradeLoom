"""Pydantic schema for Letter of Credit (LC) and SWIFT MT700."""
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class LCSchema(BaseModel):
    lc_number: str = Field(default="", description=":20: Documentary Credit Number")
    issue_date: Optional[str] = Field(default=None, description=":31C: Date of Issue (YYYY-MM-DD)")
    expiry_date: Optional[str] = Field(default=None, description=":31D: Expiry Date (YYYY-MM-DD)")
    expiry_place: Optional[str] = Field(default=None, description=":31D: Expiry Place")
    currency: str = Field(default="USD", description=":32B: Currency Code")
    amount: Optional[Decimal] = Field(default=None, description=":32B: Amount")
    tolerance_plus: Decimal = Field(default=Decimal("0.0"), description=":39A: Tolerance plus %")
    tolerance_minus: Decimal = Field(default=Decimal("0.0"), description=":39A: Tolerance minus %")
    applicant: str = Field(default="", description=":50: Applicant Name and Address")
    beneficiary: str = Field(default="", description=":59: Beneficiary Name and Address")
    issuing_bank: str = Field(default="", description=":51A/52A: Issuing Bank")
    advising_bank: str = Field(default="", description=":57A: Advising Bank")
    port_of_loading: str = Field(default="", description=":44E: Port of Loading / Airport of Departure")
    port_of_discharge: str = Field(default="", description=":44F: Port of Discharge / Destination")
    latest_shipment_date: Optional[str] = Field(default=None, description=":44C: Latest Date of Shipment (YYYY-MM-DD)")
    partial_shipments: str = Field(default="ALLOWED", description=":43P: Partial Shipments (ALLOWED/NOT ALLOWED)")
    transhipment: str = Field(default="ALLOWED", description=":43T: Transhipment (ALLOWED/NOT ALLOWED)")
    goods_description: str = Field(default="", description=":45A: Description of Goods and/or Services")
    documents_required: str = Field(default="", description=":46A: Documents Required")
    additional_conditions: str = Field(default="", description=":47A: Additional Conditions")
