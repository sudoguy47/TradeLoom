"""Production SFT builder for TradeLoom (separate from training data).

Labels are derived from a synthetic transaction field-set by applying the
backend's deterministic check definitions (comparison.CHECKS metadata) to
mutated document fields. Regulatory citations come only from the backend
RAG corpus chunks (rag.chunking.chunk_regulatory_corpus).
Stdout prints a compact build summary; writes JSONL splits + reports to
datasets/production_sft/.
"""
from __future__ import annotations
import argparse, copy, hashlib, json, random, re, sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
sys.path.insert(0, str(BACKEND))
OUT = REPO / "datasets" / "production_sft"

from app.services.comparison import CHECKS  # noqa: E402
from app.services.rag.chunking import chunk_regulatory_corpus  # noqa: E402
from app.services.rag.retrieval import get_rag_service  # noqa: E402
from app.services.document_ai.schemas import (  # noqa: E402
    BillOfLadingSchema, CertificateOfOriginSchema, InspectionCertificateSchema,
    InsuranceCertificateSchema, InvoiceSchema, LCSchema, PackingListSchema,
)
from app.services.discrepancy_ai.schemas import DiscrepancyInvestigationResult  # noqa: E402
from app.services.document_ai.evidence import ground_value_in_pages  # noqa: E402
from app.services.document_ai.pdf_reader import PageData  # noqa: E402
from app.services.extraction import _normalize_for_field  # noqa: E402

CHECK = {c["id"]: c for c in CHECKS}
CHUNKS = {c.chunk_id: c for c in chunk_regulatory_corpus()}
RAG = get_rag_service()
CHUNK_SCORES: dict[str, float] = {}
for _c in CHECKS:
    for _h in RAG.hybrid_search(f"{_c['rule']} {_c['title']}", top_k=5):
        CHUNK_SCORES.setdefault(_h["chunk_id"], _h["score"])

INV_SYSTEM = ("You are the TradeLoom Discrepancy Investigation Agent, a senior trade finance document intelligence specialist. "
    "Investigate the single deterministic finding supplied in the user message using ONLY the supplied finding, documents, evidence and retrieved_regulatory_rules. "
    "Return STRICT JSON matching DiscrepancyInvestigationResult and nothing else. Laws: (1) The deterministic engine has already decided the verdict: never alter severity, category or compliance status, and never approve the presentation; confidence_score is diagnostic certainty only. "
    "(2) Zero fabrication: cite only document_id/filename/page/field/value/evidence_text values present in evidence, copied verbatim; set is_verified=false. "
    "(3) Regulatory grounding: cite only a retrieved_regulatory_rules chunk, copying regulation, article, title, citation_text (=chunk content) and chunk_id exactly; if none applies, set relevant_reference=null. "
    "(4) If evidence or grounding is missing, contradictory or unverified, set is_conclusive=false, state the deficit in uncertainty_notes (required then), and keep confidence_score <=0.50. Missing evidence is not proof of a discrepancy. "
    "(5) Copy discrepancy_id from finding.finding_id, discrepancy_type from finding.category and severity from finding.severity exactly.")
EXT_SYSTEM = ("You are TradeLoom's trade finance document extraction engine. Extract fields from the single supplied document into STRICT JSON matching the target document schema named in the user message, and return nothing else. "
    "Rules: (1) Only include values actually present in the supplied page text; never guess, infer or fabricate. "
    "(2) For absent fields use null for Optional fields, \"\" for string fields and [] for list fields, exactly as in the target schema. "
    "(3) Preserve amounts and dates in the schema's representation (dates YYYY-MM-DD; amounts as numbers without currency symbols or thousands separators) and resolve obvious OCR homoglyphs (O/0, l/1) only where the surrounding label and format make the reading unambiguous; otherwise leave the field null/empty. "
    "(4) Do not add fields, evidence, commentary or regulatory conclusions. Extraction uncertainty is not a compliance conclusion.")

SCHEMAS = {"lc": LCSchema, "commercial_invoice": InvoiceSchema, "packing_list": PackingListSchema,
           "bill_of_lading": BillOfLadingSchema, "certificate_of_origin": CertificateOfOriginSchema,
           "insurance_certificate": InsuranceCertificateSchema, "inspection_certificate": InspectionCertificateSchema}
DOC_LABEL = {"lc": "Letter of Credit", "commercial_invoice": "Commercial Invoice", "packing_list": "Packing List",
             "bill_of_lading": "Bill of Lading", "certificate_of_origin": "Certificate of Origin",
             "insurance_certificate": "Insurance Certificate", "inspection_certificate": "Inspection Certificate"}

EXPORTERS = [
 ("APEX GARMENTS LTD","SAVAR, DHAKA","BANGLADESH","CHITTAGONG, BANGLADESH"),("BENGAL KNITWEAR MILLS PLC","NASIRABAD, CHITTAGONG","BANGLADESH","CHITTAGONG, BANGLADESH"),
 ("DHAKA APPAREL EXPORTS LTD","EPZ, SAVAR","BANGLADESH","CHITTAGONG, BANGLADESH"),("MUMBAI PRECISION TEXTILES PVT LTD","ANDHERI EAST, MUMBAI","INDIA","NHAVA SHEVA, INDIA"),
 ("SURAT POLYTEX INDUSTRIES LTD","HAZIRA, SURAT","INDIA","MUNDRA, INDIA"),("VIETNAM PACIFIC GARMENTS JSC","TAN THUAN EPZ, HO CHI MINH CITY","VIETNAM","CAT LAI, HO CHI MINH, VIETNAM"),
 ("HAI PHONG KNITWORKS JSC","DO SON, HAI PHONG","VIETNAM","HAIPHONG, VIETNAM"),("NINGBO EASTERN INDUSTRIAL CO., LTD.","BEILUN, NINGBO","CHINA","NINGBO, CHINA"),
 ("SHENZHEN OPTIMA ELECTRONICS CO., LTD.","BAOAN, SHENZHEN","CHINA","SHENZHEN, CHINA"),("ANATOLIA HOME TEXTILES A.S.","BURSA ORGANIZE SANAYI","TURKEY","GEMLIK, TURKEY"),
 ("BANGKOK AGRO COMMODITIES CO., LTD.","SATHORN TAI RD, BANGKOK","THAILAND","LAEM CHABANG, THAILAND"),("KARACHI LEATHER & CANVAS WORKS LTD","SITE, KARACHI","PAKISTAN","PORT QASIM, KARACHI, PAKISTAN"),
 ("COLOMBO CEYLON TEA EXPORTERS LTD","COLOMBO 01","SRI LANKA","COLOMBO, SRI LANKA"),("DUBAI GULF TRADING FZE","JEBEL ALI FREE ZONE","UAE","JEBEL ALI, UAE"),
 ("ISTANBUL BOSSAN TEXTILE SAN. TIC. LTD.","BEYLIKDUZU, ISTANBUL","TURKEY","ISTANBUL, TURKEY"),("GAZIPUR TEXTILE MILLS LTD","GAZIPUR, DHAKA","BANGLADESH","CHITTAGONG, BANGLADESH"),
]
IMPORTERS = [
 ("MESSRS GLOBAL RETAIL GMBH","HERRENWEG 14, 20457 HAMBURG","GERMANY","HAMBURG, GERMANY"),("EUROLINE TRADING B.V.","MAASVLAKTE WEG 102, ROTTERDAM","NETHERLANDS","ROTTERDAM, NETHERLANDS"),
 ("ATLANTIC MERCHANDISE INC.","450 LEXINGTON AVE, NEW YORK","USA","NEW YORK, USA"),("THAMES VALLEY IMPORTS PLC","22 BISHOPSGATE, LONDON","UNITED KINGDOM","FELIXSTOWE, UK"),
 ("GULF HORIZON DISTRIBUTION LLC","JEBEL ALI, DUBAI","UAE","JEBEL ALI, UAE"),("PACIFIC RIM SUPPLY PTE. LTD.","TUAS, SINGAPORE","SINGAPORE","SINGAPORE, SINGAPORE"),
 ("NORDIC RETAIL GMBH","SANDTORKAI 54, HAMBURG","GERMANY","HAMBURG, GERMANY"),("ANDES COMPONENTS S.A.","CALLAO, LIMA","PERU","CALLAO, PERU"),
 ("SAHARA IMPORTS & DISTRIBUTION SARL","CASABLANCA","MOROCCO","CASABLANCA, MOROCCO"),("KIGALI GREAT LAKES TRADING LTD","KIGALI","RWANDA","DAR ES SALAAM, TANZANIA"),
]
BANKS_I = ["SONALI BANK PLC, DHAKA","STANDARD CHARTERED BANK, LONDON","DEUTSCHE BANK AG, HAMBURG","ING BANK N.V., AMSTERDAM","EMIRATES NBD BANK PJSC, DUBAI","DBS BANK LTD, SINGAPORE","BANCO DO BRASIL S.A., SAO PAULO"]
BANKS_A = ["DEUTSCHE BANK AG, HAMBURG","BRAC BANK PLC, DHAKA","HDFC BANK LTD, MUMBAI","VIETCOMBANK, HO CHI MINH CITY","BANK OF CHINA, NINGBO BRANCH","GARANTI BANKASI A.S., ISTANBUL","EASTERN BANK PLC, DHAKA"]
CARRIERS = ["MAERSK LINE A/S","MSC MEDITERRANEAN SHIPPING COMPANY","CMA CGM S.A.","HAPAG-LLOYD AG","OCEAN NETWORK EXPRESS","COSCO SHIPPING LINES","EVERGREEN LINE"]
INSURERS = ["ALLIANZ GLOBAL CORPORATE & SPECIALTY SE","ZURICH INSURANCE PLC","CHUBB EUROPEAN GROUP SE","SADHARAN BIMA CORPORATION","TOKIO MARINE & NICHIDO FIRE INSURANCE CO., LTD."]
AGENCIES = [("SGS BANGLADESH LTD","R. AHMED"),("BUREAU VERITAS CONSUMER PRODUCTS SERVICES","M. KARIM"),("INTERTEK TESTING SERVICES","L. CHEN"),("COTECNA INSPECTION S.A.","S. PATEL"),("TUV RHEINLAND","H. WEBER")]
CHAMBERS = {"BANGLADESH":"DHAKA CHAMBER OF COMMERCE & INDUSTRY","INDIA":"BOMBAY CHAMBER OF COMMERCE AND INDUSTRY","VIETNAM":"VIETNAM CHAMBER OF COMMERCE AND INDUSTRY (VCCI)","CHINA":"CHINA COUNCIL FOR THE PROMOTION OF INTERNATIONAL TRADE (CCPIT)","TURKEY":"BURSA CHAMBER OF COMMERCE AND INDUSTRY","THAILAND":"THAI CHAMBER OF COMMERCE","PAKISTAN":"LAHORE CHAMBER OF COMMERCE & INDUSTRY","SRI LANKA":"COLOMBO CHAMBER OF COMMERCE","UAE":"DUBAI CHAMBER OF COMMERCE"}
COMMODITIES = [
 ("100% COTTON MENS CREWNECK T-SHIRTS","6109.10","PCS",Decimal("6.50"),20,Decimal("0.52"),Decimal("0.49")),
 ("MENS WOVEN DENIM TROUSERS, 12 OZ INDIGO","6203.42","PCS",Decimal("14.80"),12,Decimal("0.78"),Decimal("0.72")),
 ("100% ORGANIC COTTON BED SHEET SETS, QUEEN SIZE","6302.31","SETS",Decimal("22.50"),10,Decimal("1.45"),Decimal("1.35")),
 ("THAI WHITE BROKEN RICE 5% MAX BROKEN IN 50KG PP BAGS","1006.40","MT",Decimal("540.00"),1,Decimal("1004.00"),Decimal("1000.00")),
 ("STAINLESS STEEL INDUSTRIAL FLANGES GRADE 316L","7307.21","PCS",Decimal("18.40"),25,Decimal("1.95"),Decimal("1.82")),
 ("SYNTHETIC KNITTED SPORTS HOODIES, FLEECE LINED","6110.30","PCS",Decimal("11.20"),15,Decimal("0.68"),Decimal("0.63")),
 ("MENS POLO SHIRTS, PIQUE KNIT, SHORT SLEEVE","6105.20","PCS",Decimal("8.75"),24,Decimal("0.60"),Decimal("0.55")),
 ("WOMENS KNITTED CARDIGANS, VISCOSE BLEND","6110.30","PCS",Decimal("13.25"),16,Decimal("0.70"),Decimal("0.64")),
 ("COTTON BATH TOWELS, 600 GSM, ASSORTED","6302.60","PCS",Decimal("4.90"),30,Decimal("0.95"),Decimal("0.88")),
 ("CERAMIC DINNERWARE SETS, 16 PIECE","6912.00","SETS",Decimal("19.60"),8,Decimal("6.20"),Decimal("5.40")),
 ("LED PANEL LIGHTS 600X600MM, 40W","9405.40","PCS",Decimal("21.00"),40,Decimal("2.10"),Decimal("1.95")),
 ("COPPER CABLE DRUMS, 2.5 SQMM, 100M","8544.49","DRUMS",Decimal("145.00"),1,Decimal("18.00"),Decimal("17.20")),
 ("LEATHER WORK GLOVES, GOATSKIN","4203.29","PAIRS",Decimal("3.85"),50,Decimal("0.55"),Decimal("0.50")),
 ("FOOTBALLS, SIZE 5, MACHINE STITCHED","9506.21","PCS",Decimal("7.40"),60,Decimal("0.45"),Decimal("0.40")),
 ("JUTE SHOPPING BAGS, LAMINATED","4202.22","PCS",Decimal("1.95"),100,Decimal("0.30"),Decimal("0.27")),
 ("SOLAR HOME LIGHT KITS, 3W PANEL","8501.40","SETS",Decimal("16.80"),20,Decimal("1.60"),Decimal("1.45")),
 ("STEEL WRENCH SETS, 12 PIECE, CR-V","8205.59","SETS",Decimal("11.30"),18,Decimal("2.40"),Decimal("2.20")),
 ("INSTANT NOODLE CARTONS, CHICKEN FLAVOUR","2102.20","CARTONS",Decimal("9.60"),1,Decimal("12.50"),Decimal("11.80")),
 ("TEA CARTONS, 25KG BULK, CTC BP1","0902.40","CARTONS",Decimal("68.00"),1,Decimal("26.00"),Decimal("25.00")),
 ("WOOLEN BLANKETS, 220X240CM","6301.20","PCS",Decimal("17.90"),14,Decimal("3.10"),Decimal("2.85")),
]
ALT_PORTS = ["NHAVA SHEVA, INDIA","SINGAPORE, SINGAPORE","COLOMBO, SRI LANKA","JEBEL ALI, UAE","ROTTERDAM, NETHERLANDS","HAMBURG, GERMANY","HAIPHONG, VIETNAM","PORT QASIM, KARACHI, PAKISTAN"]
MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"]

def dates_fmt(d, style):
    if style == 0: return d.isoformat()
    if style == 1: return d.strftime("%d %B %Y")
    if style == 2: return d.strftime("%d/%m/%Y")
    if style == 3: return d.strftime("%y%m%d")
    return d.strftime("%d-%b-%Y").upper()

def amt_fmt(v, style):
    v = Decimal(v)
    if style == 0: return f"{v:,.2f}"
    if style == 1: return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{v:.2f}".replace(".", ",")

def norm_name(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower())
    toks = [t for t in s.split() if t not in {"ltd","limited","plc","llc","gmbh","inc","co","company","bv","pte","sarl","fze","jsc","pvtltd","a","s","the"}]
    return " ".join(toks)

def D(x): return Decimal(str(x))

def gen_txn(rng: random.Random, seq: int):
    exp = rng.choice(EXPORTERS); imp = rng.choice(IMPORTERS)
    com = rng.choice(COMMODITIES)
    desc, hs, unit, base_price, per_ctn, gw_u, nw_u = com
    cur = rng.choice(["USD","USD","USD","EUR","GBP","SGD"])
    incoterm = rng.choice(["CIF","CIF","FOB","CFR","CIP"])
    qty = Decimal(rng.choice([500,1000,2500,5000,8000,10000,12000])) if unit != "MT" else Decimal(rng.choice([50,100,200,500]))
    if unit == "CARTONS": qty = Decimal(rng.choice([800,1000,2000,3000]))
    price = (base_price * Decimal(str(rng.choice([0.95,1.0,1.0,1.05,1.1])))).quantize(Decimal("0.01"))
    total = (qty * price).quantize(Decimal("0.01"))
    tol_pct = rng.choice([Decimal("0"),Decimal("5"),Decimal("5"),Decimal("10")])
    tol_raw = "00/00" if tol_pct == 0 else rng.choice([f"+/- {int(tol_pct)}%", f"{int(tol_pct)}/{int(tol_pct)}", f"{int(tol_pct)}% tolerance"])
    issue = date(2026, rng.randint(1,9), rng.randint(1,25))
    latest = issue + timedelta(days=rng.randint(40,70))
    expiry = latest + timedelta(days=21)
    inv_date = latest - timedelta(days=rng.randint(8,20))
    bl_date = latest - timedelta(days=rng.randint(2,12))
    cartons = max(1, int(qty // Decimal(per_ctn))) if unit not in ("MT","CARTONS") else (int(qty) if unit=="CARTONS" else max(1,int(qty)))
    gross = (qty * gw_u).quantize(Decimal("0.01")); net = (qty * nw_u).quantize(Decimal("0.01"))
    cbm = (Decimal(cartons) * Decimal("0.042")).quantize(Decimal("0.01"))
    carrier = rng.choice(CARRIERS); vessel = rng.choice(["MSC ISKENDERUN","MAERSK RUBICON","CMA CGM MARCO POLO","HAPAG BERLIN EXPRESS","ONE APUS","COSCO SHIPPING UNIVERSE","EVER GIVEN"])
    agency, inspector = rng.choice(AGENCIES); insurer = rng.choice(INSURERS)
    ds = rng.randint(0,3)
    def F(raw, norm): return {"raw": str(raw), "norm": str(norm)}
    docs = {
      "lc": {
        "lc_number": F(f"LC-2026-{rng.randint(10000,99999)}", ""), "issue_date": F(dates_fmt(issue,ds), issue.isoformat()),
        "expiry_date": F(dates_fmt(expiry,ds), expiry.isoformat()), "expiry_place": F(rng.choice(BANKS_A).split(", ")[-1].strip().upper(), ""),
        "currency": F(cur,cur), "amount": F(f"{cur} {amt_fmt(total,0)}", f"{total:.2f}"),
        "tolerance": F(tol_raw, tol_raw), "quantity": F(f"{qty:,.0f} {unit}", f"{qty:.0f}"),
        "applicant": F(f"{imp[0]}, {imp[1]}", norm_name(imp[0])), "beneficiary": F(f"{exp[0]}, {exp[1]}", norm_name(exp[0])),
        "issuing_bank": F(rng.choice(BANKS_I), ""), "advising_bank": F(rng.choice(BANKS_A), ""),
        "port_of_loading": F(exp[3], exp[3].lower()), "port_of_discharge": F(imp[3], imp[3].lower()),
        "latest_shipment_date": F(dates_fmt(latest,ds), latest.isoformat()), "partial_shipments": F("NOT ALLOWED",""),
        "transhipment": F("ALLOWED",""), "incoterms": F(incoterm,""), "goods_description": F(desc, desc.lower()),
        "required_documents": F("Commercial Invoice, Packing List, Bill of Lading, Insurance Certificate, Certificate of Origin, Inspection Certificate",""),
        "additional_conditions": F("",""), "country_of_origin": F(exp[2],exp[2].lower()), "insurance_conditions": F("110% CIF",""),
      },
      "commercial_invoice": {
        "invoice_number": F(f"INV-2026-{rng.randint(1000,9999)}",""), "invoice_date": F(dates_fmt(inv_date,ds), inv_date.isoformat()),
        "exporter": F(exp[0], norm_name(exp[0])), "buyer": F(f"{imp[0]}, {imp[1]}", norm_name(imp[0])),
        "lc_reference": F("", ""), "po_reference": F(f"PO-{rng.randint(10000,99999)}",""),
        "country_of_origin": F(exp[2],exp[2].lower()), "incoterms": F(incoterm,""), "currency": F(cur,cur),
        "goods_description": F(desc, desc.lower()), "quantity": F(f"{qty:,.0f} {unit}", f"{qty:.0f}"),
        "unit_price": F(f"{cur} {price:,.2f}", f"{price:.2f}"), "total_amount": F(f"{cur} {amt_fmt(total,0)}", f"{total:.2f}"),
        "total_quantity": F(f"{qty:.0f}", f"{qty:.0f}"), "quantity_unit": F(unit, unit.lower()),
        "hs_code": F(hs,""),
      },
      "packing_list": {
        "packing_list_number": F(f"PL-2026-{rng.randint(1000,9999)}",""), "packing_list_date": F(dates_fmt(inv_date,ds), inv_date.isoformat()),
        "exporter": F(exp[0], norm_name(exp[0])), "buyer": F(imp[0], norm_name(imp[0])),
        "lc_reference": F("",""), "invoice_reference": F("",""), "goods_description": F(desc, desc.lower()),
        "total_packages": F(str(cartons), str(cartons)), "total_cartons": F(str(cartons), str(cartons)),
        "total_quantity": F(f"{qty:,.0f} {unit}", f"{qty:.0f}"), "quantity_unit": F(unit, unit.lower()),
        "gross_weight": F(f"{gross:,.2f} KGS", f"{gross:.2f}"), "net_weight": F(f"{net:,.2f} KGS", f"{net:.2f}"),
        "measurement": F(f"{cbm} CBM",""), "marks_and_numbers": F(f"{exp[0].split()[0]} / {imp[3].split(',')[0]} / CTN 1-{cartons}",""),
      },
      "bill_of_lading": {
        "bl_number": F(f"{carrier[:4].upper()}-{rng.randint(1000000,9999999)}",""), "lc_reference": F("",""),
        "shipper": F(exp[0], norm_name(exp[0])), "consignee": F(f"TO ORDER OF {rng.choice(BANKS_A)}",""),
        "notify_party": F(f"{imp[0]}, {imp[1]}", norm_name(imp[0])), "carrier": F(carrier,""),
        "vessel": F(vessel,""), "voyage_number": F(f"{rng.randint(10,99)}{rng.choice(['E','W','N','S'])}{rng.randint(1,9)}",""),
        "port_of_loading": F(exp[3], exp[3].lower()), "port_of_discharge": F(imp[3], imp[3].lower()),
        "place_of_receipt": F(exp[3].split(',')[0],""), "place_of_delivery": F(imp[3].split(',')[0],""),
        "shipped_on_board_date": F(dates_fmt(bl_date,ds), bl_date.isoformat()),
        "freight_terms": F("FREIGHT PREPAID",""), "number_of_originals": F("3/3",""),
        "clean_on_board_status": F("CLEAN","CLEAN"), "goods_description": F(desc, desc.lower()),
        "total_packages": F(f"{cartons} CARTONS", str(cartons)), "gross_weight": F(f"{gross:,.2f} KGS", f"{gross:.2f}"),
        "measurement": F(f"{cbm} CBM",""), "marks_and_numbers": F(f"{exp[0].split()[0]} / CTN 1-{cartons}",""),
      },
      "certificate_of_origin": {
        "certificate_number": F(f"COO-{exp[2][:2]}-{rng.randint(10000,99999)}",""), "lc_reference": F("",""),
        "exporter": F(exp[0], norm_name(exp[0])), "consignee": F(imp[0], norm_name(imp[0])),
        "country_of_origin": F(exp[2], exp[2].lower()), "country_of_destination": F(imp[2], imp[2].lower()),
        "issuing_authority": F(CHAMBERS.get(exp[2], f"{exp[2]} CHAMBER OF COMMERCE"),""),
        "issue_date": F(dates_fmt(inv_date+timedelta(days=1),ds), (inv_date+timedelta(days=1)).isoformat()),
        "goods_description": F(desc, desc.lower()), "quantity": F(f"{qty:,.0f} {unit}", f"{qty:.0f}"),
        "gross_weight": F(f"{gross:,.2f} KGS", f"{gross:.2f}"), "marks_and_numbers": F(f"{exp[0].split()[0]} / CTN 1-{cartons}",""),
      },
      "insurance_certificate": {
        "policy_number": F(f"MAR-2026-{rng.randint(1000,9999)}",""), "lc_reference": F("",""),
        "insurance_company": F(insurer,""), "insured_party": F(exp[0], norm_name(exp[0])),
        "beneficiary": F(rng.choice(BANKS_A),""), "currency": F(cur,cur),
        "insured_amount": F(f"{cur} {amt_fmt((total*Decimal('1.10')).quantize(Decimal('0.01')),0)}", f"{(total*Decimal('1.10')).quantize(Decimal('0.01')):.2f}"),
        "coverage_percentage": F("110", "110"), "coverage_type": F("Institute Cargo Clauses (A), War and Strikes Clauses",""),
        "effective_date": F(dates_fmt(bl_date-timedelta(days=1),ds), (bl_date-timedelta(days=1)).isoformat()),
        "expiry_date": F("",""), "claims_payable_location": F(imp[3].split(',')[0],""), "shipment_details": F(f"{vessel} / {exp[3]} to {imp[3]}",""),
      },
      "inspection_certificate": {
        "certificate_number": F(f"{agency.split()[0].upper()}-INS-{rng.randint(10000,99999)}",""), "lc_reference": F("",""),
        "inspection_agency": F(agency,""), "inspector_name": F(inspector,""),
        "inspection_date": F(dates_fmt(inv_date-timedelta(days=1),ds), (inv_date-timedelta(days=1)).isoformat()),
        "inspection_location": F(exp[3].split(',')[0],""), "goods_inspected": F(desc, desc.lower()),
        "quantity_inspected": F(f"{qty:,.0f} {unit}", f"{qty:.0f}"),
        "conformity_statement": F("SATISFACTORY — GOODS CONFORM TO LC AND ORDER SPECIFICATIONS","PASSED"),
      },
    }
    # cross references
    docs["commercial_invoice"]["lc_reference"] = F(docs["lc"]["lc_number"]["raw"], "")
    docs["packing_list"]["lc_reference"] = F(docs["lc"]["lc_number"]["raw"], "")
    docs["packing_list"]["invoice_reference"] = F(docs["commercial_invoice"]["invoice_number"]["raw"], "")
    docs["bill_of_lading"]["lc_reference"] = F(docs["lc"]["lc_number"]["raw"], "")
    docs["certificate_of_origin"]["lc_reference"] = F(docs["lc"]["lc_number"]["raw"], "")
    docs["insurance_certificate"]["lc_reference"] = F(docs["lc"]["lc_number"]["raw"], "")
    docs["inspection_certificate"]["lc_reference"] = F(docs["lc"]["lc_number"]["raw"], "")
    fnames = {"lc": f"LC_{docs['lc']['lc_number']['raw']}.pdf",
      "commercial_invoice": f"Commercial_Invoice_{docs['commercial_invoice']['invoice_number']['raw']}.pdf",
      "packing_list": f"Packing_List_{docs['packing_list']['packing_list_number']['raw']}.pdf",
      "bill_of_lading": f"Bill_of_Lading_{docs['bill_of_lading']['bl_number']['raw']}.pdf",
      "certificate_of_origin": f"Certificate_of_Origin_{docs['certificate_of_origin']['certificate_number']['raw']}.pdf",
      "insurance_certificate": f"Insurance_Certificate_{docs['insurance_certificate']['policy_number']['raw']}.pdf",
      "inspection_certificate": f"Inspection_Certificate_{docs['inspection_certificate']['certificate_number']['raw']}.pdf"}
    return {"seq": seq, "exp": exp, "imp": imp, "com": com, "cur": cur, "incoterm": incoterm, "qty": qty, "price": price,
            "total": total, "tol_pct": tol_pct, "issue": issue, "latest": latest, "expiry": expiry, "inv_date": inv_date,
            "bl_date": bl_date, "cartons": cartons, "gross": gross, "net": net, "cbm": cbm, "carrier": carrier,
            "vessel": vessel, "agency": agency, "insurer": insurer, "docs": docs, "fnames": fnames,
            "doc_ids": {k: f"doc-{k}-{seq}" for k in fnames}, "unit": unit, "desc": desc, "hs": hs}

LABELS = {
 "lc": {"lc_number":"Documentary Credit No","issue_date":"Date of Issue","expiry_date":"Expiry Date","expiry_place":"Expiry Place","currency":"Currency","amount":"Credit Amount","tolerance":"Tolerance","quantity":"Quantity","applicant":"Applicant","beneficiary":"Beneficiary","issuing_bank":"Issuing Bank","advising_bank":"Advising Bank","port_of_loading":"Port of Loading","port_of_discharge":"Port of Discharge","latest_shipment_date":"Latest Shipment Date","partial_shipments":"Partial Shipment","transhipment":"Transshipment","incoterms":"Incoterm","goods_description":"Description of Goods","required_documents":"Documents Required","additional_conditions":"Additional Conditions","country_of_origin":"Country of Origin","insurance_conditions":"Insurance Conditions"},
 "commercial_invoice": {"invoice_number":"Invoice No","invoice_date":"Invoice Date","exporter":"Exporter","buyer":"Buyer","lc_reference":"L/C No","po_reference":"Purchase Order","country_of_origin":"Country of Origin","incoterms":"Incoterm","currency":"Currency","goods_description":"Description of Goods","quantity":"Quantity","unit_price":"Unit Price","total_amount":"Total Amount","hs_code":"HS Code"},
 "packing_list": {"packing_list_number":"Packing List No","packing_list_date":"Date","exporter":"Exporter","buyer":"Buyer","lc_reference":"L/C No","invoice_reference":"Invoice Ref","goods_description":"Description of Goods","total_packages":"Total Packages","total_cartons":"Total Cartons","total_quantity":"Total Quantity","gross_weight":"Gross Weight","net_weight":"Net Weight","measurement":"Measurement","marks_and_numbers":"Marks and Numbers"},
 "bill_of_lading": {"bl_number":"B/L No","lc_reference":"L/C No","shipper":"Shipper","consignee":"Consignee","notify_party":"Notify Party","carrier":"Carrier","vessel":"Vessel","voyage_number":"Voyage No","port_of_loading":"Port of Loading","port_of_discharge":"Port of Discharge","place_of_receipt":"Place of Receipt","place_of_delivery":"Place of Delivery","shipped_on_board_date":"Shipped on Board Date","freight_terms":"Freight Terms","number_of_originals":"Number of Originals","clean_on_board_status":"Clean on Board","goods_description":"Description of Goods","total_packages":"Total Packages","gross_weight":"Gross Weight","measurement":"Measurement","marks_and_numbers":"Marks and Numbers"},
 "certificate_of_origin": {"certificate_number":"Certificate No","lc_reference":"L/C No","exporter":"Exporter","consignee":"Consignee","country_of_origin":"Country of Origin","country_of_destination":"Country of Destination","issuing_authority":"Issuing Authority","issue_date":"Date of Issue","goods_description":"Description of Goods","quantity":"Quantity","gross_weight":"Gross Weight","marks_and_numbers":"Marks and Numbers"},
 "insurance_certificate": {"policy_number":"Policy No","lc_reference":"L/C No","insurance_company":"Insurance Company","insured_party":"Insured Party","beneficiary":"Loss Payee","currency":"Currency","insured_amount":"Sum Insured","coverage_percentage":"Coverage Percentage","coverage_type":"Coverage Type","effective_date":"Effective Date","expiry_date":"Expiry Date","claims_payable_location":"Claims Payable At","shipment_details":"Shipment Details"},
 "inspection_certificate": {"certificate_number":"Certificate No","lc_reference":"L/C No","inspection_agency":"Inspection Agency","inspector_name":"Inspector","inspection_date":"Date of Inspection","inspection_location":"Place of Inspection","goods_inspected":"Goods Inspected","quantity_inspected":"Quantity Inspected","conformity_statement":"Conformity Statement"},
}

def ev_text(doc, field, e):
    lab = LABELS.get(doc, {}).get(field, field)
    if doc == "lc" and field == "amount": return f"32B: {e['raw']}"
    if doc == "lc" and field == "beneficiary": return f"59: {e['raw']}"
    if doc == "commercial_invoice" and field == "total_amount": return f"Total Amount: {e['raw']}"
    return f"{lab}: {e['raw']}"

def make_row(txn, doc, field, conf=0.95, vstatus="verified", disagree=None, page=1):
    e = txn["docs"][doc][field]
    row = {"document_id": txn["doc_ids"][doc], "filename": txn["fnames"][doc], "document_type": doc,
           "field": field, "raw_value": e["raw"], "normalized_value": e["norm"] or e["raw"],
           "page": page, "evidence_text": ev_text(doc, field, e), "validation_status": vstatus, "confidence": round(conf,2)}
    if disagree: row["disagreement_notes"] = disagree
    return row

def docs_list(txn, types):
    return [{"document_id": txn["doc_ids"][t], "filename": txn["fnames"][t], "document_type": t} for t in types]

def simulate_status(rows, ref_present, is_conclusive, uncertainty, raw_conf):
    total = len(rows); verified = total
    ext = round(sum(r["confidence"] for r in rows)/total,3) if total else None
    ev_score = round(verified/total,3) if total else 0.0
    reg = 1.0
    warnings = [r for r in rows if r.get("validation_status") not in (None,"verified") or r.get("disagreement_notes")]
    has_inc = (total==0) or (not is_conclusive)
    if has_inc:
        status = "inconclusive"; cap = 0.25 if verified==0 else 0.50
        final = None if (raw_conf is None and verified==0) else round(min(cap, raw_conf if raw_conf is not None else cap),2)
    elif warnings or (uncertainty and uncertainty.strip()):
        status = "completed_with_warnings"; extf = ext if ext is not None else 0.90
        cap = round(min(0.75, ev_score*extf*reg),4); cand = min(raw_conf,cap) if raw_conf is not None else cap
        final = round(min(0.75,cand),2)
    else:
        status = "completed"; extf = ext if ext is not None else 1.0
        cap = round(ev_score*extf*reg,4)
        final = round(min(0.85,cap),2) if raw_conf is None else (round(min(raw_conf,cap),2) if raw_conf>cap else round(raw_conf,2))
    return status, final

_USED_PARTY_PAIRS = set()
CHUNK_BY_RULE = {
 "CUR-001":["UCP_600_Article_18_7_0"],"AMT-001":["UCP_600_Article_18_7_0"],"GDS-001":["UCP_600_Article_18_7_0"],
 "PRT-001":["UCP_600_Article_18_7_0"],"PRT-002":["UCP_600_Article_14_5_0"],"PRT-003":["UCP_600_Article_14_5_0"],
 "QTY-001":["UCP_600_Article_30_11_1","UCP_600_Article_30_11_0","UCP_600_Article_30_11_2"],
 "QTY-002":["ISBP_821_Paragraph_M1-M3_19_0","ISBP_821_Paragraph_C12-C15_15_0"],
 "GDS-002":["UCP_600_Article_14_5_4","ISBP_821_Paragraph_C1-C6_14_0"],
 "REF-001":[],"REF-002":[],"WGT-001":["ISBP_821_Paragraph_M1-M3_19_0"],
 "FIN-002":["ISBP_821_Paragraph_C12-C15_15_0"],"DAT-001":["UCP_600_Article_6_4_0"],
 "DAT-002":["UCP_600_Article_6_4_0"],"SHP-001":["UCP_600_Article_20_8_0"],"SHP-002":["UCP_600_Article_20_8_0"],
 "SHP-003":["UCP_600_Article_27_9_0","ISBP_821_Paragraph_E1-E10_16_0"],
 "INS-001":["UCP_600_Article_28_10_3"],"INS-002":["UCP_600_Article_28_10_2"],
 "COO-001":["ISBP_821_Paragraph_L1-L4_18_0"],"ISP-001":["UCP_600_Article_14_5_5"],
 "required_field":["UCP_600_Article_14_5_0"],"required_document":["UCP_600_Article_14_5_0"],
}

def ref_for(rule, rng, force_null=False):
    if force_null: return None
    opts = CHUNK_BY_RULE.get(rule, [])
    if not opts: return None
    cid = rng.choice(opts); c = CHUNKS[cid]
    return {"regulation": c.regulation, "article": c.article, "title": c.title, "citation_text": c.content,
            "chunk_id": cid, "relevance_score": round(CHUNK_SCORES.get(cid, rng.uniform(0.65,0.9)),4), "is_verified": False}

def build_inv(txn, rng, rule_id, kind, scenario_slug):
    """kind: conclusive|inconclusive|ambiguous|warnings|contradictory|missing_required"""
    t = copy.deepcopy(txn); docs = t["docs"]
    meta = CHECK.get(rule_id)
    conf_hi = rng.uniform(0.9,0.98); conf_lo = rng.uniform(0.6,0.78)
    rows = []; involved = []; expv = actv = diff = sugg = ""; sev = None; expl = ""; unc = None
    is_conc = kind in ("conclusive","warnings")
    def R(doc, field, **kw): return make_row(t, doc, field, **kw)
    def setqty(doc, field, val, unit=None):
        u = unit or docs[doc].get("quantity_unit",{}).get("raw") or t["unit"]
        docs[doc][field] = {"raw": f"{Decimal(val):,.0f} {u}", "norm": f"{Decimal(val):.0f}"}
    if rule_id == "required_field":
        choices = [("lc","lc_number","LC number"),("lc","currency","LC currency"),("lc","amount","LC amount"),("lc","expiry_date","LC expiry date"),
                   ("lc","beneficiary","Beneficiary"),("lc","applicant","Applicant"),
                   ("commercial_invoice","invoice_number","Invoice number"),("commercial_invoice","total_amount","Invoice total"),
                   ("commercial_invoice","currency","Invoice currency"),("commercial_invoice","exporter","Exporter"),("commercial_invoice","buyer","Buyer"),
                   ("packing_list","total_quantity","Total quantity")]
        doc, field, label = rng.choice(choices); involved=[doc]
        if doc=="packing_list": involved=["commercial_invoice","packing_list"]
        sev="low"; expv=label; actv="(missing)"; diff="field not found"
        sugg=f"Enter the {label} manually on the Extraction tab, or confirm it is genuinely absent."
        meta = {"category":"required_field","title":f"Missing {label} in {t['fnames'][doc]}","rule":"UCP 600 Art. 14(a) — data not stated can be in any form; examiner discretion","field":field}
        # cite a related existing row in 60% of cases
        if rng.random()<0.6:
            rel = {"packing_list":"quantity","lc":"lc_number"}.get(doc)
            if doc=="packing_list": rows=[R("commercial_invoice","quantity")]
            elif field=="amount": rows=[R("commercial_invoice","total_amount")]
            elif doc=="commercial_invoice": rows=[R("commercial_invoice","invoice_number")]
            else: rows=[R(doc,"lc_number")] if doc=="lc" and field!="lc_number" else []
        expl = (f"No extracted {field} record exists for {t['fnames'][doc]}, so the field required for a complete examination cannot be verified from the extracted presentation. "
                f"Whether the {label.lower()} is genuinely absent from the document or was missed by extraction cannot be determined from the supplied evidence.")
        unc = f"No extracted {field} record exists for {t['fnames'][doc]}; cannot confirm whether it is absent from the physical document or missed by extraction."
        return finish_inv(t, rng, meta, rule_id, sev, expv, actv, diff, sugg, rows, involved, expl, unc, False, conf_lo, scenario_slug, [field])
    if rule_id == "required_document":
        missing_doc = rng.choice(["inspection_certificate","certificate_of_origin","insurance_certificate","bill_of_lading"])
        label = DOC_LABEL[missing_doc]
        docs["lc"]["required_documents"] = {"raw": f"Commercial Invoice, Packing List, {label}", "norm":""}
        involved=["lc"]; sev="medium"; expv=f"{label} stipulated in LC"; actv="(not uploaded)"; diff="required document missing"
        sugg=f"Upload the {label}, or request an amendment to the credit dispensing with it."
        meta = {"category":"required_document","title":f"LC may require a {label}, but none was uploaded","rule":"UCP 600 Art. 14(a) & Art. 14(d); LC condition — required documents","field":"required_documents"}
        rows=[R("lc","required_documents")]
        if kind=="conclusive":
            is_conc=True; expl=(f"The LC lists a {label.lower()} among its required documents and the presentation documents supplied contain no {label.lower()}. "
              f"Every stipulated document must be present for a complying presentation, so the presentation is incomplete on this ground.")
        else:
            is_conc=False; expl=(f"The LC lists a {label.lower()} among its required documents, but no document of that type appears in the supplied presentation documents. "
              f"The LC wording should be confirmed as stipulating that document for this drawing before concluding.")
            unc=f"LC required_documents text mentions {label}; confirm it stipulates that document for this presentation (no {label} is in presentation_documents)."
        return finish_inv(t, rng, meta, rule_id, sev, expv, actv, diff, sugg, rows, involved, expl, unc, is_conc, conf_hi if is_conc else conf_lo, scenario_slug, ["required_documents"])
    # generic outcome shaping by kind
    weak = (kind=="warnings")
    conc_override = None
    if rule_id=="CUR-001":
        inv_cur = rng.choice([c for c in ["USD","EUR","GBP","SGD"] if c!=t["cur"]])
        docs["commercial_invoice"]["currency"]={"raw":inv_cur,"norm":inv_cur}; involved=["lc","commercial_invoice"]
        expv=t["cur"]; actv=inv_cur; diff=f"Invoice in {inv_cur}, LC requires {t['cur']}."
        rows=[R("lc","currency"),R("commercial_invoice","currency",conf=0.7 if weak else 0.96, vstatus="needs_review" if weak else "verified", disagree=("LLM proposed '%s' vs deterministic '%s'"%(inv_cur,t["cur"]) if weak else None))]
        expl=f"The commercial invoice ({t['fnames']['commercial_invoice']}) is denominated in {inv_cur}, whereas the letter of credit ({t['fnames']['lc']}) is in {t['cur']}. A commercial invoice must be made out in the same currency as the credit, so the invoice currency does not comply."
        sugg="Re-issue the commercial invoice in the LC currency, or obtain an LC amendment from the issuing bank."
    elif rule_id=="AMT-001":
        limit = (t["total"]*(1+t["tol_pct"]/100)).quantize(Decimal("0.01"))
        over = (limit*rng.choice([Decimal("1.03"),Decimal("1.08"),Decimal("1.15")])).quantize(Decimal("0.01"))
        docs["commercial_invoice"]["total_amount"]={"raw":f"{t['cur']} {over:,.2f}","norm":f"{over:.2f}"}
        involved=["lc","commercial_invoice"]; expv=f"<= {limit:,.2f}"; actv=f"{over:,.2f}"
        diff=f"Invoice exceeds allowed LC amount by {(over-limit):,.2f}."
        rows=[R("lc","amount"),R("commercial_invoice","total_amount",conf=0.72 if weak else 0.96, vstatus="needs_review" if weak else "verified", disagree=("LLM proposed '%s' vs deterministic '%s'"%(f"{over:,.2f}",f"{t['total']:,.2f}") if weak else None))]
        expl=f"The commercial invoice totals {t['cur']} {over:,.2f}, exceeding the maximum permitted by the credit ({t['cur']} {t['total']:,.2f} plus {int(t['tol_pct'])}% tolerance = {t['cur']} {limit:,.2f}) by {t['cur']} {(over-limit):,.2f}. The excess is outside the credit amount as permitted."
        sugg="Request an LC amendment for the higher amount before presentation, or reduce the invoice amount to fit the credit."
    elif rule_id=="QTY-001":
        if kind=="ambiguous":
            docs["commercial_invoice"]["quantity"]={"raw":f"{t['qty']:,.0f} CARTONS","norm":f"{t['qty']:.0f}"}
            docs["commercial_invoice"]["quantity_unit"]={"raw":"CARTONS","norm":"carton"}
            involved=["lc","commercial_invoice"]; expv=f"{t['qty']:.0f} {t['unit']}"; actv=f"{t['qty']:.0f} CARTONS"; diff="Units differ between invoice and LC"
            rows=[R("lc","quantity"),R("commercial_invoice","quantity")]
            expl=f"The invoice quantity is expressed in CARTONS while the LC quantity is expressed in {t['unit']}. The units differ, and no conversion (pieces per carton) is stated in the supplied evidence, so quantity correspondence cannot be concluded without clarification."
            sugg="Confirm both documents express quantities in the same unit of measure, or obtain the packing breakdown showing pieces per carton."; sev="medium"; conc_override=False
        else:
            newq=(t["qty"]*rng.choice([Decimal("1.12"),Decimal("0.88"),Decimal("1.25")])).quantize(Decimal("1"))
            setqty("commercial_invoice","quantity",newq); involved=["lc","commercial_invoice"]
            expv=f"{t['qty']:.0f}"; actv=f"{newq:.0f}"; diff=f"Quantity differs by {abs(newq-t['qty']):,.0f} from the LC quantity."
            tol = t["tol_pct"]/100 if t["tol_pct"]>0 else (Decimal("0") if t["unit"].lower() in ("pcs","sets","pairs","cartons") else Decimal("0.05"))
            rows=[R("lc","quantity"),R("commercial_invoice","quantity")]
            expl=f"The invoice quantity ({newq:,.0f} {t['unit']}) differs from the LC quantity ({t['qty']:,.0f} {t['unit']}) beyond the applicable tolerance ({float(tol)*100:.0f}%). The presented quantity therefore does not correspond with the credit quantity."
            sugg="Check whether the LC permits quantity tolerance; otherwise amend the LC or align quantities."
    elif rule_id=="QTY-002":
        involved=["commercial_invoice","packing_list","lc"]
        if kind=="contradictory":
            alias = {"PCS":"PIECE","PCS":"PIECES"}.get(t["unit"], t["unit"])
            docs["commercial_invoice"]["quantity"]={"raw":f"{t['qty']:,.0f} {alias}","norm":f"{t['qty']:.0f}"}
            docs["commercial_invoice"]["quantity_unit"]={"raw":alias,"norm":alias.lower()}
            expv=f"{t['qty']:.0f} {t['unit']}"; actv=f"{t['qty']:.0f} {alias}"; diff="Quantity units differ in wording (PCS vs PIECE)"
            rows=[R("commercial_invoice","quantity"),R("packing_list","total_quantity")]
            expl=f"The invoice quantity is {t['qty']:,.0f} {alias} and the packing list total quantity is {t['qty']:,.0f} {t['unit']}: the numerals correspond and PCS/PIECE are unit aliases for the same measure. The evidence therefore contradicts a quantity-mismatch conclusion, but this investigation cannot override the deterministic finding."
            sugg="Human review: confirm the unit alias equivalence; if confirmed, resolve the finding as a false positive through the review workflow."; sev="medium"; conc_override=False
            unc="Quantities correspond numerically; only the unit wording differs (alias). Human confirmation of equivalence required."
        else:
            newq=(t["qty"]*rng.choice([Decimal("0.95"),Decimal("1.08"),Decimal("0.90")])).quantize(Decimal("1"))
            setqty("commercial_invoice","quantity",newq)
            expv=f"{t['qty']:.0f}"; actv=f"{newq:.0f}"; diff=f"Quantity mismatch: invoice {newq:.0f} vs packing list {t['qty']:.0f} (difference {abs(newq-t['qty']):.0f})"
            rows=[R("commercial_invoice","quantity"),R("packing_list","total_quantity")]
            expl=f"The commercial invoice ({t['fnames']['commercial_invoice']}) states {newq:,.0f} {t['unit']} while the packing list ({t['fnames']['packing_list']}) states {t['qty']:,.0f} {t['unit']}. The two presentation documents do not correspond on quantity, differing by {abs(newq-t['qty']):,.0f} {t['unit']}."
            sugg="Correct the invoice or packing list so quantities correspond exactly."
    elif rule_id=="GDS-001":
        bad = rng.choice(["MENS POLYESTER SPORTS JACKETS WITH ZIPPER","LADIES SILK EVENING GOWNS","STAINLESS STEEL PIPE FITTINGS","PLASTIC STORAGE CONTAINERS, SET OF 6"])
        docs["commercial_invoice"]["goods_description"]={"raw":bad,"norm":bad.lower()}; involved=["lc","commercial_invoice"]
        expv=t["desc"]; actv=bad; diff="semantic similarity only 0.24" if kind!="ambiguous" else "semantic similarity 0.58 — partial overlap"
        if kind=="ambiguous":
            docs["commercial_invoice"]["goods_description"]={"raw":t["desc"]+" WITH CONTRAST PRINT","norm":(t["desc"]+" WITH CONTRAST PRINT").lower()}
            actv=docs["commercial_invoice"]["goods_description"]["raw"]; sev="medium"
            expl=f"The invoice description ({actv}) largely corresponds with the LC description but adds wording (WITH CONTRAST PRINT) not in the credit. The overlap is partial, so correspondence should be verified rather than assumed discrepant or compliant on the extracted text alone."
            sugg="Verify the goods description on the invoice corresponds with the LC description (UCP 600 Art. 18(c))."; conc_override=False
        elif kind=="contradictory":
            extra = rng.choice(["AS PER SAMPLE NO. 3","IN ASSORTED COLOURS","AS DESCRIBED IN LC FIELD 45A"])
            docs["commercial_invoice"]["goods_description"]={"raw":t["desc"]+" "+extra,"norm":(t["desc"]+" "+extra).lower()}
            actv=docs["commercial_invoice"]["goods_description"]["raw"]; sev="medium"; conc_override=False
            expl=f"The deterministic finding flags the invoice description, but the extracted invoice description ({actv}) contains the full LC description ({t['desc']}) plus a clarifying suffix, so on the supplied evidence it corresponds with the credit. This investigation cannot override the deterministic finding."
            sugg="Human review: confirm the suffix does not alter the goods; if correspondence is confirmed, resolve the finding as a false positive through the review workflow."; unc=f"Invoice description contains the LC description plus '{extra}'; correspondence appears present despite the flag — human confirmation required."
        else:
            expl=f"The invoice goods description ({bad}) does not correspond with the description in the credit ({t['desc']}). The commercial invoice description must correspond with that appearing in the credit."
            sugg="Re-issue the invoice with a description that corresponds to the credit; UCP 600 Art. 18(c) requires the invoice description to correspond with that in the credit."
        rows=[R("lc","goods_description"),R("commercial_invoice","goods_description")]
    elif rule_id=="GDS-002":
        bad = rng.choice(["MENS POLYESTER SPORTS JACKETS","LADIES SILK EVENING GOWNS","STEEL WRENCH SETS"])
        docs["packing_list"]["goods_description"]={"raw":bad,"norm":bad.lower()}; involved=["commercial_invoice","packing_list"]
        expv=t["desc"]; actv=bad; diff="semantic conflict/dissimilarity (ratio 0.30)"
        rows=[R("commercial_invoice","goods_description"),R("packing_list","goods_description")]
        expl=f"The packing list describes the goods as {bad}, which conflicts with the invoice description ({t['desc']}). Non-invoice documents may use general terms, but a description that conflicts with the invoice is discrepant."
        sugg="Correct whichever document mis-describes the goods; per UCP 600 Art. 14(e), non-invoice documents may use general terms but must not conflict."
    elif rule_id in ("PRT-001","PRT-002","PRT-003"):
        if rule_id=="PRT-001": doc2, f2, ref_f = "commercial_invoice","exporter","beneficiary"; who="Invoice exporter"
        elif rule_id=="PRT-002": doc2, f2, ref_f = "packing_list","exporter","beneficiary"; who="Packing list exporter"
        else: doc2, f2, ref_f = "commercial_invoice","buyer","applicant"; who="Invoice buyer"
        pool = EXPORTERS if ref_f=="beneficiary" else IMPORTERS
        other = rng.choice(pool)
        for _ in range(6):
            pair = (t["exp"][0] if ref_f=="beneficiary" else t["imp"][0], other[0])
            if other[0]!=pair[0] and pair not in _USED_PARTY_PAIRS: break
            other = rng.choice(pool)
        _USED_PARTY_PAIRS.add(((t["exp"][0] if ref_f=="beneficiary" else t["imp"][0]), other[0]))
        variant_name = other[0]
        if kind in ("ambiguous","contradictory"):
            base = t["exp"][0] if ref_f=="beneficiary" else t["imp"][0]
            transforms = [lambda b: b.replace(" LTD"," INTERNATIONAL LTD").replace(" PLC"," INTERNATIONAL PLC"),
                          lambda b: b.replace("LTD","LIMITED").replace("PLC","PUBLIC LIMITED COMPANY"),
                          lambda b: b+" TRADING", lambda b: b.replace(" LTD","").replace(" PLC","")+" INTERNATIONAL"]
            variant_name = rng.choice(transforms)(base)
        docs[doc2][f2]={"raw":variant_name,"norm":norm_name(variant_name)}
        involved=["lc",doc2]; expv=docs["lc"][ref_f]["raw"].split(",")[0]; actv=variant_name
        if kind=="ambiguous":
            diff="similarity 0.72 — verify spelling/suffix"; sev="medium"; conc_override=False
            rows=[R("lc",ref_f),R(doc2,f2,conf=0.68,vstatus="needs_review",disagree=f"LLM proposed '{variant_name}' vs deterministic '{expv}'")]
            expl=f"The LC names {ref_f} as {expv}, while the {who.lower()} is extracted as {variant_name} with a needs_review extraction status and a disagreement note. The names are similar but not identical and the reading itself is disputed, so it cannot be concluded on this evidence whether the party is the same legal party under a longer registered name."
            sugg=f"Check {who.lower()} spelling against the LC exactly; even minor deviations may be raised as a discrepancy."
        elif kind=="contradictory":
            diff="similarity 0.72 — verify spelling/suffix"; sev="medium"; conc_override=False
            rows=[R("lc",ref_f),R(doc2,f2)]
            expl=f"The deterministic finding flags the {who.lower()} against the LC {ref_f}. After normalization the extracted names ({variant_name} vs {expv}) appear to denote the same party (suffix/wording variant only), which contradicts the flag. The investigation cannot override the deterministic finding; a human examiner should confirm the legal name."
            sugg="Human review: confirm the exact legal name; if the normalized match is confirmed, resolve the finding as a false positive through the review workflow, otherwise obtain a corrected document or LC amendment."
        else:
            diff=f"similarity only 0.35"; rows=[R("lc",ref_f),R(doc2,f2)]
            expl=f"The LC {ref_f} is {expv}, while the {who.lower()} on {t['fnames'][doc2]} is {variant_name}. These are different party names and do not match the credit party."
            sugg=f"Correct {who.lower()} to match the LC exactly, or obtain an LC amendment naming the actual party."
    elif rule_id in ("REF-001","REF-002"):
        doc2 = "commercial_invoice" if rule_id=="REF-001" else "packing_list"
        wrong = f"LC-2026-{rng.randint(10000,99999)}"
        docs[doc2]["lc_reference"]={"raw":wrong,"norm":""}
        involved=["lc",doc2]; expv=docs["lc"]["lc_number"]["raw"]; actv=wrong
        diff=f"{DOC_LABEL[doc2]} cites {wrong} but the credit number is {expv}"
        rows=[R("lc","lc_number"),R(doc2,"lc_reference")]
        expl=f"The {DOC_LABEL[doc2].lower()} ({t['fnames'][doc2]}) cites LC reference {wrong}, which is not the number of the credit presented ({expv}). The document therefore does not cite the credit under which it is presented."
        sugg=f"Correct the LC reference on the {DOC_LABEL[doc2].lower()} to the exact credit number ({expv})."
    elif rule_id=="WGT-001":
        docs["packing_list"]["net_weight"]={"raw":f"{(t['gross']+Decimal(rng.choice([120,320,450]))):,.2f} KGS","norm":f"{t['gross']+Decimal(320):.2f}"}
        involved=["packing_list"]; expv=f"gross >= net ({docs['packing_list']['net_weight']['raw']})"; actv=f"gross {t['gross']:,.2f} < net {docs['packing_list']['net_weight']['norm']}"
        diff="Gross weight is lower than net weight — physically inconsistent."
        rows=[R("packing_list","gross_weight"),R("packing_list","net_weight")]
        expl=f"The packing list states gross weight {t['gross']:,.2f} KGS and net weight {docs['packing_list']['net_weight']['raw']}. Gross weight below net weight is physically impossible (gross includes packaging), so the packing list is internally inconsistent."
        sugg="Recalculate gross/net weights; the packing list must be corrected before presentation."; sev="high"
    elif rule_id=="FIN-002":
        over=(t["total"]*rng.choice([Decimal("1.06"),Decimal("0.94"),Decimal("1.12")])).quantize(Decimal("0.01"))
        docs["commercial_invoice"]["total_amount"]={"raw":f"{t['cur']} {over:,.2f}","norm":f"{over:.2f}"}
        involved=["commercial_invoice"]; expv=f"{t['total']:,.2f}"; actv=f"{over:,.2f}"
        diff=f"Unit price x quantity = {t['total']:,.2f}, invoice total is {over:,.2f}."
        rows=[R("commercial_invoice","quantity"),R("commercial_invoice","unit_price"),R("commercial_invoice","total_amount")]
        expl=f"On the invoice, quantity ({t['qty']:,.0f} {t['unit']}) multiplied by unit price ({t['cur']} {t['price']:,.2f}) equals {t['cur']} {t['total']:,.2f}, but the stated total is {t['cur']} {over:,.2f}. The invoice arithmetic does not extend correctly."
        sugg="Recalculate the invoice line extensions and total; arithmetic errors are routinely refused."
    elif rule_id=="DAT-001":
        late = t["expiry"]+timedelta(days=rng.randint(2,12))
        docs["commercial_invoice"]["invoice_date"]={"raw":dates_fmt(late,1),"norm":late.isoformat()}
        involved=["lc","commercial_invoice"]; expv=f"on/before {t['expiry'].isoformat()}"; actv=late.isoformat()
        diff="Invoice is dated after the credit expiry date"
        rows=[R("commercial_invoice","invoice_date"),R("lc","expiry_date"),R("lc","issue_date")]
        expl=f"The invoice is dated {late.isoformat()}, after the credit expiry date ({t['expiry'].isoformat()}). Presentation documents dated after expiry fall outside the credit validity window."
        sugg="Obtain an LC expiry extension before presenting documents."; sev="high"
    elif rule_id=="DAT-002":
        docs["lc"]["expiry_date"]={"raw":dates_fmt(t["latest"]-timedelta(days=5),1),"norm":(t["latest"]-timedelta(days=5)).isoformat()}
        involved=["lc"]; expv=f"expiry >= {t['latest'].isoformat()}"; actv=(t["latest"]-timedelta(days=5)).isoformat()
        diff="LC expires before the latest shipment date — the credit may be unusable"
        rows=[R("lc","expiry_date"),R("lc","latest_shipment_date")]
        expl=f"The LC expiry date ({actv}) falls before its own latest shipment date ({t['latest'].isoformat()}). Goods shipped on the last permitted day could not be presented within expiry, so the credit terms are internally unusable without amendment."
        sugg="Request an LC amendment extending the expiry date."; sev="high"
        if kind=="ambiguous": conc_override=False
    elif rule_id=="SHP-001":
        alt = rng.choice([p for p in ALT_PORTS if p.split(',')[0] not in t["exp"][3]])
        docs["bill_of_lading"]["port_of_loading"]={"raw":alt,"norm":alt.lower()}
        involved=["lc","bill_of_lading"]; expv=t["exp"][3]; actv=alt
        diff=f"Port of loading mismatch: LC requires {expv}, B/L shows {alt}."
        rows=[R("lc","port_of_loading"),R("bill_of_lading","port_of_loading"),R("lc","port_of_discharge"),R("bill_of_lading","port_of_discharge")]
        expl=f"The LC requires shipment from {expv}, but the bill of lading shows port of loading {alt}. The transport document therefore does not indicate shipment from the port of loading stated in the credit."
        sugg="Ensure B/L indicates the port of loading stipulated in the LC."
    elif rule_id=="SHP-002":
        late = t["latest"]+timedelta(days=rng.randint(2,10))
        docs["bill_of_lading"]["shipped_on_board_date"]={"raw":dates_fmt(late,1),"norm":late.isoformat()}
        involved=["lc","bill_of_lading"]; expv=f"<= {t['latest'].isoformat()} (LC Field 44C)"; actv=late.isoformat()
        diff=f"Late shipment: B/L shipped-on-board date ({late.isoformat()}) is later than LC latest date ({t['latest'].isoformat()})."
        rows=[R("lc","latest_shipment_date"),R("bill_of_lading","shipped_on_board_date")]
        expl=f"The bill of lading shipped-on-board date ({late.isoformat()}) is {(late-t['latest']).days} day(s) after the latest shipment date in the credit ({t['latest'].isoformat()}). Shipment after the credit's latest date is discrepant."
        sugg="Obtain LC amendment extending latest shipment date or obtain buyer waiver."; sev="critical"
    elif rule_id=="SHP-003":
        involved=["bill_of_lading"]
        if kind=="ambiguous":
            docs["bill_of_lading"]["clean_on_board_status"]={"raw":"CLEAN ON BOARD — PACKAGING NOT EXAMINED","norm":"UNCLEAR"}
            docs["bill_of_lading"]["clauses"]={"raw":"PACKAGING NOT EXAMINED","norm":""}
            expv="Clean on board without adverse notation"; actv="CLEAN ON BOARD — PACKAGING NOT EXAMINED"
            diff="Clean on board status unclear — manual review required."
            rows=[R("bill_of_lading","clean_on_board_status")]
            expl=f"The transport document wording ({actv}) is unclear: it asserts clean on board while stating packaging was not examined. Whether this is a claused notation expressly declaring a defective condition cannot be concluded from the extracted status alone."
            sugg="Inspect the Bill of Lading for clean on board notation and any claused remarks."; sev="medium"; conc_override=False
        elif kind=="contradictory":
            flagged = rng.choice(["BROKEN RICE 5% MAX BROKEN","SECOND HAND DRUMS","USED RECONDITIONED MACHINERY — NORMAL WEAR","CRUSHED STONE AGGREGATE","RECYCLED COTTON YARN"])
            docs["bill_of_lading"]["clean_on_board_status"]={"raw":flagged,"norm":"UNCLEAR"}
            expv="Clean on board without adverse notation"; actv=flagged
            diff="Clean on board status unclear — manual review required."
            rows=[R("bill_of_lading","clean_on_board_status"),R("bill_of_lading","goods_description")]
            expl=f"The wording flagged on the bill of lading ({actv}) describes the goods/commodity itself, not a defective condition of goods or packaging. That wording does not by itself make the document claused, contradicting the flag; the deterministic finding cannot be overridden by this investigation."
            sugg="Human review: confirm no defective-condition clause exists on the B/L; if confirmed, resolve the finding as a false positive through the review workflow."; sev="medium"; conc_override=False
        else:
            clause = rng.choice(["18 cartons wet damaged and crushed","3 drums leaking oil","bags torn, contents spilling"])
            docs["bill_of_lading"]["clean_on_board_status"]={"raw":clause.upper(),"norm":"CLAUSED"}
            expv="Clean on Board without claused notation (UCP 600 Art. 27)"; actv=clause.upper()
            diff=f"Transport document is claused: {clause}"
            rows=[R("bill_of_lading","clean_on_board_status")]
            expl=f"The bill of lading bears the notation '{clause}', which expressly declares a defective condition of the goods/packaging. A transport document bearing such a clause is not clean and will not be accepted."
            sugg="Banks will refuse claused transport documents. Request carrier to reissue clean B/L."; sev="critical"
    elif rule_id=="INS-001":
        if rng.random()<0.25:
            other_cur = rng.choice([c for c in ["USD","EUR","GBP"] if c!=t["cur"]])
            docs["insurance_certificate"]["currency"]={"raw":other_cur,"norm":other_cur}
            docs["insurance_certificate"]["insured_amount"]={"raw":f"{other_cur} {(t['total']*Decimal('1.10')).quantize(Decimal('0.01')):,.2f}","norm":f"{(t['total']*Decimal('1.10')).quantize(Decimal('0.01')):.2f}"}
            sev="critical"; expv=f"{t['cur']} (Credit Currency)"; actv=other_cur
            diff=f"Insurance policy currency ({other_cur}) does not match credit currency ({t['cur']})."
            sugg="Reissue insurance certificate in the credit currency per UCP 600 Article 28(a)."
            expl=f"The insurance document is in {other_cur} while the credit currency is {t['cur']}. The insurance document must be in the same currency as the credit."
        else:
            amt=(t['total']*rng.choice([Decimal("0.95"),Decimal("1.00"),Decimal("1.05")])).quantize(Decimal("0.01"))
            minr=(t["total"]*Decimal("1.10")).quantize(Decimal("0.01"))
            docs["insurance_certificate"]["insured_amount"]={"raw":f"{t['cur']} {amt:,.2f}","norm":f"{amt:.2f}"}
            sev="high"; expv=f">= {minr} (110% default of {t['total']:,.2f})"; actv=f"{amt:.2f}"
            diff=f"Insurance coverage is under-insured by {(minr-amt):,.2f} (less than 110% default)."
            sugg="Increase insurance coverage to at least 110% of CIF/CIP value per UCP 600 Article 28(f)(ii)."
            expl=f"The sum insured is {t['cur']} {amt:,.2f} against an invoice (CIF) value of {t['cur']} {t['total']:,.2f}. 110% of that value is {t['cur']} {minr:,.2f}, so cover is short by {t['cur']} {(minr-amt):,.2f} where no different percentage is stipulated in the credit."
        involved=["lc","commercial_invoice","insurance_certificate"]
        rows=[R("insurance_certificate","insured_amount"),R("commercial_invoice","total_amount"),R("lc","currency")]
        if weak: rows[0]=R("insurance_certificate","insured_amount",conf=0.7,vstatus="needs_review",disagree="LLM proposed '%s' vs deterministic '%s'"%(docs["insurance_certificate"]["insured_amount"]["raw"], f"{t['cur']} {(t['total']*Decimal('1.10')):,.2f}"))
    elif rule_id=="INS-002":
        late=t["bl_date"]+timedelta(days=rng.randint(2,7))
        docs["insurance_certificate"]["effective_date"]={"raw":dates_fmt(late,1),"norm":late.isoformat()}
        involved=["insurance_certificate","bill_of_lading"]; expv=f"<= {t['bl_date'].isoformat()} (Shipped on Board Date)"; actv=late.isoformat()
        diff=f"Insurance effective date ({late.isoformat()}) is later than shipment date ({t['bl_date'].isoformat()}) — goods uninsured at shipment (UCP 600 Art. 28(e))."
        rows=[R("insurance_certificate","effective_date"),R("bill_of_lading","shipped_on_board_date")]
        expl=f"The insurance effective date ({late.isoformat()}) is after the shipped-on-board date ({t['bl_date'].isoformat()}). Cover must be effective no later than shipment (or appear effective from a date not later than shipment); no such earlier-effect wording is in the supplied evidence."
        sugg="Obtain endorsement from insurer confirming coverage attached on or before shipment date."; sev="critical"
    elif rule_id=="COO-001":
        other_country = rng.choice([c for c in ["INDIA","CHINA","VIETNAM","THAILAND","TURKEY","PAKISTAN"] if c!=t["exp"][2]])
        docs["certificate_of_origin"]["country_of_origin"]={"raw":other_country,"norm":other_country.lower()}
        involved=["lc","commercial_invoice","certificate_of_origin"]; expv=t["exp"][2]; actv=other_country
        diff=f"Country of origin conflict: COO states {other_country}, but LC requires {t['exp'][2]} (ISBP 821 para L2)."
        rows=[R("certificate_of_origin","country_of_origin"),R("lc","country_of_origin"),R("commercial_invoice","country_of_origin")]
        if kind=="ambiguous":
            expl=f"The certificate of origin states country of origin {other_country} while the LC/invoice origin is {t['exp'][2]}. Origin correspondence therefore needs human verification against the credit stipulation before a conclusion is drawn."
            sugg="Human review: verify the stipulated origin in the credit against the COO and invoice, and obtain a corrected COO if the origins genuinely conflict."; sev="high"; conc_override=False
            unc=f"Origin wording differs between COO ({other_country}) and LC/invoice ({t['exp'][2]}); whether the credit stipulates the COO country as stated cannot be concluded without examiner review."
        else:
            expl=f"The certificate of origin states country of origin {other_country}, conflicting with the LC/invoice origin {t['exp'][2]}. The COO must not conflict with the credit or the other documents on origin."
            sugg="Reissue Certificate of Origin to match the country of origin stipulated in the credit."; sev="critical"
    elif rule_id=="ISP-001":
        involved=["inspection_certificate"]
        if kind=="ambiguous":
            stmt = rng.choice(["GOODS INSPECTED — RESULTS AS PER ATTACHED SHEET (NOT ENCLOSED)","INSPECTION PERFORMED — CONFORMITY TO BE CONFIRMED BY LABORATORY REPORT PENDING","VISUAL INSPECTION ONLY — DIMENSIONAL TESTS NOT PERFORMED","CERTIFICATE ISSUED WITHOUT PREJUDICE TO QUALITY RESULTS TO FOLLOW"])
            docs["inspection_certificate"]["conformity_statement"]={"raw":stmt,"norm":""}
            expv="Conformity Verified / Passed"; actv=docs["inspection_certificate"]["conformity_statement"]["raw"]
            diff="Inspection conformity statement is ambiguous and requires human verification."
            rows=[R("inspection_certificate","conformity_statement")]
            expl=f"The inspection certificate ({actv}) does not itself certify conformity: it refers to an attached sheet that is not in the presentation. Whether the goods were certified conforming cannot be concluded from the supplied document alone."
            sugg="Review inspection certificate wording manually; obtain the attached results sheet or a certificate expressly certifying conformity."; sev="medium"; conc_override=False
        else:
            stmt = rng.choice(["INSPECTION FAILED — GOODS DO NOT CONFORM TO SPECIFICATION","REJECTED — PACKING AND MARKING DO NOT MEET CONTRACT REQUIREMENTS","FAIL — SAMPLES EXCEED AGREED DEFECT TOLERANCE"])
            docs["inspection_certificate"]["conformity_statement"]={"raw":stmt,"norm":"REJECTED"}
            expv="Conformity Verified / Passed"; actv=docs["inspection_certificate"]["conformity_statement"]["raw"]
            diff="Inspection certificate indicates failed or non-conforming goods."
            rows=[R("inspection_certificate","conformity_statement")]
            expl=f"The inspection certificate states the goods do not conform ({actv}). A certificate evidencing non-conformity conflicts with the presentation and is not a clean conformity certification."
            sugg="Obtain clean inspection certificate confirming contractual conformity."; sev="critical"
    else:
        raise ValueError(rule_id)
    if sev is None:
        sev = "low" if kind=="inconclusive" else (meta["default_severity"] if kind in ("conclusive","warnings") else "medium")
    if kind=="inconclusive":
        pass
    if kind=="warnings" and rows:
        r = rows[-1]
        if r.get("validation_status")=="verified":
            r["validation_status"]="needs_review"; r["confidence"]=0.7
            raw=r["raw_value"]; prop=re.sub(r"\d", lambda m: str((int(m.group())+1)%10), raw, count=1)
            r["disagreement_notes"]=f"LLM proposed '{prop}' vs deterministic '{raw}'"
        if not unc:
            unc=f"Extraction disagreement on {r['filename']}:{r['field']} (needs_review); extracted values support the finding, but confirm that field reading before relying on it."
    return finish_inv(t, rng, meta, rule_id, sev, expv, actv, diff, sugg, rows, involved, expl, unc, (conc_override if conc_override is not None else is_conc), conf_hi if kind in ("conclusive","warnings") else conf_lo, scenario_slug, [meta["field"]])

def finish_inv(t, rng, meta, rule_id, sev, expv, actv, diff, sugg, rows, involved, expl, unc, is_conc, raw_conf, scenario_slug, related_fields):
    fid = f"finding-{t['seq']:06d}"
    doc_types = list(dict.fromkeys(involved))
    all_docs = doc_types
    # include lc/invoice framing docs when involved presentation benefits (keep minimal: involved only)
    initial = [{"document_id": r["document_id"], "filename": r["filename"], "page": r["page"], "evidence_text": r["evidence_text"], "field": r["field"]} for r in rows]
    finding = {"finding_id": fid, "category": meta["category"], "title": meta["title"],
      "description": f"{meta['title']}. Verified value: '{actv or '—'}' vs expected '{expv or '—'}'.{(' Difference: '+diff+'. ') if diff else ''}Governing reference: {meta['rule']}.",
      "severity": sev, "rule_reference": meta["rule"], "expected_value": str(expv), "actual_value": str(actv), "difference": str(diff),
      "related_documents": [{"document_id": t["doc_ids"][d], "filename": t["fnames"][d]} for d in doc_types],
      "related_fields": related_fields, "suggested_action": sugg, "initial_evidence": initial}
    ref = ref_for(rule_id, rng, force_null=(rule_id in ("REF-001","REF-002")))
    if not rows:
        is_conc = False
        if not unc: unc = "No cross-document evidence rows were supplied to support a conclusion."
    if not is_conc and not unc:
        unc = "Evidence is insufficient or ambiguous on the supplied presentation; a human examiner must verify the underlying document(s) before concluding."
    status, final_conf = simulate_status(rows, ref is not None, is_conc, unc, raw_conf)
    affected_fields = list(dict.fromkeys([r["field"] for r in rows])) or related_fields
    assistant = {"discrepancy_id": fid, "discrepancy_type": meta["category"], "severity": sev, "explanation": expl,
      "affected_documents": [t["fnames"][d] for d in doc_types], "affected_fields": affected_fields,
      "evidence": [{"document_id": r["document_id"], "filename": r["filename"], "page": r["page"], "field": r["field"],
                    "value": r["normalized_value"], "evidence_text": r["evidence_text"], "is_verified": False} for r in rows],
      "relevant_reference": ref, "suggested_review_action": sugg,
      "uncertainty_notes": (unc if (not is_conc or status=="completed_with_warnings") else None),
      "confidence_score": final_conf, "is_conclusive": bool(is_conc), "confidence_explanation": None}
    # validate against real model
    DiscrepancyInvestigationResult.model_validate(assistant)
    user_obj = {"finding": finding, "documents": docs_list(t, all_docs), "evidence": rows,
                "retrieved_regulatory_rules": ([{"chunk_id": ref["chunk_id"], "regulation": ref["regulation"], "article": ref["article"], "title": ref["title"], "content": ref["citation_text"], "score": ref["relevance_score"]}] if ref else [])}
    return {"task_type":"investigation","scenario":scenario_slug,"user_obj":user_obj,"assistant":assistant,
            "rule_id": rule_id, "expected_status": status,
            "quality":{"verification_status":"verified","regulatory_status":"corpus_verified" if ref else "no_reference",
                       "transaction_group_id":f"TXN-2026-{t['seq']:06d}","synthetic_or_real":"synthetic"}}

def build_inv_missing(txn, rng, rule_id, scenario_slug):
    """Insufficient-evidence variant: one side's field row absent."""
    t = copy.deepcopy(txn); docs=t["docs"]; meta=CHECK[rule_id]
    sides = {
      "CUR-001": ("lc","currency","commercial_invoice","currency"), "AMT-001": ("lc","amount","commercial_invoice","total_amount"),
      "QTY-001": ("lc","quantity","commercial_invoice","quantity"), "QTY-002": ("commercial_invoice","quantity","packing_list","total_quantity"),
      "GDS-001": ("lc","goods_description","commercial_invoice","goods_description"), "GDS-002": ("commercial_invoice","goods_description","packing_list","goods_description"),
      "PRT-001": ("lc","beneficiary","commercial_invoice","exporter"), "PRT-002": ("lc","beneficiary","packing_list","exporter"),
      "PRT-003": ("lc","applicant","commercial_invoice","buyer"), "REF-001": ("lc","lc_number","commercial_invoice","lc_reference"),
      "REF-002": ("lc","lc_number","packing_list","lc_reference"), "DAT-001": ("commercial_invoice","invoice_date","lc","expiry_date"),
      "DAT-002": ("lc","expiry_date","lc","latest_shipment_date"), "SHP-001": ("lc","port_of_loading","bill_of_lading","port_of_loading"),
      "SHP-002": ("lc","latest_shipment_date","bill_of_lading","shipped_on_board_date"), "SHP-003": ("bill_of_lading","clean_on_board_status","bill_of_lading","clean_on_board_status"),
      "INS-001": ("insurance_certificate","insured_amount","commercial_invoice","total_amount"), "INS-002": ("insurance_certificate","effective_date","bill_of_lading","shipped_on_board_date"),
      "COO-001": ("certificate_of_origin","country_of_origin","lc","country_of_origin"), "ISP-001": ("inspection_certificate","conformity_statement","inspection_certificate","conformity_statement"),
      "FIN-002": ("commercial_invoice","total_amount","commercial_invoice","quantity"), "WGT-001": ("packing_list","gross_weight","packing_list","net_weight"),
    }
    a_doc,a_f,b_doc,b_f = sides[rule_id]
    drop_first = rng.random()<0.5 and a_doc!=b_doc
    rows=[]; involved=list(dict.fromkeys([a_doc,b_doc]))
    if a_doc==b_doc:
        rows=[make_row(t,a_doc,a_f)]; missing_label=f"{a_f} comparison field"
    elif drop_first:
        rows=[make_row(t,b_doc,b_f)]; missing_label=f"{a_f} on {DOC_LABEL[a_doc]}"
    else:
        rows=[make_row(t,a_doc,a_f)]; missing_label=f"{b_f} on {DOC_LABEL[b_doc]}"
    sev="low"; expv=""; actv=""
    if rule_id=="DAT-001" and not drop_first:
        actv=docs["commercial_invoice"]["invoice_date"]["norm"]; expv=f"on/before {t['expiry'].isoformat()}"
    sugg = f"Locate and verify the missing {missing_label} manually before concluding on this check."
    expl = (f"The supplied extracted evidence does not contain {missing_label}, so this comparison cannot be completed from the extracted fields. "
            f"A value not found by extraction does not prove the value is absent from the original document, and missing evidence is not proof of a discrepancy.")
    unc = f"Missing evidence: {missing_label} was not extracted; the underlying document must be inspected before any conclusion."
    return finish_inv(t, rng, meta, rule_id, sev, expv, actv, "insufficient evidence: field not extracted", sugg, rows, involved, expl, unc, False, rng.uniform(0.3,0.48), scenario_slug, [meta["field"]])

# ---------------- extraction rendering ----------------
RENDER = {
 "lc": ["lc_number","issue_date","currency","amount","tolerance","quantity","applicant","beneficiary","issuing_bank","advising_bank","port_of_loading","port_of_discharge","latest_shipment_date","expiry_date","expiry_place","partial_shipments","transhipment","incoterms","goods_description","required_documents","country_of_origin"],
 "commercial_invoice": ["invoice_number","invoice_date","exporter","buyer","lc_reference","po_reference","country_of_origin","incoterms","currency","goods_description","hs_code","quantity","unit_price","total_amount"],
 "packing_list": ["packing_list_number","packing_list_date","exporter","buyer","lc_reference","invoice_reference","goods_description","total_packages","total_quantity","gross_weight","net_weight","measurement","marks_and_numbers"],
 "bill_of_lading": ["bl_number","shipper","consignee","notify_party","carrier","vessel","voyage_number","port_of_loading","port_of_discharge","place_of_receipt","place_of_delivery","shipped_on_board_date","freight_terms","number_of_originals","clean_on_board_status","goods_description","total_packages","gross_weight","measurement","marks_and_numbers"],
 "certificate_of_origin": ["certificate_number","exporter","consignee","country_of_origin","country_of_destination","issuing_authority","issue_date","goods_description","quantity","gross_weight","marks_and_numbers"],
 "insurance_certificate": ["policy_number","insurance_company","insured_party","beneficiary","currency","insured_amount","coverage_percentage","coverage_type","effective_date","claims_payable_location","shipment_details"],
 "inspection_certificate": ["certificate_number","inspection_agency","inspector_name","inspection_date","inspection_location","goods_inspected","quantity_inspected","conformity_statement"],
}
OMITTABLE = {
 "lc": ["expiry_date","expiry_place","tolerance","advising_bank","incoterms","country_of_origin","partial_shipments"],
 "commercial_invoice": ["po_reference","country_of_origin","incoterms","hs_code"],
 "packing_list": ["invoice_reference","measurement","marks_and_numbers","buyer"],
 "bill_of_lading": ["place_of_receipt","place_of_delivery","notify_party","measurement","voyage_number"],
 "certificate_of_origin": ["country_of_destination","marks_and_numbers","gross_weight"],
 "insurance_certificate": ["beneficiary","claims_payable_location","shipment_details","coverage_percentage"],
 "inspection_certificate": ["inspector_name","inspection_location","quantity_inspected"],
}

def is_optional(cls, field):
    ann = str(cls.model_fields[field].annotation)
    return ("Optional" in ann) or ("None" in ann) or ("NoneType" in ann)

def default_for(cls, field):
    ann = str(cls.model_fields[field].annotation)
    if "list" in ann.lower(): return []
    return None if is_optional(cls, field) else ""

def schema_value(txn, doc, field):
    e = txn["docs"][doc].get(field)
    if e is None: return None
    name = field
    if name == "hs_code": return e["raw"]
    if field in ("issue_date","expiry_date","invoice_date","packing_list_date","shipped_on_board_date","effective_date","inspection_date","latest_shipment_date"):
        return e["norm"]
    if field in ("amount","unit_price","total_amount","insured_amount","coverage_percentage"):
        try: return float(Decimal(e["norm"]))
        except Exception: return e["raw"]
    if field == "total_quantity" and doc=="commercial_invoice":
        try: return int(Decimal(e["norm"]))
        except Exception: return e["raw"]
    if field in ("total_packages","total_cartons") and doc=="packing_list":
        try: return int(Decimal(e["norm"]))
        except Exception: return e["raw"]
    if field == "is_clean_on_board": return e["norm"]=="CLEAN"
    if field == "is_approved": return e["norm"]=="PASSED"
    if field == "is_certified": return True
    if field == "quality_result": return "PASSED" if txn["docs"]["inspection_certificate"]["conformity_statement"]["norm"]=="PASSED" else "FAILED"
    if field == "tolerance_plus": return float(txn["tol_pct"]) if txn["tol_pct"] else None
    if field == "tolerance_minus": return float(txn["tol_pct"]) if txn["tol_pct"] else None
    if field == "documents_required": return ""
    if field == "additional_conditions": return ""
    if field == "subtotal":
        return float(txn["total"]) if txn.get("_breakdown") else None
    if field == "freight":
        return float((txn["total"]*Decimal("0.04")).quantize(Decimal("0.01"))) if txn.get("_breakdown") else None
    if field == "insurance":
        return float((txn["total"]*Decimal("0.01")).quantize(Decimal("0.01"))) if txn.get("_breakdown") else None
    if field == "discount" or field=="tax": return None
    if field == "quantity_unit":
        return txn["unit"]
    if field == "clauses": return []
    if field == "container_numbers": return txn.get("_containers", [])
    if field == "seal_numbers": return txn.get("_seals", [])
    if field == "hs_codes": return [txn["hs"]]
    if field == "origin_criteria": return "WHOLLY OBTAINED" if txn.get("_coo_criteria") else None
    if field == "expiry_date" and doc=="insurance_certificate": return None
    if field == "line_items":
        return [{"item_number": None, "description": txn["desc"], "hs_code": txn["hs"], "quantity": float(txn["qty"]), "unit": txn["unit"], "unit_price": float(txn["price"]), "total_amount": float(txn["total"])}]
    if field == "items":
        return [{"package_number": None, "description": txn["desc"], "quantity": float(txn["qty"]), "unit": txn["unit"], "carton_count": txn["cartons"], "gross_weight": float(txn["gross"]), "net_weight": float(txn["net"]), "measurement": f"{txn['cbm']} CBM"}]
    if field == "institute_cargo_clauses":
        return ["ICC(A)","WAR","STRIKES"] if txn.get("_icc_list") else []
    return e["raw"]

def render_doc(txn, doc, rng, style, omit, ocr=False, unreadable=None):
    unreadable = unreadable or set()
    title = DOC_LABEL[doc].upper()
    lines = [title]
    if doc=="lc" and style==1:
        tagmap = {"lc_number":":20:","issue_date":":31C:","expiry_date":":31D:","currency":":32B:","amount":":32B:","tolerance":":39A:","partial_shipments":":43P:","transhipment":":43T:","latest_shipment_date":":44C:","port_of_loading":":44E:","port_of_discharge":":44F:","goods_description":":45A:","required_documents":":46A:","applicant":":50:","issuing_bank":":52A:","advising_bank":":57A:","beneficiary":":59:"}
        for f in RENDER[doc]:
            if f in omit or f in ("currency","expiry_place","incoterms","country_of_origin"): continue
            e = txn["docs"][doc].get(f)
            if not e or e["raw"]=="": continue
            val = f"[illegible]" if f in unreadable else e["raw"]
            lines.append(f"{tagmap.get(f,f.upper())} {val}")
        lines.append(":31D: EXPIRY AT ADVISING BANK COUNTERS" if "expiry_date" not in omit else "")
    else:
        for f in RENDER[doc]:
            if f in omit: continue
            e = txn["docs"][doc].get(f)
            if not e or e["raw"]=="": continue
            lab = LABELS[doc].get(f, f)
            val = "[illegible]" if f in unreadable else e["raw"]
            lines.append(f"{lab}: {val}")
        if doc=="commercial_invoice" and txn.get("_breakdown"):
            lines.append(f"Freight Charges: {txn['cur']} {(txn['total']*Decimal('0.04')).quantize(Decimal('0.01')):,.2f}")
            lines.append(f"Insurance Charges: {txn['cur']} {(txn['total']*Decimal('0.01')).quantize(Decimal('0.01')):,.2f}")
        if doc=="bill_of_lading" and txn.get("_containers"):
            lines.append("Container Numbers: " + ", ".join(txn["_containers"]))
            lines.append("Seal Numbers: " + ", ".join(txn["_seals"]))
        if doc=="certificate_of_origin" and txn.get("_coo_criteria"):
            lines.append("Origin Criteria: WHOLLY OBTAINED")
            lines.append("HS Codes: " + txn["hs"])
        if doc=="insurance_certificate" and txn.get("_icc_list"):
            lines.append("Institute Cargo Clauses: ICC(A), War, Strikes")
    text = "\n".join([ln for ln in lines if ln])
    if ocr:
        # corrupt labels/long alphabetic words only; digit tokens stay intact (backend grounding limit)
        def repl(m):
            w = m.group(0)
            if any(ch.isdigit() for ch in w): return w
            return w.replace("O","0").replace("l","I") if len(w)>6 else w
        text = re.sub(r"[A-Za-z]{7,}", repl, text)
        text = text.replace("Total", "T0tal").replace("Gross", "Gr0ss")
    return text

def build_extraction(txn0, rng, doc, kind, split, scenario_slug):
    txn = copy.deepcopy(txn0)
    cls = SCHEMAS[doc]
    style = 1 if (doc=="lc" and rng.random()<0.35) else 0
    omit=set(); unreadable=set()
    if kind=="missing_fields":
        n = rng.randint(1,3); omit=set(rng.sample(OMITTABLE[doc], min(n,len(OMITTABLE[doc]))))
    if kind=="ocr_degraded":
        if rng.random()<0.5:
            unreadable=set(rng.sample(RENDER[doc], rng.randint(1,2)))
    if doc=="commercial_invoice" and rng.random()<0.3: txn["_breakdown"]=True
    if doc=="bill_of_lading" and rng.random()<0.4:
        txn["_containers"]=[f"MSKU{rng.randint(100000,999999)}", f"TCNU{rng.randint(100000,999999)}"]; txn["_seals"]=[f"SL{rng.randint(10000,99999)}"]
    if doc=="certificate_of_origin" and rng.random()<0.4: txn["_coo_criteria"]=True
    if doc=="insurance_certificate" and rng.random()<0.4: txn["_icc_list"]=True
    text = render_doc(txn, doc, rng, style, omit, ocr=(kind=="ocr_degraded"), unreadable=unreadable)
    rendered_fields = set(RENDER[doc]) - omit - unreadable
    if doc=="lc" and style==1: rendered_fields.discard("expiry_place"); rendered_fields.discard("incoterms"); rendered_fields.discard("country_of_origin")
    if txn.get("_coo_criteria"): rendered_fields.add("origin_criteria"); rendered_fields.add("hs_codes")
    if txn.get("_icc_list"): rendered_fields.add("institute_cargo_clauses")
    if txn.get("_containers"): rendered_fields.update(["container_numbers","seal_numbers"])
    if txn.get("_breakdown"): rendered_fields.update(["subtotal","freight","insurance"])
    out={}
    for f in cls.model_fields:
        if f in rendered_fields or f in ("line_items","items"):
            if f=="line_items" and doc!="commercial_invoice": out[f]=default_for(cls,f); continue
            if f=="items" and doc!="packing_list": out[f]=default_for(cls,f); continue
            v = schema_value(txn, doc, f)
            out[f]= default_for(cls,f) if v is None else v
        elif f=="documents_required":
            out[f]=""
        else:
            out[f]=default_for(cls,f)
    # fields not in RENDER spec but schema-present with canonical values rendered implicitly:
    obj = cls.model_validate(out)
    # grounding check (backend): fail -> caller retries
    pages=[PageData(page_number=1,text=text)]
    for fn,val in obj.model_dump(mode="json").items():
        if val in (None,"",[]) or isinstance(val,(list,dict,bool)): continue
        if ground_value_in_pages(fn, str(val), pages, normalized_value=_normalize_for_field(fn,str(val))) is None:
            raise ValueError(f"ungrounded {doc}.{fn}={val!r}")
    user_text = (f"Document type: {doc} ({DOC_LABEL[doc]})\nTarget fields: {json.dumps(list(cls.model_fields.keys()))}\n\n"
                 f"Document text:\n<<<\n--- page 1 ---\n{text}\n>>>")
    exp_in = {"document_type": doc, "target_fields": list(cls.model_fields.keys()), "document_text": text}
    return {"task_type":"extraction","scenario":scenario_slug,"user_text":user_text,"expected_input":exp_in,"assistant":obj.model_dump(mode="json"),
            "quality":{"verification_status":"verified","regulatory_status":"not_applicable","transaction_group_id":f"TXN-2026-{txn['seq']:06d}","synthetic_or_real":"synthetic"}}

SCENARIO_BY_RULE = {
 "CUR-001":"invoice_currency_mismatch","AMT-001":"invoice_amount_exceeds_lc_tolerance","QTY-001":"invoice_quantity_vs_lc_mismatch",
 "QTY-002":"cross_document_quantity_mismatch","GDS-001":"invoice_goods_vs_lc_mismatch","GDS-002":"invoice_goods_vs_packing_list_conflict",
 "PRT-001":"beneficiary_exporter_mismatch","PRT-002":"packing_list_exporter_mismatch","PRT-003":"applicant_buyer_mismatch",
 "REF-001":"invoice_lc_reference_mismatch","REF-002":"packing_list_lc_reference_mismatch","WGT-001":"gross_below_net_weight",
 "FIN-002":"invoice_arithmetic_error","DAT-001":"invoice_after_lc_expiry","DAT-002":"lc_expiry_before_latest_shipment",
 "SHP-001":"bl_port_mismatch","SHP-002":"late_shipment_bl","SHP-003":"claused_bl","INS-001":"insurance_underinsured_or_currency",
 "INS-002":"insurance_effective_after_shipment","COO-001":"coo_origin_conflict","ISP-001":"inspection_nonconformity",
 "required_field":"missing_required_field","required_document":"missing_required_document",
}

def make_specs():
    # (bucket, kind, rule_id, count) -- totals: cross 600, financial 400, missing 300,
    # ambiguous 400, extraction 800 = 2500
    specs = []
    cross = [("QTY-001",60),("QTY-002",80),("GDS-001",85),("GDS-002",50),("PRT-001",45),("PRT-002",35),("PRT-003",35),("REF-001",35),("REF-002",20),("SHP-001",50),("SHP-002",45),("DAT-001",30),("DAT-002",15)]
    for r,n in cross: specs.append(("cross_document_discrepancy","conclusive",r,n))
    specs.append(("cross_document_discrepancy","conclusive","required_document",15))
    fin = [("CUR-001",70),("AMT-001",140),("FIN-002",50),("INS-001",70),("INS-002",50),("WGT-001",20)]
    for r,n in fin: specs.append(("financial_discrepancy","conclusive",r,n))
    for r,n in [("AMT-001",30),("CUR-001",25),("QTY-001",30),("QTY-002",25),("GDS-001",25),("PRT-001",25),("DAT-001",25),("SHP-002",30),("INS-001",30),("COO-001",15),("ISP-001",15),("FIN-002",10)]:
        specs.append(("missing_or_insufficient_evidence","inconclusive",r,n))
    specs.append(("missing_or_insufficient_evidence","missing_required","required_field",15))
    amb = [("GDS-001",40),("PRT-001",40),("QTY-001",25),("SHP-003",25),("ISP-001",25),("DAT-002",20),("COO-001",25)]
    for r,n in amb: specs.append(("ambiguous_human_review","ambiguous",r,n))
    for r in ["AMT-001","QTY-002","GDS-001","SHP-002","INS-001","CUR-001","FIN-002","DAT-001","SHP-001","QTY-001"]:
        specs.append(("ambiguous_human_review","warnings",r,10))
    for r,n in [("PRT-001",30),("GDS-001",30),("SHP-003",20),("QTY-002",10),("PRT-003",10)]:
        specs.append(("ambiguous_human_review","contradictory",r,n))
    for kind,n in [("valid_presentation",450),("ocr_degraded",200),("missing_fields",150)]:
        specs.append((kind,"extraction",None,n))
    return specs

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--quick", action="store_true"); args=ap.parse_args()
    specs = make_specs()
    total = sum(s[3] for s in specs)
    print("planned total", total)
    by_bucket=Counter()
    for b,k,r,n in specs: by_bucket[b]+=n
    print(dict(by_bucket))
    if args.quick:
        specs=[(b,k,r,min(n,2)) for (b,k,r,n) in specs]; total=sum(s[3] for s in specs); print("quick total",total)
    OUT.mkdir(parents=True, exist_ok=True)
    seq=30000; records=[]; failures=[]
    split_counts={"train":0,"validation":0,"test":0}
    def split_for(i, n):
        # deterministic proportional assignment per spec block: first 80% train etc by global index within spec
        frac = (i+0.5)/max(n,1)
        return "train" if frac<0.8 else ("validation" if frac<0.9 else "test")
    for (bucket,kind,rule,count) in specs:
        made=0; idx=0; attempts=0
        while made<count and attempts<count*6+20:
            attempts+=1
            rng=random.Random(900000+seq*7+attempts)
            txn=gen_txn(rng, seq); split=split_for(made,count); rng_split_seed=seq
            try:
                if kind=="extraction":
                    doc = rng.choice(list(SCHEMAS.keys())) if False else None
                    # doc chosen deterministically rotating by made for balance
                    doclist=list(SCHEMAS.keys()); doc=doclist[(made+seq)%len(doclist)]
                    slug = f"{bucket}_{doc}"
                    res = build_extraction(txn, rng, doc, bucket, split, slug)
                    quality=dict(res.pop("quality")); exp_in=res.pop("expected_input"); assistant=res.pop("assistant")
                    user_text=res.pop("user_text"); scenario=res.pop("scenario")
                    rec={"id":None,"task_type":"extraction","scenario":scenario,"bucket":bucket,
                         "expected_input":exp_in,"expected_output":assistant,
                         "messages":[{"role":"system","content":EXT_SYSTEM},{"role":"user","content":user_text},{"role":"assistant","content":json.dumps(assistant,ensure_ascii=False)}],
                         "quality":{**quality,"rule_id":None,"expected_validator_status":None},"_split":split}
                elif kind=="inconclusive":
                    res=build_inv_missing(txn, rng, rule, SCENARIO_BY_RULE[rule])
                    quality=res.pop("quality"); assistant=res.pop("assistant"); user_obj=res.pop("user_obj"); status=res.pop("expected_status"); res.pop("task_type"); scenario=res.pop("scenario")
                    rec={"id":None,"task_type":"investigation","scenario":scenario,"bucket":bucket,
                         "expected_input":user_obj,"expected_output":assistant,
                         "messages":[{"role":"system","content":INV_SYSTEM},{"role":"user","content":json.dumps(user_obj,ensure_ascii=False,indent=2)},{"role":"assistant","content":json.dumps(assistant,ensure_ascii=False)}],
                         "quality":{**quality,"rule_id":rule,"expected_validator_status":status},"_split":split}
                else:
                    slug=SCENARIO_BY_RULE[rule]
                    if kind=="missing_required":
                        res=build_inv(txn, rng, rule, kind, slug)
                    else:
                        res=build_inv(txn, rng, rule, kind, slug)
                    quality=res.pop("quality"); assistant=res.pop("assistant"); user_obj=res.pop("user_obj"); status=res.pop("expected_status"); res.pop("task_type"); scenario=res.pop("scenario")
                    rec={"id":None,"task_type":"investigation","scenario":scenario,"bucket":bucket,
                         "expected_input":user_obj,"expected_output":assistant,
                         "messages":[{"role":"system","content":INV_SYSTEM},{"role":"user","content":json.dumps(user_obj,ensure_ascii=False,indent=2)},{"role":"assistant","content":json.dumps(assistant,ensure_ascii=False)}],
                         "quality":{**quality,"rule_id":rule,"expected_validator_status":status},"_split":split}
            except Exception as e:
                failures.append((bucket,kind,rule,str(e)[:200])); seq+=1; continue
            records.append(rec); made+=1; seq+=1
        if made<count: failures.append((bucket,kind,rule,f"UNDERFILLED made={made}/{count}"))
    # global transaction-group split assignment at exact 80/10/10 quotas
    def _hk(r):
        return hashlib.sha256(r["quality"]["transaction_group_id"].encode()).hexdigest()
    records.sort(key=_hk)
    n_train = round(len(records)*0.8); n_val = round(len(records)*0.1)
    for i, r in enumerate(records):
        r["_split"] = "train" if i < n_train else ("validation" if i < n_train+n_val else "test")
    # assign ids in split order train,val,test then bucket
    order={"train":0,"validation":1,"test":2}
    records.sort(key=lambda r:(order[r["_split"]], r["bucket"], r["scenario"]))
    for i,r in enumerate(records,1): r["id"]=f"tl-{i:06d}"
    splits={"train":[],"validation":[],"test":[]}
    for r in records: splits[r.pop("_split")].append(r)
    # strip internal bucket from final? keep as scenario grouping field outside conversation (extra top-level allowed? keep "bucket" removed -> fold into quality)
    for r in records:
        b=r.pop("bucket"); r["quality"]["bucket"]=b
    def dump(name, rows):
        with open(OUT/name,"w",encoding="utf-8") as fh:
            for r in rows: fh.write(json.dumps(r,ensure_ascii=False)+"\n")
    dump("tradeloom_sft.jsonl", records); dump("tradeloom_train.jsonl", splits["train"]); dump("tradeloom_validation.jsonl", splits["validation"]); dump("tradeloom_test.jsonl", splits["test"])
    summary={"total":len(records),"train":len(splits["train"]),"validation":len(splits["validation"]),"test":len(splits["test"]),
             "failures":failures[:50],"failure_count":len(failures)}
    (OUT/"build_summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8")
    print(json.dumps(summary,indent=2)[:4000])

if __name__=="__main__":
    main()
