# Anexa Fácil

*(formerly QuickAttach)*

A desktop tool with two independent modules for **SIENGE**, an ERP platform widely used in Brazilian civil construction: it attaches payment receipts to their entries, and it downloads the invoices and receipts of upcoming payments into a single PDF.

The first module processes batch payment receipts exported from **Santander Internet Banking Empresarial** and uploads them as attachments to their corresponding entries in SIENGE.

## Overview

In civil construction projects, dozens of payments are made every month to suppliers, subcontractors, and service providers. Each payment generates a receipt (*comprovante de pagamento*) that must be manually attached to its corresponding financial entry in SIENGE for audit and accounting purposes.

**Attach receipts** automates that workflow end-to-end:

1. **Split** — Takes PIX, boleto and DARF receipt PDFs from Santander and Caixa Econômica Federal and splits them into individual files with standardized names.
2. **Report** — Logs into SIENGE, generates the *Contas Pagas* (Paid Accounts) report for the given period, and downloads it as a PDF.
3. **Match** — Parses the SIENGE report and matches each receipt file to its corresponding financial entry (*lançamento*) using the net payment value, with name-similarity disambiguation for duplicates.
4. **Attach** — Navigates to each matched entry in SIENGE and uploads the receipt as an attachment.

**Download invoices and receipts** reads the *Contas a Pagar* (Accounts Payable) report for a period, issued by the program or supplied as a PDF, downloads the attachments of each entry and merges invoices, receipts and bills into one PDF in report order, with a summary of what is missing or needs checking. It never changes anything in SIENGE.

## Requirements

- Python 3.8+
- Linux or Windows

## Installation

Run the setup script from the project folder:

```bash
# Linux
bash instalar.sh

# Windows (double-click or run from cmd)
instalar.bat
```

This installs all Python dependencies, downloads the Playwright Chromium browser, and creates a desktop shortcut.

To install manually:

```bash
pip3 install pymupdf==1.27.2.2 playwright requests pdfplumber zxing-cpp==3.2.3 pillow pywebview==6.2.1
# Linux also needs a Qt web view:
pip3 install --prefer-binary --only-binary PyQt6,PyQt6-Qt6,PyQt6-sip,PyQt6-WebEngine,PyQt6-WebEngine-Qt6 qtpy PyQt6 PyQt6-WebEngine
python3 -m playwright install chromium
```

## Configuration

Create a `sienge_credentials.json` file in the project folder with your SIENGE login:

```json
{
  "login": "your_username",
  "senha": "your_password"
}
```

> **Never commit this file to version control.** It is listed in `.gitignore`.

## Running

### GUI (recommended)

```bash
python3 app.py        # Linux
pythonw app.py        # Windows
```

The window runs locally (no server or hosting) and guides you through each module step by step.

### CLI

Each pipeline stage can also be run independently:

```bash
python3 split_comprovantes.py  --arquivos PDF [PDF ...] --data-lote DDMMAAAA --data-pasta AAAAMMDD
python3 sienge_relatorio.py    --data-inicio DD/MM/AAAA --data-fim DD/MM/AAAA --empresa CD --data-pasta AAAAMMDD
python3 extrair_lancamentos.py --data-lote DDMMAAAA --data-pasta AAAAMMDD
python3 sienge_anexar.py       --data-lote DDMMAAAA --data-pasta AAAAMMDD

python3 notas_baixar.py        --data-inicio DD/MM/AAAA --data-fim DD/MM/AAAA --empresa CD
python3 notas_baixar.py        --relatorio PDF --tipos NF,NFS,REC,FAT
```

## Data folder structure

All files are stored under `~/AnexaFacil/`:

```
~/AnexaFacil/
├── COMPROVANTES/
│   └── COMPROVANTES_{AAAAMMDD}/          # source PDFs from Santander
│       ├── COMPROVANTE {DDMMAAAA} PIX.pdf
│       └── COMPROVANTE {DDMMAAAA} BOL.pdf
│
├── COMPROVANTES_SEPARADOS/
│   └── COMPROVANTES_SEP_{AAAAMMDD}/      # one PDF per receipt
│       └── COMPROVANTE-{CEF|SANT}-{DDMMAAAA}-{VALOR}-{NOME}.pdf
│
├── RELATORIO_CONTAS_PAGAS/
│   └── RELATORIO_CONTAS_{AAAAMMDD}/      # SIENGE report + matching results
│       ├── RELATORIO_CONTAS_PAGAS_{DDMMAAAA}.pdf
│       └── LANCAMENTOS_MATCHED_{DDMMAAAA}.json
│
└── NOTAS_E_RECIBOS/
    └── NOTAS_{AAAAMMDD}_A_{AAAAMMDD}/    # report, attachments and merged PDF
```

Date format conventions:
- `DDMMAAAA` — used in filenames (e.g. `08052026`)
- `AAAAMMDD` — used in folder names (e.g. `20260508`)

## Tech stack

| Dependency | Purpose |
|---|---|
| [PyMuPDF](https://pymupdf.readthedocs.io/) | PDF splitting and text extraction |
| [pdfplumber](https://github.com/jsvine/pdfplumber) | Structured table extraction from SIENGE report |
| [Playwright](https://playwright.dev/python/) | Browser automation for SIENGE (Chromium) |
| [requests](https://docs.python-requests.org/) | Downloading report PDFs via authenticated session |
| [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) | Barcode reading in scanned documents |
| [pywebview](https://pywebview.flowrl.com/) | Local desktop window (HTML/CSS/JS) |

## License

MIT
