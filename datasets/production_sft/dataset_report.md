# TradeLoom SFT Dataset Report

- **Total examples:** 2482
- **Train / validation / test:** 1987 / 249 / 246
- **By task_type:** {'investigation': 1686, 'extraction': 796}
- **By bucket:** {'cross_document_discrepancy': 600, 'valid_presentation': 447, 'financial_discrepancy': 400, 'ambiguous_human_review': 387, 'missing_or_insufficient_evidence': 299, 'ocr_degraded': 200, 'missing_fields': 149}
- **By scenario:** {'invoice_goods_vs_lc_mismatch': 190, 'invoice_amount_exceeds_lc_tolerance': 180, 'beneficiary_exporter_mismatch': 140, 'cross_document_quantity_mismatch': 125, 'invoice_quantity_vs_lc_mismatch': 125, 'insurance_underinsured_or_currency': 110, 'invoice_currency_mismatch': 105, 'late_shipment_bl': 85, 'invoice_arithmetic_error': 70, 'invoice_after_lc_expiry': 65, 'valid_presentation_certificate_of_origin': 65, 'valid_presentation_bill_of_lading': 64, 'valid_presentation_commercial_invoice': 64, 'valid_presentation_insurance_certificate': 64, 'valid_presentation_lc': 64, 'valid_presentation_packing_list': 64, 'valid_presentation_inspection_certificate': 62, 'bl_port_mismatch': 60, 'invoice_goods_vs_packing_list_conflict': 50, 'insurance_effective_after_shipment': 50, 'applicant_buyer_mismatch': 45, 'claused_bl': 43, 'coo_origin_conflict': 40, 'lc_expiry_before_latest_shipment': 35, 'invoice_lc_reference_mismatch': 35, 'packing_list_exporter_mismatch': 35, 'inspection_nonconformity': 29, 'ocr_degraded_bill_of_lading': 29, 'ocr_degraded_commercial_invoice': 29, 'ocr_degraded_inspection_certificate': 29, 'ocr_degraded_insurance_certificate': 29, 'ocr_degraded_certificate_of_origin': 28, 'ocr_degraded_lc': 28, 'ocr_degraded_packing_list': 28, 'missing_fields_bill_of_lading': 22, 'missing_fields_insurance_certificate': 22, 'missing_fields_lc': 22, 'missing_fields_certificate_of_origin': 21, 'missing_fields_commercial_invoice': 21, 'missing_fields_packing_list': 21, 'packing_list_lc_reference_mismatch': 20, 'gross_below_net_weight': 20, 'missing_fields_inspection_certificate': 20, 'missing_required_document': 15, 'missing_required_field': 14}
- **By rule_id:** {None: 796, 'GDS-001': 190, 'AMT-001': 180, 'PRT-001': 140, 'QTY-002': 125, 'QTY-001': 125, 'INS-001': 110, 'CUR-001': 105, 'SHP-002': 85, 'FIN-002': 70, 'DAT-001': 65, 'SHP-001': 60, 'GDS-002': 50, 'INS-002': 50, 'PRT-003': 45, 'SHP-003': 43, 'COO-001': 40, 'DAT-002': 35, 'REF-001': 35, 'PRT-002': 35, 'ISP-001': 29, 'REF-002': 20, 'WGT-001': 20, 'required_document': 15, 'required_field': 14}
- **Verification status:** {'verified': 2482}
- **Regulatory status:** {'corpus_verified': 1631, 'not_applicable': 796, 'no_reference': 55}
- **Schema validation failures:** 0
- **Exact duplicate user prompts:** 0
- **Near-duplicate pairs (word Jaccard > 0.90, raw user text):** 701
- **Near-duplicate pairs (adjusted, excl. retrieved corpus text & finding boilerplate):** 0 (cross-split: 0)
- **Leaked transaction groups across splits:** 0
- **Regulatory coverage:** 1631/1686 investigation examples cite a corpus-verified chunk
- **Total validation errors:** 0

## Near-duplicate examples

- `tl-000001` vs `tl-000006` Jaccard 0.906
- `tl-000010` vs `tl-002240` Jaccard 0.927
- `tl-000011` vs `tl-001995` Jaccard 0.922
- `tl-000012` vs `tl-000025` Jaccard 0.915
- `tl-000014` vs `tl-000027` Jaccard 0.913
- `tl-000014` vs `tl-000043` Jaccard 0.927
- `tl-000014` vs `tl-000059` Jaccard 0.913
- `tl-000014` vs `tl-001996` Jaccard 0.913
- `tl-000015` vs `tl-000029` Jaccard 0.927
- `tl-000016` vs `tl-000047` Jaccard 0.928
