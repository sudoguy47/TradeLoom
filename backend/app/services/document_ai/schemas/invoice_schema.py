"""Pydantic schema for Commercial Invoice with line-item detail and arithmetic validation."""
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, Field


class InvoiceLineItem(BaseModel):
    item_number: Optional[str] = None
    description: str = ""
    hs_code: Optional[str] = None
    quantity: Optional[Decimal] = None
    unit: str = "PCS"
    unit_price: Optional[Decimal] = None
    total_amount: Optional[Decimal] = None

    def validate_arithmetic(self, tolerance: Decimal = Decimal("0.02")) -> bool:
        """Verify quantity * unit_price == total_amount within rounding tolerance."""
        if self.quantity is not None and self.unit_price is not None and self.total_amount is not None:
            expected = (self.quantity * self.unit_price).quantize(Decimal("0.01"))
            diff = abs(expected - self.total_amount)
            return diff <= tolerance
        return True


class InvoiceSchema(BaseModel):
    invoice_number: str = Field(default="", description="Invoice Number")
    invoice_date: Optional[str] = Field(default=None, description="Invoice Date (YYYY-MM-DD)")
    exporter: str = Field(default="", description="Exporter / Beneficiary / Seller")
    buyer: str = Field(default="", description="Buyer / Applicant / Consignee")
    lc_reference: str = Field(default="", description="Letter of Credit Reference Number")
    po_reference: str = Field(default="", description="Purchase Order Reference")
    country_of_origin: str = Field(default="", description="Country of Origin")
    incoterms: str = Field(default="", description="Incoterms (e.g. FOB, CIF, CFR)")
    currency: str = Field(default="", description="Currency Code (ISO 4217)")
    goods_description: str = Field(default="", description="Description of Goods")
    quantity: Optional[str] = Field(default=None, description="Total quantity with unit")
    unit_price: Optional[Decimal] = Field(default=None, description="Unit price")
    total_amount: Optional[Decimal] = Field(default=None, description="Invoice Total Amount")
    subtotal: Optional[Decimal] = Field(default=None, description="Subtotal before taxes/freight")
    freight: Optional[Decimal] = Field(default=None, description="Freight charges")
    insurance: Optional[Decimal] = Field(default=None, description="Insurance charges")
    discount: Optional[Decimal] = Field(default=None, description="Discount amount")
    tax: Optional[Decimal] = Field(default=None, description="Tax amount")
    total_quantity: Optional[Decimal] = Field(default=None, description="Total numeric quantity of goods")
    quantity_unit: str = Field(default="", description="Unit of measurement")
    gross_weight: Optional[str] = Field(default=None, description="Gross weight")
    net_weight: Optional[str] = Field(default=None, description="Net weight")
    line_items: List[InvoiceLineItem] = Field(default_factory=list)
