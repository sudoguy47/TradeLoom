"""Pydantic schema for Certificate of Origin (COO)."""
from typing import List, Optional

from pydantic import BaseModel, Field


class CertificateOfOriginSchema(BaseModel):
    certificate_number: str = Field(default="", description="Certificate of Origin Number")
    lc_reference: str = Field(default="", description="Letter of Credit Reference")
    exporter: str = Field(default="", description="Exporter / Consignor")
    consignee: str = Field(default="", description="Consignee")
    country_of_origin: str = Field(default="", description="Country of Origin")
    country_of_destination: str = Field(default="", description="Country of Destination")
    issuing_authority: str = Field(default="", description="Issuing Authority / Chamber of Commerce")
    issue_date: Optional[str] = Field(default=None, description="Date of Issue (YYYY-MM-DD)")
    goods_description: str = Field(default="", description="Goods Description")
    quantity: Optional[str] = Field(default=None, description="Quantity")
    gross_weight: Optional[str] = Field(default=None, description="Gross Weight")
    marks_and_numbers: str = Field(default="", description="Marks and Numbers")
    hs_codes: List[str] = Field(default_factory=list, description="Harmonized System Codes")
    origin_criteria: Optional[str] = Field(default=None, description="Origin Criteria / Wholly Obtained")
    is_certified: Optional[bool] = Field(default=None, description="Signature/Chamber seal present")
