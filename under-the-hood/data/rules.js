export const DOC_RELATIONSHIP_NODES = [
  { id: 'doc_lc', title: 'Letter of Credit (LC)', sub: 'Anchor · 23 Fields', status: 'implemented', x: 350, y: 128, w: 204, h: 66 },
  { id: 'doc_inv', title: 'Commercial Invoice', sub: '15+1 Fields · 10 Rules', status: 'implemented', x: 16, y: 18, w: 192, h: 60 },
  { id: 'doc_bl', title: 'Bill of Lading (B/L)', sub: '21 Fields · 4 Rules', status: 'implemented', x: 696, y: 18, w: 192, h: 60 },
  { id: 'doc_pl', title: 'Packing List', sub: '14+1 Fields · 5 Rules', status: 'implemented', x: 16, y: 131, w: 192, h: 60 },
  { id: 'doc_ins', title: 'Insurance Certificate', sub: '14 Fields · 2 Rules', status: 'implemented', x: 696, y: 131, w: 192, h: 60 },
  { id: 'doc_coo', title: 'Certificate of Origin', sub: '12 Fields · 1 Rule', status: 'implemented', x: 16, y: 244, w: 192, h: 60 },
  { id: 'doc_isp', title: 'Inspection Certificate', sub: '9 Fields · 1 Rule', status: 'implemented', x: 696, y: 244, w: 192, h: 60 },
];

export const DOC_RELATIONSHIP_EDGES = [
  { from: 'doc_inv', to: 'doc_lc', type: 'primary', label: 'CUR/AMT/QTY/GDS/PRT/REF/DAT' },
  { from: 'doc_pl', to: 'doc_lc', type: 'primary', label: 'PRT-002 · REF-002' },
  { from: 'doc_pl', to: 'doc_inv', type: 'primary', label: 'QTY-002 · GDS-002' },
  { from: 'doc_bl', to: 'doc_lc', type: 'primary', label: 'SHP-001 · SHP-002 · SHP-003' },
  { from: 'doc_ins', to: 'doc_lc', type: 'primary', label: 'INS-001 (110%)' },
  { from: 'doc_ins', to: 'doc_bl', type: 'primary', label: 'INS-002 (Date <= Ship)' },
  { from: 'doc_coo', to: 'doc_lc', type: 'primary', label: 'COO-001 Origin' },
  { from: 'doc_isp', to: 'doc_lc', type: 'primary', label: 'ISP-001 Conformity' },
];

export const IMPLEMENTED_RULES = [
  { id: 'CUR-001', category: 'financial', title: 'Invoice currency must match LC currency', ref: 'UCP 600 Art. 18(b)', severity: 'high', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/verification/financial_rules.py', logic: 'normalize_currency(lc.currency) == normalize_currency(inv.currency)' },
  { id: 'AMT-001', category: 'financial', title: 'Invoice total must not exceed LC amount (+ tolerance)', ref: 'UCP 600 Art. 18(a)', severity: 'high', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/verification/financial_rules.py', logic: 'inv_total <= lc_amount * (1 + tol); rejects implicit FX if currencies differ' },
  { id: 'QTY-001', category: 'financial', title: 'Invoice quantity vs LC quantity within tolerance', ref: 'UCP 600 Art. 30(b)', severity: 'high', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/verification/financial_rules.py', logic: 'Discrete units (pcs/carton/set) = 0% default tol; bulk = 5% default tol' },
  { id: 'QTY-002', category: 'financial', title: 'Invoice quantity must correspond with Packing List', ref: 'ISBP 821 A19–A21', severity: 'high', docs: ['commercial_invoice', 'packing_list'], file: 'backend/app/services/verification/financial_rules.py', logic: 'inv.quantity == pl.total_quantity (and matching normalized units)' },
  { id: 'WGT-001', category: 'financial', title: 'Gross weight must not be less than net weight', ref: 'ISBP 821 Weight', severity: 'medium', docs: ['packing_list'], file: 'backend/app/services/verification/financial_rules.py', logic: 'packing_list.gross_weight >= packing_list.net_weight (discrepancy -> high)' },
  { id: 'FIN-002', category: 'financial', title: 'Quantity × unit price must equal invoice total', ref: 'ISBP 821 Arithmetic', severity: 'medium', docs: ['commercial_invoice'], file: 'backend/app/services/verification/financial_rules.py', logic: 'abs(total - round(qty * unit_price, 2)) / expected <= 0.5%' },
  { id: 'GDS-001', category: 'goods', title: 'Invoice goods description must correspond with LC', ref: 'UCP 600 Art. 18(c)', severity: 'high', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/comparison.py', logic: 'RapidFuzz token_sort_ratio(norm_goods): >=0.70 PASS, >=0.45 REVIEW, <0.45 DISCREPANCY' },
  { id: 'GDS-002', category: 'goods', title: 'Invoice goods description vs Packing List (non-conflicting)', ref: 'UCP 600 Art. 14(e) · ISBP 821', severity: 'medium', docs: ['commercial_invoice', 'packing_list'], file: 'backend/app/services/comparison.py', logic: '>=0.70 PASS; allows non-conflicting general terms if no direct conflict pair & >=0.35' },
  { id: 'PRT-001', category: 'party', title: 'Invoice exporter must match LC beneficiary', ref: 'UCP 600 Art. 18(a)(i)', severity: 'high', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/comparison.py', logic: 'Normalized name exact/substring or RapidFuzz >=0.85 PASS, >=0.60 REVIEW, <0.60 DISCREPANCY' },
  { id: 'PRT-002', category: 'party', title: 'Packing List exporter must match LC beneficiary', ref: 'UCP 600 Art. 14(a)', severity: 'high', docs: ['lc', 'packing_list'], file: 'backend/app/services/comparison.py', logic: 'Normalized name match >=0.85 PASS, >=0.60 REVIEW, <0.60 DISCREPANCY' },
  { id: 'PRT-003', category: 'party', title: 'Invoice buyer must match LC applicant', ref: 'UCP 600 Art. 14(a)', severity: 'high', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/comparison.py', logic: 'Normalized name match >=0.85 PASS, >=0.60 REVIEW, <0.60 DISCREPANCY' },
  { id: 'REF-001', category: 'reference', title: 'Invoice must reference the LC number', ref: 'LC Credit Reference', severity: 'high', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/comparison.py', logic: 'normalize_lc_reference(inv.lc_reference) == normalize_lc_reference(lc.lc_number)' },
  { id: 'REF-002', category: 'reference', title: 'Packing List must reference the LC number', ref: 'LC Credit Reference', severity: 'medium', docs: ['lc', 'packing_list'], file: 'backend/app/services/comparison.py', logic: 'normalize_lc_reference(pl.lc_reference) == normalize_lc_reference(lc.lc_number)' },
  { id: 'DAT-001', category: 'date', title: 'Invoice date must fall within LC validity', ref: 'UCP 600 Art. 14(i), 6(d)(i)', severity: 'medium', docs: ['lc', 'commercial_invoice'], file: 'backend/app/services/comparison.py', logic: 'inv_date <= lc.expiry_date (explicitly allows pre-dating before issue_date per Art. 14(i))' },
  { id: 'DAT-002', category: 'date', title: 'LC expiry must be on or after latest shipment date', ref: 'UCP 600 Art. 6(d)(i)', severity: 'high', docs: ['lc'], file: 'backend/app/services/comparison.py', logic: 'lc.expiry_date >= lc.latest_shipment_date else REVIEW (high)' },
  { id: 'SHP-001', category: 'shipment', title: 'B/L ports of loading/discharge must match LC', ref: 'UCP 600 Art. 20(a)(iii)', severity: 'high', docs: ['lc', 'bill_of_lading'], file: 'backend/app/services/verification/shipment_rules.py', logic: 'normalize_port exact/substring or RapidFuzz >=0.70 for both POL and POD' },
  { id: 'SHP-002', category: 'shipment', title: 'B/L shipped on board date <= LC latest shipment date', ref: 'UCP 600 Art. 20(a)(ii)', severity: 'critical', docs: ['lc', 'bill_of_lading'], file: 'backend/app/services/verification/shipment_rules.py', logic: 'bl.shipped_on_board_date <= lc.latest_shipment_date else DISCREPANCY (critical)' },
  { id: 'SHP-003', category: 'shipment', title: 'Transport document must be Clean on Board', ref: 'UCP 600 Art. 27', severity: 'critical', docs: ['bill_of_lading'], file: 'backend/app/services/verification/shipment_rules.py', logic: 'CLAUSED or is_valid=False -> critical DISCREPANCY; CLEAN -> PASS' },
  { id: 'INS-001', category: 'insurance', title: 'Insurance cover >= 110% of CIF/CIP value in LC currency', ref: 'UCP 600 Art. 28(f)(ii), 28(a)', severity: 'critical', docs: ['lc', 'commercial_invoice', 'insurance_certificate'], file: 'backend/app/services/verification/insurance_rules.py', logic: 'Same currency as LC + insured_amount >= round(base_val * req_pct, 2) [default 110%]' },
  { id: 'INS-002', category: 'insurance', title: 'Insurance effective date <= shipment date', ref: 'UCP 600 Art. 28(e)', severity: 'critical', docs: ['insurance_certificate', 'bill_of_lading'], file: 'backend/app/services/verification/insurance_rules.py', logic: 'insurance.effective_date (or issue_date) <= bl.shipped_on_board_date' },
  { id: 'COO-001', category: 'document', title: 'Certificate of Origin country must match presentation', ref: 'ISBP 821 L1/L2 · UCP 600 Art. 14', severity: 'high', docs: ['certificate_of_origin', 'lc', 'commercial_invoice'], file: 'backend/app/services/verification/document_rules.py', logic: 'similarity(coo, lc) < 0.80 -> critical; similarity(coo, inv) < 0.80 -> high' },
  { id: 'ISP-001', category: 'document', title: 'Inspection certificate must certify conformity', ref: 'ISBP 821 · UCP 600 Art. 14', severity: 'critical', docs: ['inspection_certificate'], file: 'backend/app/services/verification/document_rules.py', logic: 'PASSED -> PASS; REJECTED or is_valid=False -> critical DISCREPANCY; else REVIEW' },
  { id: 'STRUCT-01', category: 'structural', title: 'Missing Required Fields Post-Check', ref: 'UCP 600 Art. 14(a)', severity: 'low', docs: ['lc', 'commercial_invoice', 'packing_list'], file: 'backend/app/services/comparison.py', logic: 'Checks required baseline fields per present document type (lc: 6, inv: 5, pl: 1)' },
  { id: 'STRUCT-02', category: 'structural', title: 'LC-Stipulated Required Documents Present', ref: 'UCP 600 Art. 14(a), 14(d)', severity: 'medium', docs: ['lc'], file: 'backend/app/services/comparison.py', logic: 'Scans lc.required_documents for 6 document types and raises finding if absent' },
];

export const RULE_SIMULATOR_SCENARIOS = [
  {
    id: 'AMT-001',
    name: 'AMT-001 · Overdrawn Invoice Amount',
    ref: 'UCP 600 Art. 18(a)',
    file: 'backend/app/services/verification/financial_rules.py',
    descriptionBn: 'Commercial Invoice-এর মোট মূল্য LC-এর অনুমোদিত সীমা (Amount + Tolerance) অতিক্রম করেছে কিনা তা exact Decimal arithmetic দিয়ে যাচাই করে।',
    fields: [
      { key: 'lcAmount', label: 'LC Amount (USD)', type: 'number', value: 50000 },
      { key: 'tolerancePct', label: 'LC Tolerance (%)', type: 'number', value: 0 },
      { key: 'invAmount', label: 'Invoice Total (USD)', type: 'number', value: 52000 },
    ],
    evaluate(v) {
      const lc = Number(v.lcAmount) || 0;
      const tol = (Number(v.tolerancePct) || 0) / 100;
      const inv = Number(v.invAmount) || 0;
      const limit = Number((lc * (1 + tol)).toFixed(2));
      const diff = Number((inv - limit).toFixed(2));
      if (lc <= 0) {
        return { outcome: 'insufficient_evidence', severity: 'low', formula: 'lc_amount == 0 -> insufficient_evidence', finding: 'Cannot verify limit without positive LC amount.' };
      }
      if (inv < 0) {
        return { outcome: 'review_required', severity: 'medium', formula: `inv_amt (${inv}) < 0 -> review_required`, finding: 'Negative invoice amount requires manual examination.' };
      }
      if (inv > limit) {
        return {
          outcome: 'potential_discrepancy',
          severity: 'high',
          formula: `inv_amt (${inv.toFixed(2)}) > lc_limit (${limit.toFixed(2)})  [excess = +${diff.toFixed(2)}]`,
          finding: `Invoice exceeds LC credit limit by USD ${diff.toFixed(2)} — bank can refuse presentation under UCP 600 Art. 18(a).`,
        };
      }
      return {
        outcome: 'pass',
        severity: 'none',
        formula: `inv_amt (${inv.toFixed(2)}) <= lc_limit (${limit.toFixed(2)})`,
        finding: 'Compliant: Invoice total is within LC credit limit + tolerance.',
      };
    },
  },
  {
    id: 'SHP-002',
    name: 'SHP-002 · Late Shipment Date Check',
    ref: 'UCP 600 Art. 20(a)(ii)',
    file: 'backend/app/services/verification/shipment_rules.py',
    descriptionBn: 'Bill of Lading-এর Shipped on Board তারিখ LC-এর Latest Shipment Date-এর পরে হলে তা Critical Discrepancy হিসেবে চিহ্নিত হয়।',
    fields: [
      { key: 'lcLatest', label: 'LC Latest Shipment Date', type: 'date', value: '2026-04-15' },
      { key: 'blOnBoard', label: 'B/L Shipped on Board Date', type: 'date', value: '2026-04-19' },
    ],
    evaluate(v) {
      if (!v.lcLatest || !v.blOnBoard) {
        return { outcome: 'insufficient_evidence', severity: 'low', formula: 'missing ISO date -> insufficient_evidence', finding: 'Missing shipment date.' };
      }
      if (v.blOnBoard > v.lcLatest) {
        const days = Math.round((new Date(v.blOnBoard) - new Date(v.lcLatest)) / 86400000);
        return {
          outcome: 'potential_discrepancy',
          severity: 'critical',
          formula: `bl_iso (${v.blOnBoard}) > lc_iso (${v.lcLatest})  [+${days} days late]`,
          finding: `Late shipment by ${days} day(s) — incurable discrepancy under UCP 600 Art. 20(a)(ii) requiring applicant waiver.`,
        };
      }
      return {
        outcome: 'pass',
        severity: 'none',
        formula: `bl_iso (${v.blOnBoard}) <= lc_iso (${v.lcLatest})`,
        finding: 'Compliant: Goods were shipped on board on or before LC latest shipment date.',
      };
    },
  },
  {
    id: 'INS-001',
    name: 'INS-001 · Minimum 110% Insurance Cover',
    ref: 'UCP 600 Art. 28(f)(ii), 28(a)',
    file: 'backend/app/services/verification/insurance_rules.py',
    descriptionBn: 'Insurance Certificate-এ একই মুদ্রায় কমপক্ষে CIF/Invoice মূল্যের ১১০% (বা LC-তে উল্লিখিত %) কভারেজ আছে কিনা তা যাচাই করে।',
    fields: [
      { key: 'invValue', label: 'Invoice Base Value', type: 'number', value: 50000 },
      { key: 'reqPct', label: 'Required Coverage (%)', type: 'number', value: 110 },
      { key: 'insuredVal', label: 'Insured Amount', type: 'number', value: 52000 },
      { key: 'sameCurrency', label: 'Matches LC Currency? (1=Yes, 0=No)', type: 'number', value: 1 },
    ],
    evaluate(v) {
      const base = Number(v.invValue) || 0;
      const pct = (Number(v.reqPct) || 110) / 100;
      const ins = Number(v.insuredVal) || 0;
      const minReq = Number((base * pct).toFixed(2));
      if (Number(v.sameCurrency) === 0) {
        return {
          outcome: 'potential_discrepancy',
          severity: 'critical',
          formula: 'insurance.currency != lc.currency -> UCP 600 Art. 28(a)',
          finding: 'Critical discrepancy: Insurance policy currency does not match LC currency.',
        };
      }
      if (ins < minReq) {
        return {
          outcome: 'potential_discrepancy',
          severity: 'high',
          formula: `insured (${ins.toFixed(2)}) < min_required (${minReq.toFixed(2)} = ${Math.round(pct * 100)}% of ${base.toFixed(2)})`,
          finding: `Under-insured by ${(minReq - ins).toFixed(2)} — violates UCP 600 Art. 28(f)(ii).`,
        };
      }
      return {
        outcome: 'pass',
        severity: 'none',
        formula: `insured (${ins.toFixed(2)}) >= min_required (${minReq.toFixed(2)})`,
        finding: 'Compliant: Insurance meets currency and minimum coverage threshold.',
      };
    },
  },
  {
    id: 'GDS-001',
    name: 'GDS-001 · Goods Description Similarity',
    ref: 'UCP 600 Art. 18(c)',
    file: 'backend/app/services/comparison.py',
    descriptionBn: 'LC ও Invoice-এর Goods Description নরমালাইজ করে RapidFuzz token similarity দিয়ে যাচাই করে (>=0.70 PASS, >=0.45 REVIEW, <0.45 DISCREPANCY)।',
    fields: [
      { key: 'lcGoods', label: 'LC Goods Description', type: 'text', value: '100% Cotton Knitted Men T-Shirts 180 GSM' },
      { key: 'invGoods', label: 'Invoice Goods Description', type: 'text', value: '100% Polyester Woven Women Jackets 300 GSM' },
    ],
    evaluate(v) {
      const norm = (s) => new Set(String(s || '').toLowerCase().replace(/[^a-z0-9%\- ]/g, ' ').split(/\s+/).filter((w) => w.length > 1));
      const a = norm(v.lcGoods);
      const b = norm(v.invGoods);
      const inter = [...a].filter((x) => b.has(x)).length;
      const denom = Math.max(1, (a.size + b.size) / 2);
      const ratio = Number(Math.min(1, inter / denom).toFixed(2));
      if (ratio >= 0.7) {
        return { outcome: 'pass', severity: 'none', formula: `token_similarity = ${ratio} (>= 0.70 PASS)`, finding: 'Compliant: Invoice goods description corresponds with LC.' };
      }
      if (ratio >= 0.45) {
        return { outcome: 'review_required', severity: 'medium', formula: `token_similarity = ${ratio} (0.45 <= r < 0.70 REVIEW)`, finding: 'Partial goods correspondence — requires examiner review under UCP 600 Art. 18(c).' };
      }
      return { outcome: 'potential_discrepancy', severity: 'high', formula: `token_similarity = ${ratio} (< 0.45 DISCREPANCY)`, finding: 'Material goods description mismatch between Commercial Invoice and LC.' };
    },
  },
];
