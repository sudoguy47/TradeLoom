"""Pydantic schema for Ocean / Multimodal Bill of Lading (B/L)."""
from typing import List, Optional

from pydantic import BaseModel, Field


class BillOfLadingSchema(BaseModel):
    bl_number: str = Field(default="", description="Bill of Lading Number")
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
    freight_terms: str = Field(default="FREIGHT PREPAID", description="Freight Prepaid or Freight Collect")
    number_of_originals: str = Field(default="3/3", description="Number of Original B/Ls Issued")
    is_clean_on_board: bool = Field(default=True, description="True if Clean on Board notation present, False if claused")
    clauses: List[str] = Field(default_factory=list, description="Any claused or restrictive notations")
    container_numbers: List[str] = Field(default_factory=list, description="Container Numbers")
    seal_numbers: List[str] = Field(default_factory=list, description="Seal Numbers")
    marks_and_numbers: str = Field(default="", description="Marks and Numbers")
    goods_description: str = Field(default="", description="Description of Goods on B/L")
