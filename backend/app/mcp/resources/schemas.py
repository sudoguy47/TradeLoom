"""MCP document type schema resources."""
import json
from typing import Any, Dict

from ...services.document_ai.schemas import (
    BillOfLadingSchema,
    CertificateOfOriginSchema,
    InspectionCertificateSchema,
    InsuranceCertificateSchema,
    InvoiceSchema,
    LCSchema,
    PackingListSchema,
)

SCHEMA_REGISTRY = {
    "lc": {
        "title": "Letter of Credit (SWIFT MT700)",
        "description": "Standard documentary credit issuance specifying payment terms, parties, tolerances, and presentation conditions.",
        "model": LCSchema,
    },
    "commercial_invoice": {
        "title": "Commercial Invoice",
        "description": "Seller's accounting document detailing goods description, quantities, unit prices, trade terms, and total payable.",
        "model": InvoiceSchema,
    },
    "packing_list": {
        "title": "Packing List",
        "description": "Shipping package specification detailing cartons, gross/net weight, and shipping marks.",
        "model": PackingListSchema,
    },
    "bill_of_lading": {
        "title": "Bill of Lading",
        "description": "Marine / multimodal transport document with on-board notation, carrier signature, and clean clausing.",
        "model": BillOfLadingSchema,
    },
    "certificate_of_origin": {
        "title": "Certificate of Origin",
        "description": "Document certifying the country in which the goods were manufactured or produced.",
        "model": CertificateOfOriginSchema,
    },
    "insurance_certificate": {
        "title": "Insurance Certificate",
        "description": "Marine cargo insurance policy / certificate certifying coverage percentage and effective risk date.",
        "model": InsuranceCertificateSchema,
    },
    "inspection_certificate": {
        "title": "Inspection Certificate",
        "description": "Pre-shipment inspection verification certifying quality, quantity, and statutory conformity.",
        "model": InspectionCertificateSchema,
    },
}


def get_all_document_schemas_text() -> str:
    """Return catalog of all supported trade finance document schemas."""
    catalog = {}
    for key, val in SCHEMA_REGISTRY.items():
        catalog[key] = {
            "title": val["title"],
            "description": val["description"],
            "schema": val["model"].model_json_schema(),
        }
    return json.dumps(
        {
            "supported_document_types": list(SCHEMA_REGISTRY.keys()),
            "schemas": catalog,
        },
        indent=2,
    )


def get_document_schema_text(doc_type: str) -> str:
    """Return JSON Schema for a specific trade finance document type."""
    key = doc_type.lower().replace("-", "_").strip()
    if key not in SCHEMA_REGISTRY:
        return json.dumps(
            {
                "error": f"Document type '{doc_type}' not recognized.",
                "available_types": list(SCHEMA_REGISTRY.keys()),
            },
            indent=2,
        )

    entry = SCHEMA_REGISTRY[key]
    return json.dumps(
        {
            "document_type": key,
            "title": entry["title"],
            "description": entry["description"],
            "json_schema": entry["model"].model_json_schema(),
        },
        indent=2,
    )
