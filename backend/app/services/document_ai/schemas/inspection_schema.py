"""Pydantic schema for Inspection Certificate / Quality Certificate."""
from typing import Optional

from pydantic import BaseModel, Field


class InspectionCertificateSchema(BaseModel):
    certificate_number: str = Field(default="", description="Certificate Number")
    lc_reference: str = Field(default="", description="Letter of Credit Reference")
    inspection_agency: str = Field(default="", description="Inspection Company / Agency (e.g. SGS, Bureau Veritas)")
    inspector_name: Optional[str] = Field(default=None, description="Inspector Name")
    inspection_date: Optional[str] = Field(default=None, description="Date of Inspection (YYYY-MM-DD)")
    inspection_location: Optional[str] = Field(default=None, description="Place of Inspection")
    goods_inspected: str = Field(default="", description="Description of Goods Inspected")
    quantity_inspected: Optional[str] = Field(default=None, description="Inspected Quantity")
    quality_result: str = Field(default="", description="Quality Inspection Result")
    conformity_statement: str = Field(default="", description="Statement confirming conformity with LC/Contract specifications")
    is_approved: Optional[bool] = Field(default=None, description="True if certified/approved without adverse notation")
