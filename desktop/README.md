# TradeLoom UCP-600 — Windows Desktop Edition

TradeLoom UCP-600 provides **two dedicated Windows Desktop Application options** alongside the standard Next.js / FastAPI web interface. Both allow banking compliance officers and trade finance examiners to audit commercial letters of credit and supporting trade documents (commercial invoices, packing lists, transport documents) completely offline.

---

## 🖥️ Desktop Application Flavors

| Flavor | Script | Tech Stack | Highlights |
| :--- | :--- | :--- | :--- |
| **Modern Desktop Shell** | `desktop/desktop_webview.py`<br>`TradeLoom.bat` | `pywebview` + Microsoft Edge WebView2 | Native Windows window without browser address bar; hardware-accelerated; full access to interactive charts, animations, and system dialogs. Auto-boots FastAPI & Next.js background lifecycles. |
| **Pure Python Native GUI** | `desktop/tradeloom_native_gui.py`<br>`TradeLoom-Native.bat` | Tkinter + ttk (Obsidian Dark Theme) | **Zero-web-dependency, ultra-lightweight, 100% offline.** Directly executes deterministic extraction (canonical `"lc"`, `"commercial_invoice"`, `"packing_list"` slots), evaluates all 22 UCP 600 / ISBP 821 rules in memory, and exports official PDF audit reports. |

---

## 🚀 How to Run on Windows

### Option 1: Modern Desktop App (WebView2)
Double-click `TradeLoom.bat` in the project root, or run via PowerShell:
```powershell
.\TradeLoom.bat
```
Or directly using Python (with optional desktop deps installed: `pip install pywebview`):
```powershell
backend\.venv\Scripts\python.exe desktop\desktop_webview.py
```

### Option 2: Pure Python Native Desktop App (Tkinter)
Double-click `TradeLoom-Native.bat` in the project root, or run via PowerShell:
```powershell
.\TradeLoom-Native.bat
```
Or directly using Python:
```powershell
backend\.venv\Scripts\python.exe desktop\tradeloom_native_gui.py
```

---

## 🔒 100% Offline by Default + Optional AI APIs

1. **Deterministic Rule Engine (100% Offline)**:
   - Evaluates the **22 cross-document consistency rules** (`CHECKS`) under UCP 600 (Articles 14, 18, 20, 27, 28, 30) and ISBP 821.
   - Text extracted directly via PyMuPDF (`fitz`).
   - Requires **no internet connection**, **no API keys**, and **no cloud services**.
2. **Optional Cloud AI APIs (Gemini & OpenAI)**:
   - Click the **⚙ AI Settings** button in the desktop app.
   - Enter your `GEMINI_API_KEY` (Google Gemini 1.5/2.0 Flash) or `OPENAI_API_KEY` (GPT-4o).
   - Keys are encrypted with Fernet and cached for the active session or persisted in `backend/.env`.
   - Used for unstructured multimodal scans and complex non-standard layouts.

---

## 📦 Building the Standalone `.exe` with PyInstaller

No pre-built `.exe` binary is committed to this repository; when `pyinstaller` is installed in the backend virtualenv, you can build `dist\TradeLoom-UCP600.exe` using `desktop\TradeLoom.spec`:

```powershell
cd desktop
..\backend\.venv\Scripts\pyinstaller.exe TradeLoom.spec --noconfirm
```
