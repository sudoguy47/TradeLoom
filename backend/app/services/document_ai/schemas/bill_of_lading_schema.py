"""Pydantic schema for Ocean / Multimodal Bill of Lading (B/L)."""
from typing import List, Optional

from pydantic import BaseModel, Field


class BillOfLadingSchema(BaseModel):
    bl_number: str = Field(default="", description="Bill of Lading Number")
    lc_reference: str = Field(default="", description="Letter of Credit Reference")
    shipper: str = Field(default="", description="Shipper / Consignor")
    consignee: str = Field(default="", description="Consignee (e.g. TO ORDER OF...)")
    notify_party: str = Field(default="", description="Notify Party")
    carrier: str = Field(default="", description="Carrier / Shipping Line Name")
    vessel: str = Field(default="", description="Vessel Name")
    voyage_number: str = Field(default="", description="Voyage Number")
    port_of_loading: str = Field(default="", description="Port of Loading")
    port_of_discharge: str = Field(default="", description="Port of Discharge")
    place_of_receipt: Optional[str] = Field(default=None, description="Place of Receipt")
    place_of_delivery: Optional[str] = Field(default=None, description="Place of Delivery")
    shipped_on_board_date: Optional[str] = Field(default=None, description="Shipped on Board Date (YYYY-MM-DD)")
    freight_terms: str = Field(default="", description="Freight Prepaid or Freight Collect")
    number_of_originals: str = Field(default="", description="Number of Original B/Ls Issued")
    clean_on_board_status: str = Field(default="", description="CLEAN or CLAUSED")
    is_clean_on_board: Optional[bool] = Field(default=None, description="True if Clean on Board, False if claused")
    clauses: List[str] = Field(default_factory=list, description="Any claused or restrictive notations")
    total_packages: Optional[str] = Field(default=None, description="Packages / Cartons count")
    gross_weight: Optional[str] = Field(default=None, description="Gross Weight")
    measurement: Optional[str] = Field(default=None, description="Volume / Measurement")
    container_numbers: List[str] = Field(default_factory=list, description="Container Numbers")
    seal_numbers: List[str] = Field(default_factory=list, description="Seal Numbers")
    marks_and_numbers: str = Field(default="", description="Marks and Numbers")
    goods_description: str = Field(default="", description="Description of Goods on B/L")
