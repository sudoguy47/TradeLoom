"""TradeLoom UCP-600 — Native Windows Desktop Application.

A 100% offline-capable, standalone Windows desktop application for trade finance
document examination under ICC Uniform Customs and Practice for Documentary Credits (UCP 600)
and International Standard Banking Practice (ISBP 821).

Design Physics: Linear Precision (Obsidian Dark, Tabular Numbers, Semantic Accents).
"""

from __future__ import annotations

import datetime
from decimal import Decimal
import io
import json
import os
from pathlib import Path
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from typing import Any, Dict, List, Optional, Union

# Ensure project root and backend are in sys.path (supports both source and PyInstaller frozen binary)
if getattr(sys, "frozen", False):
    bundle_dir = Path(getattr(sys, "_MEIPASS", sys.executable)).resolve()
    for p in [bundle_dir, bundle_dir / "backend"]:
        if p.exists() and str(p) not in sys.path:
            sys.path.insert(0, str(p))
else:
    SCRIPT_DIR = Path(__file__).resolve().parent
    PROJECT_ROOT = SCRIPT_DIR.parent
    BACKEND_DIR = PROJECT_ROOT / "backend"
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(1, str(PROJECT_ROOT))

import fitz
from app.services.extraction import (
    PageText,
    classify_document,
    heuristic_extract,
    llm_extract,
    merge_extractions,
    DOCUMENT_TYPES,
)
from app.services.comparison import (
    ComparisonContext,
    FieldMeta,
    iter_checks,
    run_comparisons,
    RESULT_PASS,
    RESULT_DISCREPANCY,
    RESULT_REVIEW,
    RESULT_NA,
    RESULT_INSUFFICIENT,
)
from app.services.demo_docs import (
    make_lc_pdf,
    make_invoice_pdf,
    make_packing_list_pdf,
    make_bol_pdf,
)
from app.services.reports import build_report_data, generate_pdf
from app.models import (
    Base,
    Audit,
    Document,
    ExtractedField,
    Organization,
    User,
    ComparisonResult,
    Finding,
    RuleEvaluation,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# ==============================================================================
# LINEAR PRECISION DESIGN CONTRACT TOKENS
# ==============================================================================
COLOR_BG = "#08090a"
COLOR_SURFACE = "#0f1011"
COLOR_SURFACE_ELEVATED = "#161719"
COLOR_BORDER = "#24262b"
COLOR_TEXT = "#f7f8f8"
COLOR_TEXT_MUTED = "#9297a1"
COLOR_ACCENT = "#5e6ad2"
COLOR_ACCENT_HOVER = "#4f5bc4"
COLOR_SUCCESS = "#4cb782"
COLOR_WARNING = "#d7a642"
COLOR_DANGER = "#eb5757"
COLOR_INFO = "#70a5eb"

FONT_FAMILY = "Segoe UI"
FONT_MONO = "Consolas"


def extract_pages_any(source: Union[str, bytes]) -> list[PageText]:
    """Extract PageText objects from either a file path or in-memory PDF bytes."""
    pages: list[PageText] = []
    doc = None
    try:
        if isinstance(source, (bytes, bytearray)):
            doc = fitz.open(stream=source, filetype="pdf")
        else:
            doc = fitz.open(source)
        for i, page in enumerate(doc):
            pages.append(PageText(page=i + 1, text=page.get_text("text")))
    finally:
        if doc is not None:
            try:
                doc.close()
            except Exception:
                pass
    return pages


class DocumentSlot:
    """Represents a loaded or pending document file in the desktop UI."""

    def __init__(self, doc_type: str, label: str):
        self.doc_type = doc_type
        self.label = label
        self.file_path: Optional[str] = None
        self.file_name: Optional[str] = None
        self.file_bytes: Optional[bytes] = None
        self.pages: list[PageText] = []
        self.extractions: list[dict] = []

    def is_loaded(self) -> bool:
        return bool(self.pages and len(self.pages) > 0)

    def clear(self) -> None:
        self.file_path = None
        self.file_name = None
        self.file_bytes = None
        self.pages = []
        self.extractions = []


class TradeLoomApp(tk.Tk):
    """Main TradeLoom Native Desktop Application Window."""

    def __init__(self) -> None:
        super().__init__()
        self.title("TradeLoom UCP-600 — Trade Finance Document Examination")
        self.geometry("1380x880")
        self.minsize(1080, 720)
        self.configure(bg=COLOR_BG)

        # In-memory SQLite Database for offline comparisons & reports
        self.engine = create_engine("sqlite:///:memory:", echo=False)
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(bind=self.engine)

        # Pre-seed persistent local org and user
        self._init_db_seeds()

        # Document slots
        self.slots: dict[str, DocumentSlot] = {
            "letter_of_credit": DocumentSlot("letter_of_credit", "Letter of Credit (LC / MT700)"),
            "commercial_invoice": DocumentSlot("commercial_invoice", "Commercial Invoice"),
            "packing_list": DocumentSlot("packing_list", "Packing List"),
        }

        # Examination results state
        self.last_results: list[dict] = []
        self.last_audit_id: Optional[str] = None
        self.last_pdf_bytes: Optional[bytes] = None

        self._init_styles()
        self._build_ui()

    def _init_db_seeds(self) -> None:
        """Seed default local organization and compliance officer."""
        db = self.SessionLocal()
        try:
            if not db.query(Organization).filter(Organization.id == "org-desktop").first():
                org = Organization(
                    id="org-desktop",
                    name="TradeLoom Banking Operations",
                    slug="tradeloom-ops",
                    retention_days=365,
                )
                user = User(
                    id="usr-desktop",
                    email="officer@tradeloom.local",
                    full_name="Senior Trade Examiner",
                    password_hash="local-mode",
                    is_active=True,
                )
                db.add_all([org, user])
                db.commit()
        finally:
            db.close()

    def _init_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")

        # Configure generic TTK styles
        style.configure(".", background=COLOR_BG, foreground=COLOR_TEXT, font=(FONT_FAMILY, 9))
        style.configure("TFrame", background=COLOR_BG)
        style.configure("Card.TFrame", background=COLOR_SURFACE, relief="flat")
        style.configure("Elevated.TFrame", background=COLOR_SURFACE_ELEVATED)

        # Labels
        style.configure("TLabel", background=COLOR_BG, foreground=COLOR_TEXT, font=(FONT_FAMILY, 9))
        style.configure("Card.TLabel", background=COLOR_SURFACE, foreground=COLOR_TEXT, font=(FONT_FAMILY, 9))
        style.configure("Muted.TLabel", background=COLOR_SURFACE, foreground=COLOR_TEXT_MUTED, font=(FONT_FAMILY, 8))
        style.configure("Header.TLabel", background=COLOR_BG, foreground=COLOR_TEXT, font=(FONT_FAMILY, 14, "bold"))
        style.configure("SubHeader.TLabel", background=COLOR_BG, foreground=COLOR_TEXT_MUTED, font=(FONT_FAMILY, 9))

        # Buttons
        style.configure(
            "Primary.TButton",
            background=COLOR_ACCENT,
            foreground="#ffffff",
            font=(FONT_FAMILY, 10, "bold"),
            borderwidth=0,
            padding=(16, 8),
        )
        style.map("Primary.TButton", background=[("active", COLOR_ACCENT_HOVER), ("disabled", "#2a2d34")])

        style.configure(
            "Secondary.TButton",
            background=COLOR_SURFACE_ELEVATED,
            foreground=COLOR_TEXT,
            font=(FONT_FAMILY, 9),
            borderwidth=1,
            padding=(10, 5),
        )
        style.map("Secondary.TButton", background=[("active", "#22252a")])

        # Notebook (Tabs)
        style.configure(
            "TNotebook",
            background=COLOR_BG,
            borderwidth=0,
            tabmargins=[0, 0, 0, 0],
        )
        style.configure(
            "TNotebook.Tab",
            background=COLOR_SURFACE,
            foreground=COLOR_TEXT_MUTED,
            font=(FONT_FAMILY, 9, "bold"),
            padding=(16, 8),
            borderwidth=0,
        )
        style.map(
            "TNotebook.Tab",
            background=[("selected", COLOR_SURFACE_ELEVATED)],
            foreground=[("selected", COLOR_TEXT)],
        )

        # Treeview (Results table)
        style.configure(
            "Treeview",
            background=COLOR_SURFACE,
            fieldbackground=COLOR_SURFACE,
            foreground=COLOR_TEXT,
            rowheight=30,
            font=(FONT_FAMILY, 9),
            borderwidth=0,
        )
        style.map("Treeview", background=[("selected", "#222634")], foreground=[("selected", "#ffffff")])
        style.configure(
            "Treeview.Heading",
            background=COLOR_SURFACE_ELEVATED,
            foreground=COLOR_TEXT_MUTED,
            font=(FONT_FAMILY, 9, "bold"),
            relief="flat",
            padding=(6, 6),
        )

    def _build_ui(self) -> None:
        root_box = tk.Frame(self, bg=COLOR_BG, padx=20, pady=16)
        root_box.pack(fill=tk.BOTH, expand=True)

        # 1. Top Header Bar
        header = tk.Frame(root_box, bg=COLOR_BG)
        header.pack(fill=tk.X, pady=(0, 16))

        title_box = tk.Frame(header, bg=COLOR_BG)
        title_box.pack(side=tk.LEFT)

        brand_lbl = tk.Label(
            title_box,
            text="TradeLoom UCP-600",
            font=(FONT_FAMILY, 16, "bold"),
            fg=COLOR_TEXT,
            bg=COLOR_BG,
        )
        brand_lbl.pack(anchor="w")

        sub_lbl = tk.Label(
            title_box,
            text="Autonomous Trade Finance Document Examination • 100% Offline Deterministic Engine",
            font=(FONT_FAMILY, 9),
            fg=COLOR_TEXT_MUTED,
            bg=COLOR_BG,
        )
        sub_lbl.pack(anchor="w")

        btn_box = tk.Frame(header, bg=COLOR_BG)
        btn_box.pack(side=tk.RIGHT)

        demo_btn = ttk.Button(
            btn_box,
            text="⚡ Load Demo Set",
            style="Secondary.TButton",
            command=self._load_demo_documents,
        )
        demo_btn.pack(side=tk.LEFT, padx=6)

        ai_btn = ttk.Button(
            btn_box,
            text="⚙ AI Settings",
            style="Secondary.TButton",
            command=self._open_ai_settings_dialog,
        )
        ai_btn.pack(side=tk.LEFT, padx=6)

        reset_btn = ttk.Button(
            btn_box,
            text="↺ Clear All",
            style="Secondary.TButton",
            command=self._clear_all,
        )
        reset_btn.pack(side=tk.LEFT, padx=6)

        # 2. Document Intake Cards (Grid of 3 cards)
        intake_frame = tk.Frame(root_box, bg=COLOR_BG)
        intake_frame.pack(fill=tk.X, pady=(0, 16))

        self.card_widgets: dict[str, dict] = {}
        for idx, (doc_type, slot) in enumerate(self.slots.items()):
            card = tk.Frame(intake_frame, bg=COLOR_SURFACE, highlightbackground=COLOR_BORDER, highlightthickness=1, padx=14, pady=12)
            card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0 if idx == 0 else 8, 0 if idx == 2 else 8))

            chdr = tk.Frame(card, bg=COLOR_SURFACE)
            chdr.pack(fill=tk.X, pady=(0, 6))

            status_dot = tk.Label(chdr, text="●", fg="#4b505c", bg=COLOR_SURFACE, font=(FONT_FAMILY, 11))
            status_dot.pack(side=tk.LEFT, padx=(0, 6))

            doc_title = tk.Label(chdr, text=slot.label, fg=COLOR_TEXT, bg=COLOR_SURFACE, font=(FONT_FAMILY, 9, "bold"))
            doc_title.pack(side=tk.LEFT)

            file_lbl = tk.Label(card, text="No PDF loaded", fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE, font=(FONT_FAMILY, 8), anchor="w")
            file_lbl.pack(fill=tk.X, pady=(0, 10))

            bbar = tk.Frame(card, bg=COLOR_SURFACE)
            bbar.pack(fill=tk.X)

            browse_btn = ttk.Button(
                bbar,
                text="Browse PDF...",
                style="Secondary.TButton",
                command=lambda dt=doc_type: self._browse_document(dt),
            )
            browse_btn.pack(side=tk.LEFT)

            clear_slot_btn = ttk.Button(
                bbar,
                text="Remove",
                style="Secondary.TButton",
                command=lambda dt=doc_type: self._remove_document(dt),
            )
            clear_slot_btn.pack(side=tk.RIGHT)

            self.card_widgets[doc_type] = {
                "card": card,
                "dot": status_dot,
                "file_lbl": file_lbl,
            }

        # 3. Action / Execution Bar
        act_bar = tk.Frame(root_box, bg=COLOR_SURFACE_ELEVATED, highlightbackground=COLOR_BORDER, highlightthickness=1, padx=16, pady=10)
        act_bar.pack(fill=tk.X, pady=(0, 16))

        self.run_btn = ttk.Button(
            act_bar,
            text="▶  Run UCP 600 Examination",
            style="Primary.TButton",
            command=self._start_audit_thread,
        )
        self.run_btn.pack(side=tk.LEFT)

        self.export_btn = ttk.Button(
            act_bar,
            text="📥  Export Audit Report (PDF)",
            style="Secondary.TButton",
            command=self._export_pdf_report,
            state="disabled",
        )
        self.export_btn.pack(side=tk.LEFT, padx=12)

        self.status_var = tk.StringVar(value="Ready. Load documents above or click 'Load Demo Set' to begin.")
        self.status_lbl = tk.Label(act_bar, textvariable=self.status_var, fg=COLOR_TEXT_MUTED, bg=COLOR_SURFACE_ELEVATED, font=(FONT_FAMILY, 9))
        self.status_lbl.pack(side=tk.LEFT, padx=12)

        # 4. Results Section (Notebook Tabs)
        self.notebook = ttk.Notebook(root_box)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        # Tab 1: Findings & Rules
        self.tab_rules = tk.Frame(self.notebook, bg=COLOR_BG)
        self.notebook.add(self.tab_rules, text="  Rule Evaluations & Discrepancies  ")
        self._build_rules_tab()

        # Tab 2: Extracted Document Fields
        self.tab_fields = tk.Frame(self.notebook, bg=COLOR_BG)
        self.notebook.add(self.tab_fields, text="  Extracted Terms & Normalized Data  ")
        self._build_fields_tab()

        # Tab 3: Execution Log
        self.tab_log = tk.Frame(self.notebook, bg=COLOR_BG)
        self.notebook.add(self.tab_log, text="  Audit Processing Log  ")
        self._build_log_tab()

    def _build_rules_tab(self) -> None:
        metric_bar = tk.Frame(self.tab_rules, bg=COLOR_SURFACE, highlightbackground=COLOR_BORDER, highlightthickness=1, padx=16, pady=8)
        metric_bar.pack(fill=tk.X, pady=(10, 8))

        self.metric_total = tk.Label(metric_bar, text="Total Rules: 0", fg=COLOR_TEXT, bg=COLOR_SURFACE, font=(FONT_FAMILY, 10, "bold"))
        self.metric_total.pack(side=tk.LEFT, padx=12)

        self.metric_pass = tk.Label(metric_bar, text="Pass: 0", fg=COLOR_SUCCESS, bg=COLOR_SURFACE, font=(FONT_FAMILY, 10, "bold"))
        self.metric_pass.pack(side=tk.LEFT, padx=12)

        self.metric_disc = tk.Label(metric_bar, text="Discrepancies: 0", fg=COLOR_DANGER, bg=COLOR_SURFACE, font=(FONT_FAMILY, 10, "bold"))
        self.metric_disc.pack(side=tk.LEFT, padx=12)

        self.metric_review = tk.Label(metric_bar, text="Review Required: 0", fg=COLOR_WARNING, bg=COLOR_SURFACE, font=(FONT_FAMILY, 10, "bold"))
        self.metric_review.pack(side=tk.LEFT, padx=12)

        # Split pane: Table on top, Inspector on bottom
        paned = tk.PanedWindow(self.tab_rules, orient=tk.VERTICAL, bg=COLOR_BORDER, sashwidth=4)
        paned.pack(fill=tk.BOTH, expand=True)

        tree_frame = tk.Frame(paned, bg=COLOR_SURFACE)
        paned.add(tree_frame, minsize=240, height=320)

        cols = ("status", "rule_ref", "category", "field", "diff")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        self.tree.heading("status", text="Outcome")
        self.tree.heading("rule_ref", text="UCP 600 / ISBP Rule Reference")
        self.tree.heading("category", text="Category")
        self.tree.heading("field", text="Checked Aspect")
        self.tree.heading("diff", text="Evaluation Summary")

        self.tree.column("status", width=120, anchor="center")
        self.tree.column("rule_ref", width=250, anchor="w")
        self.tree.column("category", width=110, anchor="center")
        self.tree.column("field", width=150, anchor="w")
        self.tree.column("diff", width=520, anchor="w")

        sb = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)

        self.tree.bind("<<TreeviewSelect>>", self._on_rule_selected)

        # Lower frame: Finding Inspector
        self.detail_frame = tk.Frame(paned, bg=COLOR_SURFACE_ELEVATED, padx=16, pady=12)
        paned.add(self.detail_frame, minsize=180, height=220)

        dhdr = tk.Label(self.detail_frame, text="RULE EXAMINATION INSPECTOR", fg=COLOR_ACCENT, bg=COLOR_SURFACE_ELEVATED, font=(FONT_FAMILY, 9, "bold"))
        dhdr.pack(anchor="w", pady=(0, 6))

        self.detail_txt = tk.Text(
            self.detail_frame,
            bg=COLOR_SURFACE,
            fg=COLOR_TEXT,
            insertbackground=COLOR_TEXT,
            font=(FONT_MONO, 9),
            relief="flat",
            wrap=tk.WORD,
            padx=10,
            pady=8,
        )
        self.detail_txt.pack(fill=tk.BOTH, expand=True)

    def _build_fields_tab(self) -> None:
        f_frame = tk.Frame(self.tab_fields, bg=COLOR_SURFACE, padx=16, pady=12)
        f_frame.pack(fill=tk.BOTH, expand=True, pady=10)

        cols = ("doc", "field", "raw", "norm", "conf")
        self.field_tree = ttk.Treeview(f_frame, columns=cols, show="headings", selectmode="browse")
        self.field_tree.heading("doc", text="Document")
        self.field_tree.heading("field", text="Extracted Field")
        self.field_tree.heading("raw", text="Raw Extracted Value")
        self.field_tree.heading("norm", text="Normalized Representation")
        self.field_tree.heading("conf", text="Confidence")

        self.field_tree.column("doc", width=180, anchor="w")
        self.field_tree.column("field", width=180, anchor="w")
        self.field_tree.column("raw", width=350, anchor="w")
        self.field_tree.column("norm", width=350, anchor="w")
        self.field_tree.column("conf", width=100, anchor="center")

        fsb = ttk.Scrollbar(f_frame, orient=tk.VERTICAL, command=self.field_tree.yview)
        self.field_tree.configure(yscrollcommand=fsb.set)

        self.field_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        fsb.pack(side=tk.RIGHT, fill=tk.Y)

    def _build_log_tab(self) -> None:
        l_frame = tk.Frame(self.tab_log, bg=COLOR_SURFACE, padx=16, pady=12)
        l_frame.pack(fill=tk.BOTH, expand=True, pady=10)

        self.log_txt = tk.Text(
            l_frame,
            bg=COLOR_SURFACE,
            fg=COLOR_TEXT_MUTED,
            font=(FONT_MONO, 9),
            relief="flat",
            wrap=tk.WORD,
            padx=12,
            pady=10,
        )
        lsb = ttk.Scrollbar(l_frame, orient=tk.VERTICAL, command=self.log_txt.yview)
        self.log_txt.configure(yscrollcommand=lsb.set)

        self.log_txt.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        lsb.pack(side=tk.RIGHT, fill=tk.Y)

    def _log(self, msg: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}\n"
        self.log_txt.insert(tk.END, line)
        self.log_txt.see(tk.END)

    def _browse_document(self, doc_type: str) -> None:
        slot = self.slots[doc_type]
        path = filedialog.askopenfilename(
            title=f"Select {slot.label}",
            filetypes=[("PDF Documents", "*.pdf"), ("All Files", "*.*")],
        )
        if not path:
            return

        try:
            with open(path, "rb") as f:
                data = f.read()

            pages = extract_pages_any(data)
            slot.file_path = path
            slot.file_name = Path(path).name
            slot.file_bytes = data
            slot.pages = pages

            # Update UI Card
            w = self.card_widgets[doc_type]
            w["dot"].configure(fg=COLOR_SUCCESS)
            w["file_lbl"].configure(text=f"{slot.file_name} ({len(pages)} page{'s' if len(pages)!=1 else ''})", fg=COLOR_TEXT)

            self._log(f"Loaded {slot.label} from {slot.file_name} ({len(pages)} pages)")
            self.status_var.set(f"Loaded {slot.file_name}.")
        except Exception as e:
            messagebox.showerror("File Error", f"Could not load PDF:\n{e}")

    def _remove_document(self, doc_type: str) -> None:
        slot = self.slots[doc_type]
        slot.clear()
        w = self.card_widgets[doc_type]
        w["dot"].configure(fg="#4b505c")
        w["file_lbl"].configure(text="No PDF loaded", fg=COLOR_TEXT_MUTED)
        self._log(f"Removed document {slot.label}")

    def _clear_all(self) -> None:
        for doc_type in self.slots:
            self._remove_document(doc_type)
        self.tree.delete(*self.tree.get_children())
        self.field_tree.delete(*self.field_tree.get_children())
        self.detail_txt.delete("1.0", tk.END)
        self.metric_total.configure(text="Total Rules: 0")
        self.metric_pass.configure(text="Pass: 0")
        self.metric_disc.configure(text="Discrepancies: 0")
        self.metric_review.configure(text="Review Required: 0")
        self.export_btn.configure(state="disabled")
        self.status_var.set("Ready. Load documents above or click 'Load Demo Set' to begin.")
        self._log("All documents and examination results cleared.")

    def _load_demo_documents(self) -> None:
        self._log("Generating ICC UCP 600 compliant demo document package...")
        try:
            lc_bytes = make_lc_pdf()
            inv_bytes = make_invoice_pdf()
            pl_bytes = make_packing_list_pdf()

            # LC Slot
            lc_slot = self.slots["letter_of_credit"]
            lc_slot.file_bytes = lc_bytes
            lc_slot.file_name = "LC_DEMO_APEX_2026.pdf"
            lc_slot.pages = extract_pages_any(lc_bytes)
            self.card_widgets["letter_of_credit"]["dot"].configure(fg=COLOR_SUCCESS)
            self.card_widgets["letter_of_credit"]["file_lbl"].configure(text="LC_DEMO_APEX_2026.pdf (1 page)", fg=COLOR_TEXT)

            # Invoice Slot
            inv_slot = self.slots["commercial_invoice"]
            inv_slot.file_bytes = inv_bytes
            inv_slot.file_name = "INVOICE_DEMO_INV-9021.pdf"
            inv_slot.pages = extract_pages_any(inv_bytes)
            self.card_widgets["commercial_invoice"]["dot"].configure(fg=COLOR_SUCCESS)
            self.card_widgets["commercial_invoice"]["file_lbl"].configure(text="INVOICE_DEMO_INV-9021.pdf (1 page)", fg=COLOR_TEXT)

            # Packing List Slot
            pl_slot = self.slots["packing_list"]
            pl_slot.file_bytes = pl_bytes
            pl_slot.file_name = "PACKING_LIST_DEMO_PL-9021.pdf"
            pl_slot.pages = extract_pages_any(pl_bytes)
            self.card_widgets["packing_list"]["dot"].configure(fg=COLOR_SUCCESS)
            self.card_widgets["packing_list"]["file_lbl"].configure(text="PACKING_LIST_DEMO_PL-9021.pdf (1 page)", fg=COLOR_TEXT)

            self._log("Demo package loaded successfully! Ready to run UCP 600 examination.")
            self.status_var.set("Demo document set loaded. Click 'Run UCP 600 Examination' below.")
        except Exception as e:
            messagebox.showerror("Demo Generation Error", f"Could not generate demo package:\n{e}")

    def _start_audit_thread(self) -> None:
        if not self.slots["letter_of_credit"].is_loaded():
            messagebox.showwarning("Missing Document", "Please load a Letter of Credit (LC) PDF before examining.")
            return

        self.run_btn.configure(state="disabled")
        self.export_btn.configure(state="disabled")
        self.status_var.set("Processing documents & evaluating UCP 600 rules...")

        t = threading.Thread(target=self._run_audit_pipeline, daemon=True)
        t.start()

    def _run_audit_pipeline(self) -> None:
        db = self.SessionLocal()
        try:
            self._log("--- Starting End-to-End Document Audit Pipeline ---")

            # 1. Initialize Audit Record in SQLite
            audit_id = f"aud-{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}"
            audit = Audit(
                id=audit_id,
                reference=f"AUD-{audit_id[-6:]}",
                status="processing",
                organization_id="org-desktop",
                owner_id="usr-desktop",
            )
            db.add(audit)
            db.commit()

            # 2. Extract Document Fields
            db_docs = []
            extracted_tree_data = []

            for doc_type, slot in self.slots.items():
                if not slot.is_loaded():
                    continue

                self._log(f"Extracting fields for {slot.label} via Deterministic Engine...")
                doc_id = f"doc-{doc_type}-{audit_id[-4:]}"
                pages = slot.pages
                fields = heuristic_extract(doc_type, pages)

                doc_rec = Document(
                    id=doc_id,
                    audit_id=audit_id,
                    document_type=doc_type,
                    original_filename=slot.file_name or f"{doc_type}.pdf",
                    stored_path=slot.file_path or f":memory:{slot.file_name or doc_type}.pdf",
                    version=1,
                    page_count=len(pages),
                    uploaded_by="usr-desktop",
                )
                db.add(doc_rec)
                db.commit()
                db_docs.append(doc_rec)

                # Save ExtractedField rows
                for fld in fields:
                    raw = str(fld.get("raw_value") or "")
                    norm = str(fld.get("normalized_value") or "")
                    conf = float(fld.get("confidence") or 1.0)
                    pg = int(fld.get("page") or 1)
                    ev = str(fld.get("evidence_text") or "")
                    fname = str(fld.get("field") or "")

                    ef = ExtractedField(
                        document_id=doc_id,
                        field=fname,
                        raw_value=raw,
                        normalized_value=norm,
                        confidence=conf,
                        page=pg,
                        evidence_text=ev,
                    )
                    db.add(ef)
                    extracted_tree_data.append((slot.label, fname, raw, norm, f"{int(conf*100)}%"))

                db.commit()
                self._log(f"Extracted {len(fields)} fields from {slot.file_name}")

            # 3. Run Comparisons
            self._log("Running all 16 UCP 600 & ISBP 821 cross-document checks...")
            run_comparisons(db, audit_id)

            evaluations = db.query(RuleEvaluation).filter(RuleEvaluation.audit_id == audit_id).all()
            comparisons = db.query(ComparisonResult).filter(ComparisonResult.audit_id == audit_id).all()
            findings = db.query(Finding).filter(Finding.audit_id == audit_id).all()

            audit.status = "completed"
            db.commit()

            # Compile results for UI
            results_list = []
            p_count = d_count = r_count = 0

            for comp in comparisons:
                status_str = comp.result
                if status_str == RESULT_PASS:
                    p_count += 1
                elif status_str == RESULT_DISCREPANCY:
                    d_count += 1
                elif status_str in (RESULT_REVIEW, RESULT_INSUFFICIENT):
                    r_count += 1

                results_list.append({
                    "id": comp.comparison_id,
                    "status": comp.result,
                    "rule": comp.rule_reference,
                    "category": comp.category,
                    "field": comp.field,
                    "diff": comp.difference,
                    "expected": comp.expected,
                    "actual": comp.actual,
                    "evidence": comp.evidence,
                })

            self._log(f"Examination complete: {p_count} Passed, {d_count} Discrepancies, {r_count} Review Required.")

            # Generate PDF Report bytes for export
            org = db.query(Organization).filter(Organization.id == "org-desktop").first()
            user = db.query(User).filter(User.id == "usr-desktop").first()
            report_data = build_report_data(db, audit, org, user)
            report_pdf = generate_pdf(report_data)

            # Schedule UI Update on Main Thread
            self.after(0, self._update_ui_results, results_list, extracted_tree_data, p_count, d_count, r_count, report_pdf, audit_id)

        except Exception as e:
            err_msg = str(e)
            self._log(f"ERROR during audit: {err_msg}")
            self.after(0, lambda msg=err_msg: messagebox.showerror("Audit Execution Error", f"Audit failed:\n{msg}"))
            self.after(0, lambda: self.run_btn.configure(state="normal"))
            self.after(0, lambda: self.status_var.set("Audit failed. Check log for details."))
        finally:
            db.close()

    def _update_ui_results(
        self,
        results_list: list[dict],
        extracted_tree_data: list[tuple],
        p_count: int,
        d_count: int,
        r_count: int,
        report_pdf: bytes,
        audit_id: str,
    ) -> None:
        self.last_results = results_list
        self.last_pdf_bytes = report_pdf
        self.last_audit_id = audit_id

        # Update Treeview
        self.tree.delete(*self.tree.get_children())
        for r in results_list:
            res_val = r["status"]
            tag = "pass" if res_val == RESULT_PASS else ("disc" if res_val == RESULT_DISCREPANCY else "rev")
            badge = "[PASS]" if res_val == RESULT_PASS else ("[DISCREPANCY]" if res_val == RESULT_DISCREPANCY else "[REVIEW]")

            self.tree.insert(
                "",
                tk.END,
                iid=r["id"],
                values=(badge, r["rule"], r["category"], r["field"], r["diff"]),
                tags=(tag,),
            )

        self.tree.tag_configure("pass", foreground=COLOR_SUCCESS)
        self.tree.tag_configure("disc", foreground=COLOR_DANGER)
        self.tree.tag_configure("rev", foreground=COLOR_WARNING)

        # Update Extracted Fields
        self.field_tree.delete(*self.field_tree.get_children())
        for row in extracted_tree_data:
            self.field_tree.insert("", tk.END, values=row)

        # Update Metrics
        total_evals = len(results_list)
        self.metric_total.configure(text=f"Total Rules: {total_evals}")
        self.metric_pass.configure(text=f"Pass: {p_count}")
        self.metric_disc.configure(text=f"Discrepancies: {d_count}")
        self.metric_review.configure(text=f"Review Required: {r_count}")

        self.run_btn.configure(state="normal")
        self.export_btn.configure(state="normal")
        self.status_var.set(f"Completed audit. {d_count} discrepancies found across {total_evals} rules.")

        # Auto-select first discrepancy or first item in tree
        disc_ids = [r["id"] for r in results_list if r["status"] == RESULT_DISCREPANCY]
        if disc_ids:
            self.tree.selection_set(disc_ids[0])
            self.tree.focus(disc_ids[0])
            self._display_rule_detail(disc_ids[0])
        elif results_list:
            first_id = results_list[0]["id"]
            self.tree.selection_set(first_id)
            self.tree.focus(first_id)
            self._display_rule_detail(first_id)

    def _on_rule_selected(self, event: tk.Event) -> None:
        sel = self.tree.selection()
        if sel:
            self._display_rule_detail(sel[0])

    def _display_rule_detail(self, rule_id: str) -> None:
        item = next((r for r in self.last_results if r["id"] == rule_id), None)
        if not item:
            return

        self.detail_txt.delete("1.0", tk.END)
        status_sym = "✅ PASS" if item["status"] == RESULT_PASS else ("❌ DISCREPANCY" if item["status"] == RESULT_DISCREPANCY else "⚠ REVIEW REQUIRED")

        report = f"""RULE ID:        {item['id']}
OUTCOME:        {status_sym}
CATEGORY:       {item['category'].upper()}
LEGAL ARTICLE:  {item['rule']}

EVALUATION SUMMARY:
{item['diff']}

EXPECTED (LC REQUIREMENT):
{item['expected']}

ACTUAL (PRESENTED DOCUMENTS):
{item['actual']}

EXTRACTED EVIDENCE SNIPPETS:
{json.dumps(item['evidence'], indent=2) if item['evidence'] else 'No direct snippet recorded.'}
"""
        self.detail_txt.insert(tk.END, report)

    def _export_pdf_report(self) -> None:
        if not self.last_pdf_bytes:
            messagebox.showwarning("No Report", "Please run an examination first to generate an audit report.")
            return

        default_name = f"TradeLoom-Audit-Report-{self.last_audit_id or 'Export'}.pdf"
        dest_path = filedialog.asksaveasfilename(
            title="Save TradeLoom Compliance Report",
            defaultextension=".pdf",
            initialfile=default_name,
            filetypes=[("PDF Document", "*.pdf")],
        )
        if not dest_path:
            return

        try:
            with open(dest_path, "wb") as f:
                f.write(self.last_pdf_bytes)
            self._log(f"Audit Report exported successfully to: {dest_path}")
            messagebox.showinfo("Export Successful", f"Report saved successfully:\n{dest_path}")
        except Exception as e:
            messagebox.showerror("Export Error", f"Could not save report:\n{e}")

    def _open_ai_settings_dialog(self) -> None:
        dlg = tk.Toplevel(self)
        dlg.title("AI Configuration — TradeLoom Engine")
        dlg.geometry("540x380")
        dlg.configure(bg=COLOR_SURFACE)
        dlg.transient(self)
        dlg.grab_set()

        pad = tk.Frame(dlg, bg=COLOR_SURFACE, padx=20, pady=16)
        pad.pack(fill=tk.BOTH, expand=True)

        tk.Label(pad, text="AI API & Engine Configuration", font=(FONT_FAMILY, 12, "bold"), fg=COLOR_TEXT, bg=COLOR_SURFACE).pack(anchor="w", pady=(0, 4))
        tk.Label(
            pad,
            text="TradeLoom runs 100% offline by default using its deterministic banking rule engine.\nYou may optionally configure an API key for unstructured multimodal scans.",
            font=(FONT_FAMILY, 8),
            fg=COLOR_TEXT_MUTED,
            bg=COLOR_SURFACE,
            justify=tk.LEFT,
        ).pack(anchor="w", pady=(0, 16))

        # Gemini Key
        tk.Label(pad, text="Google Gemini API Key:", font=(FONT_FAMILY, 9, "bold"), fg=COLOR_TEXT, bg=COLOR_SURFACE).pack(anchor="w")
        gemini_entry = tk.Entry(pad, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT, insertbackground=COLOR_TEXT, relief="flat", font=(FONT_MONO, 9), width=50, show="•")
        gemini_entry.pack(fill=tk.X, pady=(4, 12))
        existing_gemini = os.environ.get("GEMINI_API_KEY", "")
        if existing_gemini:
            gemini_entry.insert(0, existing_gemini)

        # OpenAI Key
        tk.Label(pad, text="OpenAI API Key (Optional):", font=(FONT_FAMILY, 9, "bold"), fg=COLOR_TEXT, bg=COLOR_SURFACE).pack(anchor="w")
        openai_entry = tk.Entry(pad, bg=COLOR_SURFACE_ELEVATED, fg=COLOR_TEXT, insertbackground=COLOR_TEXT, relief="flat", font=(FONT_MONO, 9), width=50, show="•")
        openai_entry.pack(fill=tk.X, pady=(4, 16))
        existing_openai = os.environ.get("OPENAI_API_KEY", "")
        if existing_openai:
            openai_entry.insert(0, existing_openai)

        def save_keys():
            g_val = gemini_entry.get().strip()
            o_val = openai_entry.get().strip()
            if g_val:
                os.environ["GEMINI_API_KEY"] = g_val
            if o_val:
                os.environ["OPENAI_API_KEY"] = o_val
            self._log("AI API keys updated in active session.")
            messagebox.showinfo("Saved", "AI settings saved for this session.")
            dlg.destroy()

        btn_bar = tk.Frame(pad, bg=COLOR_SURFACE)
        btn_bar.pack(fill=tk.X, pady=(10, 0))

        ttk.Button(btn_bar, text="Save Settings", style="Primary.TButton", command=save_keys).pack(side=tk.RIGHT, padx=4)
        ttk.Button(btn_bar, text="Close", style="Secondary.TButton", command=dlg.destroy).pack(side=tk.RIGHT, padx=4)


def main() -> None:
    app = TradeLoomApp()
    app.mainloop()


if __name__ == "__main__":
    main()
