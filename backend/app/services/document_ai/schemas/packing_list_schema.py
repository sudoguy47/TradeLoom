"""Pydantic schema for Packing List."""
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class PackingItem(BaseModel):
    package_number: Optional[str] = None
    description: str = ""
    quantity: Optional[Decimal] = None
    unit: str = "PCS"
    carton_count: Optional[int] = None
    gross_weight: Optional[Decimal] = None
    net_weight: Optional[Decimal] = None
    measurement: Optional[str] = None


class PackingListSchema(BaseModel):
    packing_list_number: str = Field(default="", description="Packing List Reference Number")
    date: Optional[str] = Field(default=None, description="Date of Issue (YYYY-MM-DD)")
    exporter: str = Field(default="", description="Exporter / Shipper")
    buyer: str = Field(default="", description="Buyer / Consignee")
    lc_reference: str = Field(default="", description="LC Reference")
    invoice_reference: str = Field(default="", description="Associated Invoice Reference")
    total_packages: Optional[int] = Field(default=None, description="Total packages count")
    total_cartons: Optional[int] = Field(default=None, description="Total cartons count")
    total_quantity: Optional[Decimal] = Field(default=None, description="Total goods quantity")
    quantity_unit: str = Field(default="PCS", description="Unit")
    total_gross_weight: Optional[Decimal] = Field(default=None, description="Total Gross Weight (KG)")
    total_net_weight: Optional[Decimal] = Field(default=None, description="Total Net Weight (KG)")
    marks_and_numbers: str = Field(default="", description="Shipping Marks & Numbers")
    container_numbers: List[str] = Field(default_factory=list, description="Container Numbers")
    seal_numbers: List[str] = Field(default_factory=list, description="Seal Numbers")
    items: List[PackingItem] = Field(default_factory=list)
