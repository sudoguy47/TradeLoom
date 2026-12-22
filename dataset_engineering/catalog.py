"""Synthetic trade finance scenario catalog, formatting variants, and leakage-free split registries."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Template & Seed Partitions (Strict Split Disjointness)
# ---------------------------------------------------------------------------

SPLIT_TEMPLATES: Dict[str, List[str]] = {
    "pilot": ["T1_SWIFT_CLASSIC", "T2_TABULAR_MODERN", "T3_MULTIPAGE_PORTAL", "T4_OCR_NOISY_SCAN"],
    "train": ["T1_SWIFT_CLASSIC", "T2_TABULAR_MODERN", "T3_MULTIPAGE_PORTAL", "T4_OCR_NOISY_SCAN", "T5_EUROPEAN_STYLE", "T6_COMPACT_DENSE"],
    "validation": ["T7_SOUTH_ASIAN_EXPORT", "T8_BILINGUAL_FREIGHT_STYLE"],
    "test": ["T9_MULTIPAGE_OCR_DEGRADED", "T10_CORPORATE_BANK_FORM"],
}

SPLIT_SEED_RANGES: Dict[str, Tuple[int, int]] = {
    "pilot": (10000, 19999),
    "train": (20000, 59999),
    "validation": (60000, 79999),
    "test": (80000, 99999),
}

SCENARIO_FAMILIES = [
    "consistent_presentation",
    "incorrect_invoice_amount",
    "incorrect_quantity",
    "goods_description_mismatch",
    "shipment_date_mismatch",
    "expired_lc",
    "missing_required_document",
    "port_mismatch",
    "currency_mismatch",
    "party_mismatch",
    "insurance_discrepancy",
    "packing_weight_discrepancy",
    "ambiguous_ocr_values",
    "missing_unreadable_fields",
    "multiple_interacting_discrepancies",
]


# ---------------------------------------------------------------------------
# Realistic Trade Corridors, Parties, Banks, Commodities
# ---------------------------------------------------------------------------

EXPORTERS = [
    ("DHAKA APPAREL EXPORTS LTD", "PLOT 42, EPZ SAVAR, DHAKA-1349, BANGLADESH", "BANGLADESH", "CHITTAGONG, BANGLADESH"),
    ("BENGAL KNITWEAR MILLS PLC", "28 CDA AVENUE, NASIRABAD, CHITTAGONG, BANGLADESH", "BANGLADESH", "CHITTAGONG, BANGLADESH"),
    ("MUMBAI PRECISION TEXTILES PVT LTD", "MIDC INDUSTRIAL AREA, ANDHERI EAST, MUMBAI 400093, INDIA", "INDIA", "NHAVA SHEVA, INDIA"),
    ("VIETNAM PACIFIC GARMENTS JSC", "LOT B4, TAN THUAN EPZ, HO CHI MINH CITY, VIETNAM", "VIETNAM", "CAT LAI, HO CHI MINH, VIETNAM"),
    ("NINGBO EASTERN INDUSTRIAL CO., LTD.", "88 JIANGNAN ROAD, BEILUN, NINGBO, ZHEJIANG, CHINA", "CHINA", "NINGBO, CHINA"),
    ("ANATOLIA HOME TEXTILES A.S.", "ORGANIZE SANAYI BOLGESI 4. CAD, BURSA, TURKEY", "TURKEY", "GEMLIK, TURKEY"),
    ("BANGKOK AGRO COMMODITIES CO., LTD.", "112 SATHORN TAI RD, BANGRAK, BANGKOK 10500, THAILAND", "THAILAND", "LAEM CHABANG, THAILAND"),
    ("LAHORE LEATHER & CANVAS WORKS LTD", "19 KOT LAKHPAT INDUSTRIAL ESTATE, LAHORE, PAKISTAN", "PAKISTAN", "PORT QASIM, KARACHI, PAKISTAN"),
]

IMPORTERS = [
    ("NORDIC RETAIL GMBH", "AM SANDTORKAI 54, 20457 HAMBURG, GERMANY", "GERMANY", "HAMBURG, GERMANY"),
    ("EUROLINE TRADING B.V.", "MAASVLAKTE WEG 102, 3011 ROTTERDAM, NETHERLANDS", "NETHERLANDS", "ROTTERDAM, NETHERLANDS"),
    ("ATLANTIC MERCHANDISE INC.", "450 LEXINGTON AVE, SUITE 1800, NEW YORK, NY 10017, USA", "USA", "NEWARK, NJ, USA"),
    ("THAMES VALLEY IMPORTS PLC", "22 BISHOPSGATE, LONDON EC2N 4BQ, UNITED KINGDOM", "UNITED KINGDOM", "FELIXSTOWE, UK"),
    ("GULF HORIZON DISTRIBUTION LLC", "JEBEL ALI FREE ZONE, PLOT S402, DUBAI, UAE", "UAE", "JEBEL ALI, DUBAI, UAE"),
    ("PACIFIC RIM SUPPLY PTE. LTD.", "10 MARINA BOULEVARD, TOWER 2, SINGAPORE 018983", "SINGAPORE", "SINGAPORE"),
]

ISSUING_BANKS = [
    "STANDARD CHARTERED BANK, LONDON",
    "DEUTSCHE BANK AG, HAMBURG",
    "ING BANK N.V., AMSTERDAM",
    "CITIBANK N.A., NEW YORK",
    "EMIRATES NBD BANK PJSC, DUBAI",
    "DBS BANK LTD, SINGAPORE",
]

ADVISING_BANKS = [
    "EASTERN BANK PLC, DHAKA",
    "BRAC BANK PLC, DHAKA",
    "HDFC BANK LTD, MUMBAI",
    "VIETCOMBANK, HO CHI MINH CITY",
    "BANK OF CHINA, NINGBO BRANCH",
    "TURKIYE GARANTI BANKASI A.S., ISTANBUL",
]

CARRIERS = [
    "MAERSK LINE A/S",
    "MSC MEDITERRANEAN SHIPPING COMPANY",
    "CMA CGM S.A.",
    "HAPAG-LLOYD AG",
    "OCEAN NETWORK EXPRESS (ONE)",
    "COSCO SHIPPING LINES",
]

INSURERS = [
    "ALLIANZ GLOBAL CORPORATE & SPECIALTY SE",
    "ZURICH INSURANCE PLC",
    "CHUBB EUROPEAN GROUP SE",
    "TOKIO MARINE & NICHIDO FIRE INSURANCE CO., LTD.",
    "SADHARAN BIMA CORPORATION",
]

INSPECTION_AGENCIES = [
    ("SGS BANGLADESH LTD", "R. AHMED"),
    ("BUREAU VERITAS CONSUMER PRODUCTS SERVICES", "M. KARIM"),
    ("INTERTEK TESTING SERVICES", "L. CHEN"),
    ("TUV RHEINLAND", "H. YILMAZ"),
    ("COTECNA INSPECTION S.A.", "S. PATEL"),
]

CHAMBERS_BY_COUNTRY = {
    "BANGLADESH": "DHAKA CHAMBER OF COMMERCE & INDUSTRY",
    "INDIA": "BOMBAY CHAMBER OF COMMERCE AND INDUSTRY",
    "VIETNAM": "VIETNAM CHAMBER OF COMMERCE AND INDUSTRY (VCCI)",
    "CHINA": "CHINA COUNCIL FOR THE PROMOTION OF INTERNATIONAL TRADE (CCPIT)",
    "TURKEY": "BURSA CHAMBER OF COMMERCE AND INDUSTRY",
    "THAILAND": "THAI CHAMBER OF COMMERCE",
    "PAKISTAN": "LAHORE CHAMBER OF COMMERCE & INDUSTRY",
}

COMMODITIES = [
    ("100% COTTON MENS CREWNECK T-SHIRTS, STYLE CT-204", "6109.10", "PCS", Decimal("6.50"), 20, Decimal("0.52"), Decimal("0.49")),
    ("MENS WOVEN DENIM TROUSERS, 12 OZ INDIGO", "6203.42", "PCS", Decimal("14.80"), 12, Decimal("0.78"), Decimal("0.72")),
    ("100% ORGANIC COTTON BED SHEET SETS, QUEEN SIZE", "6302.31", "SETS", Decimal("22.50"), 10, Decimal("1.45"), Decimal("1.35")),
    ("THAI WHITE BROKEN RICE 5% MAX BROKEN IN 50KG PP BAGS", "1006.40", "MT", Decimal("540.00"), 1, Decimal("1004.00"), Decimal("1000.00")),
    ("STAINLESS STEEL INDUSTRIAL FLANGES GRADE 316L", "7307.21", "PCS", Decimal("18.40"), 25, Decimal("1.95"), Decimal("1.82")),
    ("SYNTHETIC KNITTED SPORTS HOODIES, FLEECE LINED", "6110.30", "PCS", Decimal("11.20"), 15, Decimal("0.68"), Decimal("0.63")),
    ("USED RECONDITIONED HYDRAULIC VALVES MODEL HV-88", "8481.20", "UNITS", Decimal("145.00"), 4, Decimal("6.20"), Decimal("5.80")),
]

CURRENCIES = ["USD", "EUR", "GBP", "SGD"]
INCOTERMS_LIST = ["CIF", "FOB", "CFR", "CIP"]
VESSELS = [
    "MSC ISKENDERUN", "MAERSK RUBICON", "CMA CGM MARCO POLO",
    "HAPAG BERLIN EXPRESS", "ONE APUS", "COSCO SHIPPING UNIVERSE",
]


# ---------------------------------------------------------------------------
# Formatting & OCR Perturbation Helpers
# ---------------------------------------------------------------------------

def format_date_variant(d: date, style: str) -> str:
    if style == "iso":
        return d.isoformat()
    if style == "swift":
        return d.strftime("%y%m%d")
    if style == "dmy_slash":
        return d.strftime("%d/%m/%Y")
    if style == "dmy_dash":
        return d.strftime("%d-%m-%Y")
    if style == "narrative_dmy":
        return d.strftime("%d %B %Y")
    if style == "narrative_mdy":
        return d.strftime("%B %d, %Y")
    if style == "short_mon":
        return d.strftime("%d-%b-%Y").upper()
    return d.isoformat()


def format_amount_variant(val: Decimal, style: str) -> str:
    q = val.quantize(Decimal("0.01"))
    if style == "us":
        return f"{q:,.2f}"
    if style == "eu":
        s = f"{q:,.2f}"
        return s.replace(",", "X").replace(".", ",").replace("X", ".")
    if style == "swift":
        return f"{q:.2f}".replace(".", ",")
    if style == "south_asian":
        whole, frac = f"{q:.2f}".split(".")
        if len(whole) <= 3:
            return f"{whole}.{frac}"
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        return f"{','.join(reversed(groups))},{last3}.{frac}"
    return f"{q:,.2f}"


def format_currency_prefix(curr: str, style: str) -> str:
    if style == "symbol" and curr == "USD":
        return "$"
    if style == "us_dollar" and curr == "USD":
        return "US$ "
    if style == "symbol" and curr == "EUR":
        return "€"
    if style == "symbol" and curr == "GBP":
        return "£"
    if style == "plain":
        return f"{curr} "
    return f"{curr} "


def inject_ocr_noise(text: str, rng: random.Random, severity: str = "mild") -> str:
    """Apply realistic OCR homoglyph/spacing noise while keeping text recognizable."""
    homoglyphs = [("O", "0"), ("I", "l"), ("S", "5"), ("B", "8")]
    lines = text.splitlines()
    out = []
    prob = 0.08 if severity == "mild" else 0.22
    for ln in lines:
        if not ln.strip():
            out.append(ln)
            continue
        if severity == "mild":
            # Perturb only words >= 7 chars containing letters so short ISO/unit codes remain intact
            words = ln.split(" ")
            new_words = []
            for w in words:
                if len(w) >= 7 and any(ch.isalpha() for ch in w) and not any(ch.isdigit() for ch in w):
                    chars = list(w)
                    for i, ch in enumerate(chars):
                        if rng.random() < prob:
                            for src, dst in homoglyphs:
                                if ch == src:
                                    chars[i] = dst
                                    break
                    new_words.append("".join(chars))
                else:
                    new_words.append(w)
            new_ln = " ".join(new_words)
        else:
            chars = list(ln)
            for i, ch in enumerate(chars):
                if rng.random() < prob:
                    for src, dst in homoglyphs:
                        if ch == src:
                            chars[i] = dst
                            break
            new_ln = "".join(chars)
            if rng.random() < 0.12 and len(new_ln) > 24:
                cut = len(new_ln) // 2
                new_ln = new_ln[:cut] + "\n  " + new_ln[cut:].lstrip()
        out.append(new_ln)
    return "\n".join(out)


@dataclass
class PresentationScenario:
    scenario_id: str
    scenario_family: str
    template_id: str
    split: str
    seed: int
    lc_number: str
    currency: str
    lc_amount: Decimal
    tolerance_str: str
    tolerance_pct: Decimal
    unit_price: Decimal
    quantity: Decimal
    unit: str
    goods_description: str
    hs_code: str
    incoterm: str
    issue_date: date
    latest_shipment_date: date
    expiry_date: date
    expiry_place: str
    applicant: str
    applicant_addr: str
    beneficiary: str
    beneficiary_addr: str
    issuing_bank: str
    advising_bank: str
    port_of_loading: str
    port_of_discharge: str
    country_of_origin: str
    country_of_destination: str
    carrier: str
    vessel: str
    voyage_number: str
    bl_number: str
    bl_onboard_date: date
    clean_on_board_status: str
    is_clean_on_board: bool
    bl_clauses: List[str]
    invoice_number: str
    invoice_date: date
    invoice_exporter: str
    invoice_buyer: str
    invoice_currency: str
    invoice_quantity: Decimal
    invoice_unit_price: Decimal
    invoice_total_amount: Decimal
    invoice_goods_description: str
    invoice_country_of_origin: str
    po_reference: str
    pl_number: str
    pl_date: date
    pl_quantity: Decimal
    pl_cartons: int
    pl_gross_weight: Decimal
    pl_net_weight: Decimal
    pl_measurement: str
    pl_goods_description: str
    marks_and_numbers: str
    coo_number: str
    coo_date: date
    coo_country_of_origin: str
    coo_issuing_authority: str
    ins_policy_number: str
    ins_company: str
    ins_currency: str
    ins_amount: Decimal
    ins_coverage_pct: Decimal
    ins_coverage_type: str
    ins_effective_date: date
    ins_issue_date: date
    ins_claims_place: str
    insp_cert_number: str
    insp_agency: str
    insp_inspector: str
    insp_date: date
    insp_conformity: str
    insp_is_approved: bool
    partial_shipments: str = "NOT ALLOWED"
    transhipment: str = "ALLOWED"
    freight_terms: str = "FREIGHT PREPAID"
    number_of_originals: str = "3/3"
    missing_docs: List[str] = field(default_factory=list)
    injected_notes: Dict[str, Any] = field(default_factory=dict)


def generate_scenario(
    *,
    scenario_id: str,
    scenario_family: str,
    template_id: str,
    split: str,
    seed: int,
) -> PresentationScenario:
    rng = random.Random(seed)
    exp_name, exp_addr, origin_country, pol = rng.choice(EXPORTERS)
    imp_name, imp_addr, dest_country, pod = rng.choice(IMPORTERS)
    iss_bank = rng.choice(ISSUING_BANKS)
    adv_bank = rng.choice(ADVISING_BANKS)
    carrier = rng.choice(CARRIERS)
    vessel = rng.choice(VESSELS)
    voyage = f"{rng.randint(10, 99)}{rng.choice(['E', 'W', 'N', 'S'])}{rng.randint(1, 9)}"
    insurer = rng.choice(INSURERS)
    insp_agency, insp_inspector = rng.choice(INSPECTION_AGENCIES)
    chamber = CHAMBERS_BY_COUNTRY.get(origin_country, f"{origin_country} CHAMBER OF COMMERCE")

    goods_desc, hs_code, unit, base_price, pcs_per_ctn, gw_per_unit, nw_per_unit = rng.choice(COMMODITIES)
    currency = rng.choice(CURRENCIES)
    incoterm = rng.choice(INCOTERMS_LIST)

    qty_mult = rng.choice([500, 1000, 2500, 5000, 10000, 12000]) if unit != "MT" else rng.choice([50, 100, 200, 500])
    quantity = Decimal(str(qty_mult))
    unit_price = base_price
    base_total = (quantity * unit_price).quantize(Decimal("0.01"))

    tol_pct = rng.choice([Decimal("0"), Decimal("5"), Decimal("10")])
    tol_str = "00/00" if tol_pct == 0 else f"+/- {int(tol_pct)}%"
    lc_amount = base_total

    issue_dt = date(2026, rng.randint(1, 9), rng.randint(1, 25))
    latest_ship_dt = issue_dt + timedelta(days=rng.randint(45, 70))
    expiry_dt = latest_ship_dt + timedelta(days=21)

    inv_dt = latest_ship_dt - timedelta(days=rng.randint(10, 20))
    bl_ob_dt = latest_ship_dt - timedelta(days=rng.randint(3, 12))
    pl_dt = inv_dt
    coo_dt = inv_dt + timedelta(days=1)
    ins_eff_dt = bl_ob_dt - timedelta(days=1)
    ins_iss_dt = ins_eff_dt
    insp_dt = inv_dt - timedelta(days=1)

    cartons = max(1, int(quantity // Decimal(str(pcs_per_ctn))))
    net_wt = (quantity * nw_per_unit).quantize(Decimal("0.01"))
    gross_wt = (quantity * gw_per_unit).quantize(Decimal("0.01"))
    cbm = (Decimal(cartons) * Decimal("0.042")).quantize(Decimal("0.01"))

    lc_no = f"LC-{issue_dt.year}-{rng.randint(10000, 99999)}"
    inv_no = f"INV-{issue_dt.year}-{rng.randint(1000, 9999)}"
    pl_no = f"PL-{issue_dt.year}-{rng.randint(1000, 9999)}"
    bl_no = f"{carrier[:4].strip().upper()}-{rng.randint(1000000, 9999999)}"
    po_no = f"PO-{rng.randint(10000, 99999)}"
    coo_no = f"COO-{origin_country[:2].upper()}-{rng.randint(10000, 99999)}"
    pol_no = f"MAR-{issue_dt.year}-{rng.randint(10000, 99999)}"
    insp_no = f"{insp_agency.split()[0].upper()}-INS-{rng.randint(10000, 99999)}"
    marks = f"{exp_name.split()[0]} / {po_no} / {pod.split(',')[0]} / CTN 1-{cartons}"

    sc = PresentationScenario(
        scenario_id=scenario_id,
        scenario_family=scenario_family,
        template_id=template_id,
        split=split,
        seed=seed,
        lc_number=lc_no,
        currency=currency,
        lc_amount=lc_amount,
        tolerance_str=tol_str,
        tolerance_pct=tol_pct,
        unit_price=unit_price,
        quantity=quantity,
        unit=unit,
        goods_description=goods_desc,
        hs_code=hs_code,
        incoterm=incoterm,
        issue_date=issue_dt,
        latest_shipment_date=latest_ship_dt,
        expiry_date=expiry_dt,
        expiry_place=adv_bank.split(",")[-1].strip(),
        applicant=imp_name,
        applicant_addr=imp_addr,
        beneficiary=exp_name,
        beneficiary_addr=exp_addr,
        issuing_bank=iss_bank,
        advising_bank=adv_bank,
        port_of_loading=pol,
        port_of_discharge=pod,
        country_of_origin=origin_country,
        country_of_destination=dest_country,
        carrier=carrier,
        vessel=vessel,
        voyage_number=voyage,
        bl_number=bl_no,
        bl_onboard_date=bl_ob_dt,
        clean_on_board_status="CLEAN",
        is_clean_on_board=True,
        bl_clauses=[],
        invoice_number=inv_no,
        invoice_date=inv_dt,
        invoice_exporter=exp_name,
        invoice_buyer=imp_name,
        invoice_currency=currency,
        invoice_quantity=quantity,
        invoice_unit_price=unit_price,
        invoice_total_amount=base_total,
        invoice_goods_description=goods_desc,
        invoice_country_of_origin=origin_country,
        po_reference=po_no,
        pl_number=pl_no,
        pl_date=pl_dt,
        pl_quantity=quantity,
        pl_cartons=cartons,
        pl_gross_weight=gross_wt,
        pl_net_weight=net_wt,
        pl_measurement=f"{cbm} CBM",
        pl_goods_description=goods_desc,
        marks_and_numbers=marks,
        coo_number=coo_no,
        coo_date=coo_dt,
        coo_country_of_origin=origin_country,
        coo_issuing_authority=chamber,
        ins_policy_number=pol_no,
        ins_company=insurer,
        ins_currency=currency,
        ins_amount=(base_total * Decimal("1.10")).quantize(Decimal("0.01")),
        ins_coverage_pct=Decimal("110"),
        ins_coverage_type="Institute Cargo Clauses (A), War and Strikes Clauses",
        ins_effective_date=ins_eff_dt,
        ins_issue_date=ins_iss_dt,
        ins_claims_place=pod,
        insp_cert_number=insp_no,
        insp_agency=insp_agency,
        insp_inspector=insp_inspector,
        insp_date=insp_dt,
        insp_conformity="SATISFACTORY — GOODS CONFORM TO LC AND ORDER SPECIFICATIONS",
        insp_is_approved=True,
    )

    # Apply scenario-family mutations deterministically
    if scenario_family == "incorrect_invoice_amount":
        over_factor = Decimal("1.14") if tol_pct <= Decimal("5") else Decimal("1.18")
        sc.invoice_total_amount = (sc.lc_amount * over_factor).quantize(Decimal("0.01"))
        sc.invoice_unit_price = (sc.invoice_total_amount / sc.invoice_quantity).quantize(Decimal("0.01"))
    elif scenario_family == "incorrect_quantity":
        sc.invoice_quantity = (sc.quantity * Decimal("1.12")).quantize(Decimal("1"))
        sc.invoice_total_amount = (sc.invoice_quantity * sc.invoice_unit_price).quantize(Decimal("0.01"))
    elif scenario_family == "goods_description_mismatch":
        sc.invoice_goods_description = "MENS POLYESTER SPORTS JACKETS WITH ZIPPER"
        sc.pl_goods_description = "MENS POLYESTER SPORTS JACKETS"
    elif scenario_family == "shipment_date_mismatch":
        sc.bl_onboard_date = sc.latest_shipment_date + timedelta(days=rng.randint(3, 10))
    elif scenario_family == "expired_lc":
        sc.expiry_date = sc.latest_shipment_date - timedelta(days=5)
        sc.invoice_date = sc.expiry_date + timedelta(days=4)
    elif scenario_family == "missing_required_document":
        sc.missing_docs = [rng.choice(["inspection_certificate", "insurance_certificate", "certificate_of_origin"])]
    elif scenario_family == "port_mismatch":
        alt_ports = [p for _, _, _, p in EXPORTERS if p != sc.port_of_loading]
        sc.injected_notes["bl_port_of_loading_override"] = rng.choice(alt_ports)
    elif scenario_family == "currency_mismatch":
        other_currs = [c for c in CURRENCIES if c != sc.currency]
        sc.invoice_currency = rng.choice(other_currs)
    elif scenario_family == "party_mismatch":
        other_exps = [n for n, _, _, _ in EXPORTERS if n != sc.beneficiary]
        sc.invoice_exporter = rng.choice(other_exps)
    elif scenario_family == "insurance_discrepancy":
        if rng.random() < 0.5:
            sc.ins_amount = (sc.invoice_total_amount * Decimal("0.95")).quantize(Decimal("0.01"))
            sc.ins_coverage_pct = Decimal("95")
        else:
            sc.ins_effective_date = sc.bl_onboard_date + timedelta(days=3)
    elif scenario_family == "packing_weight_discrepancy":
        sc.pl_net_weight = (sc.pl_gross_weight + Decimal("320.00")).quantize(Decimal("0.01"))
    elif scenario_family == "multiple_interacting_discrepancies":
        sc.bl_onboard_date = sc.latest_shipment_date + timedelta(days=4)
        sc.clean_on_board_status = "CLAUSED"
        sc.is_clean_on_board = False
        sc.bl_clauses = ["18 cartons wet damaged and crushed at port"]
        sc.invoice_total_amount = (sc.lc_amount * Decimal("1.15")).quantize(Decimal("0.01"))

    return sc
