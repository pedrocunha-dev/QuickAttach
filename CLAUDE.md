# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

The program is called **Anexa Fácil** (QuickAttach up to v1.3.0). The GitHub repository keeps the old name; do not rename it without the user's authorization.

## Git & GitHub workflow

The canonical remote is `origin` (GitHub). Branch is `master`.

**IMPORTANT: After completing ANY code change — without waiting for the user to ask — always run:**

```bash
git add <changed files>
git commit -m "concise description"
git push origin master
```

Do this automatically at the end of every task. Never leave changes uncommitted or unpushed.

`sienge_credentials.json` is in `.gitignore` and must never be committed.

## Installation & setup

```bash
# Linux
bash instalar.sh

# Windows (double-click or run from cmd)
instalar.bat
```

Both scripts install pip dependencies, download Playwright Chromium, and create a desktop shortcut with the `quickattach.ico` icon. The `.ico` file must be present in the project root — `instalar.bat` copies every `.py`, the icon and `interface/` to `%USERPROFILE%\AnexaFacil\`.

Manual install:
```bash
pip3 install pymupdf==1.27.2.2 playwright requests pdfplumber zxing-cpp==3.2.3 pillow pywebview==6.2.1
# Linux only (window): pip3 install --prefer-binary --only-binary PyQt6,PyQt6-Qt6,PyQt6-sip,PyQt6-WebEngine,PyQt6-WebEngine-Qt6 qtpy PyQt6 PyQt6-WebEngine
python3 -m playwright install chromium
```

**Credentials file** — create `sienge_credentials.json` in the project folder (preserved across reinstalls):
```json
{ "login": "your_username", "senha": "your_password" }
```

## Windows app (installer)

`.github/workflows/build-windows.yml` builds `AnexaFacil.exe` (PyInstaller, onedir, `--windowed`) and wraps it with Inno Setup (`installer/AnexaFacil.iss`, UTF-8 with BOM) into `AnexaFacil-Setup.exe` on every push to `master` (download from the run's artifacts). Pushing a tag `v*` also publishes a GitHub Release with the installer. The installer needs no admin rights (installs to `%LOCALAPPDATA%\Programs\AnexaFacil`, or over the existing `...\Programs\QuickAttach`: same `AppId`), no Python, and no Playwright Chromium.

- In the frozen app each stage runs as `AnexaFacil.exe --run <module> ...` (`script_cmd` in api.py, `_run_script` in app.py). A new module must be added to `SCRIPTS` in app.py **and** to the `--hidden-import` list of the workflow.
- `AnexaFacil.exe --selftest` checks imports, the browser and that the window loads `interface/`. The workflow also installs the published v1.3.0, upgrades it and checks data, credentials and shortcuts ("Upgrade test").
- `zxing-cpp` keeps a DLL in `zxing_cpp.libs` that PyInstaller misses; the workflow adds it with `--add-binary`. PyMuPDF and zxing-cpp are pinned to the tested versions (newer PyMuPDF deprecates `import fitz`).
- Linux: the window needs `--disable-gpu` (blank otherwise when Vulkan is missing) and `libxcb-util.so.1` (`instalar.sh` links the older one). `QT_QPA_PLATFORM=offscreen` hides both problems, so also test on a real display.
- The window needs the Microsoft WebView2 Runtime (part of Windows 11 and most Windows 10); the installer installs it when missing (needs internet).
- `navegador.launch_browser()` tries Playwright Chromium, then falls back to Edge (`channel="msedge"`) or Chrome.
- If no `sienge_credentials.json` exists, the app opens on "Configurações", which saves it to the data folder. The password is never sent to the page.
- Bump `APP_VERSION` in `api.py` and `AppVersion` in the `.iss` together.

### Publishing a new version (routine)

Publishing creates a **public** GitHub Release — only do it when the user asks.

1. Bump the version (semver) in both places: `APP_VERSION` in `api.py` and `#define AppVersion` in `installer/AnexaFacil.iss`.
2. Update CLAUDE.md if behavior changed; commit and push to `master` (as always).
3. Tag the pushed commit and push the tag:
   ```bash
   git tag -a vX.Y.Z -m "Anexa Fácil vX.Y.Z"
   git push origin vX.Y.Z
   ```
4. Wait for the tag's workflow run and confirm it succeeded (the smoke test must pass):
   ```bash
   id=$(gh run list --workflow build-windows.yml --branch vX.Y.Z --limit 1 --json databaseId -q '.[0].databaseId')
   gh run watch $id --exit-status
   gh release view vX.Y.Z --json url,assets
   ```
   Optionally replace the generic notes with a changelog in Portuguese: `gh release edit vX.Y.Z --notes "..."`.
5. Only if the way the program is used changed (client decision): generate the client manual and add it to the release (after reviewing the pages; if a screen changed, update `manual/manual.html` and the fictitious data in `manual/exemplo.js`):
   ```bash
   python3 manual/gerar.py && gh release upload vX.Y.Z dist/Manual-Anexa-Facil.pdf
   ```
   The documentation for programmers is separate: `python3 manual/gerar_tecnica.py` writes `dist/Documentacao-Tecnica-Anexa-Facil.pdf` from `manual/tecnica.html`. Update that file when the architecture, libraries or rules change.
6. Give the user the links to send to the client:
   - Release page: `https://github.com/pedrocunha-dev/QuickAttach/releases/tag/vX.Y.Z`
   - Direct download of this version: `https://github.com/pedrocunha-dev/QuickAttach/releases/download/vX.Y.Z/AnexaFacil-Setup.exe`
   - Permanent link, always the newest release: `https://github.com/pedrocunha-dev/QuickAttach/releases/latest/download/AnexaFacil-Setup.exe` (the old link ending in `QuickAttach-Setup.exe` stops working once 1.4.0 is out)
7. Remind the user: the installer is not code-signed, so Windows SmartScreen may warn ("More info" -> "Run anyway"). Installing over an older version keeps the client's data and credentials (`%USERPROFILE%\QuickAttach` is renamed to `AnexaFacil` on first start).

Published: v1.1.0 (2026-12-26, SIENGE "Título" field fix + Windows app), v1.2.0 (2026-12-26, title combinations, federal retentions, review dialog, modality selection), v1.2.1 (2026-12-28, frozen page at the FIN menu, repeated título in the review dialog), v1.3.0 (2026-12-28, Folha de Pagamento, municipal retentions, upload retries and final summary, no more wrong first report), v1.4.0 (2026-12-29, renamed to Anexa Fácil, new interface, Notas e Recibos module, Caixa receipts, automatic type identification, client manual), v1.4.1 (2026-12-30, attach step failed on Windows when a credor name had "Í" or "Á"; no new manual), v1.5.0 (2026-12-30, bank code in the receipt file name, automatic e-mail at login, choice of PDF format in the notas module, new manual).

## Running

```bash
# Primary entry point — opens the GUI
python3 app.py        # Linux
pythonw app.py        # Windows (no console window)

# Run individual pipeline stages via CLI
python3 split_comprovantes.py  --arquivos PDF [PDF ...] --data-lote DDMMAAAA --data-pasta AAAAMMDD
python3 sienge_relatorio.py    --data-inicio DD/MM/AAAA --data-fim DD/MM/AAAA --empresa CD --data-pasta AAAAMMDD
python3 extrair_lancamentos.py --data-lote DDMMAAAA --data-pasta AAAAMMDD
python3 sienge_anexar.py       --data-lote DDMMAAAA --data-pasta AAAAMMDD

# Notas e recibos (independent module)
python3 notas_baixar.py     --data-inicio DD/MM/AAAA --data-fim DD/MM/AAAA [--empresa CD]   # emits the report, downloads, merges
python3 notas_baixar.py     --relatorio PDF [--tipos NF,NFS,REC,FAT | TODOS] [--refazer]
python3 notas_titulos.py    --relatorio PDF      # only reads the report
python3 notas_consolidar.py --pasta DIR          # only rebuilds the merged PDF
```

All scripts fall back to hardcoded defaults (`20042026` / `20260420`) when run without arguments.

When running scripts directly on Windows (not via app.py), launch with `python -u` and redirect output to a log file to avoid buffering. The api.py subprocess launcher already sets `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8`.

---

## Purpose

Two independent modules in one program: **Anexar comprovantes** (below) and **Baixar notas e recibos** (see "Módulo Notas e Recibos").

The first automates processing of batch payment receipts (*comprovantes de pagamento*) exported from Santander Internet Banking Empresarial:

1. Split multi-page PIX + BOL PDFs into individual files with standardized names
2. Log into SIENGE, generate the "Contas Pagas" report PDF
3. Match each receipt to its SIENGE lançamento → JSON file
4. Navigate to each lançamento in SIENGE, open the Anexos tab, and upload the matching receipt

---

## Folder structure (per batch)

Date formats used across the project:
- **DDMMAAAA** — used in filenames (e.g. `14042026`)
- **AAAAMMDD** — used in folder names (e.g. `20260414`)

```
~/AnexaFacil/                             <- config.pasta_dados() (user data)
├── COMPROVANTES/
│   └── COMPROVANTES_{AAAAMMDD}/         <- source PDFs from Santander
│       ├── COMPROVANTE {DDMMAAAA} PIX.pdf
│       └── COMPROVANTE {DDMMAAAA} BOL.pdf
├── COMPROVANTES_SEPARADOS/
│   └── COMPROVANTES_SEP_{AAAAMMDD}/     <- one PDF per comprovante
├── RELATORIO_CONTAS_PAGAS/
│   └── RELATORIO_CONTAS_{AAAAMMDD}/     <- SIENGE report + matching JSON
│       ├── RELATORIO_CONTAS_PAGAS_{DDMMAAAA}.pdf
│       └── LANCAMENTOS_MATCHED_{DDMMAAAA}.json
└── NOTAS_E_RECIBOS/
    └── NOTAS_{AAAAMMDD}_A_{AAAAMMDD}/   <- report copy, TITULOS.json, DOWNLOADS.json, ANEXOS/, RESUMO.json, merged PDF
```

`config.py` is the only place that knows the data folder. `migrar_dados()` renames `~/QuickAttach` to `~/AnexaFacil` when the app opens; if that fails (file in use), `pasta_dados()` keeps returning the old folder.

---

## Interface

**pywebview** window (WebView2 on Windows, Qt on Linux) showing local HTML; nothing is loaded from the internet.

- `app.py`: entry point, window, `--run`, `--selftest`.
- `api.py`: class `Api`, one public method per action (`pywebview.api.<name>()`); does not import webview except for the file dialog, so it can be tested in a headless browser. Attributes start with `_` or pywebview would expose them.
- `interface/`: `index.html`, `app.css`, `app.js`. File names and SIENGE texts are inserted with `textContent`, **never as HTML**. Dates are typed as dd/mm/aaaa in text fields: `<input type="date">` follows the system language and could show month/day.

Stages run as subprocesses, one routine at a time. Output lines go to "Detalhes"; the page polls `eventos()`. Lines with a meaning for the interface: `[n/m] ...` (progress), `ATENÇÃO: ...` (highlighted status), `ERRO: ...` (last one is the message shown on failure), `AVISO: ...`, `PASTA=...`, `Login OK`. The client reads `ERRO`/`ATENÇÃO` messages: write them in correct Portuguese, with accents.

**Comprovantes, state machine (`_etapa` 0→1→2→0):** `separar` → `emitir` (`sienge_relatorio.py` + `extrair_lancamentos.py`) → review of suggestions (`confirmar`, `aplicar_escolhas`) → `anexar`. The file list is editable only in state 0 and is emptied after a batch with nothing pending. Unrecognized files stay in the list in red and are not sent. A PDF with no text at all is the folha if its name contains "FOLHA"; otherwise the app asks.

The batch date defaults to today and is overwritten when an added PDF has a date in its name (DDMMAAAA) or content (Caixa).

---

## Módulo Notas e Recibos

Downloads the attachments of the títulos in the SIENGE **Contas a Pagar** report and merges notas, recibos and faturas into one PDF, in report order. Strictly read-only in SIENGE: no code here may click Adicionar or Salvar.

| Script | Role |
|---|---|
| `notas_relatorio.py` | emits the report by due date (`filterContaPagar.do`) |
| `notas_titulos.py` | reads the report; aborts if the sum differs from "Total da empresa" |
| `notas_baixar.py` | orchestrates: report, one login, download (3 passes, resumes from `DOWNLOADS.json`), check |
| `notas_consolidar.py` | classifies attachments and builds the PDF (summary page, links, bookmarks) |

- **Two steps** (client request): `conferir()` classifies everything and writes `RESUMO.json`, always in full; the result screen then asks for the format and `gerar()` (`--conferido --formato completo|documentos`) builds the PDF from that file, without classifying again. `documentos` has the same documents, without the summary pages and without fully white pages, in a separate file (`_SOMENTE_DOCUMENTOS`). Unidentified pages go into both. From the command line, `notas_baixar.py` stops at the check unless `--formato` is given.
- Default types: NF, NFS, REC, FAT (client decision).
- **Attachments page:** `/sienge/CPG/gridAnexosTitulo.do?entity.tituloPK.nuTitulo=N` works only inside an iframe of a SIENGE page (`sienge_comum.abrir_moldura`); opened directly it redirects to login. It has two lists, título attachments and "Anexos da medição de contrato"; the latter is filled by DWR afterwards, so `listar_anexos` checks the count before trusting it.
- Títulos without attachments are always checked again: the nota may have been added later.
- **Classification** is per page: text, then barcode (`zxing-cpp`), then file name. The client's notas are scanned images without text, so the last two do the work: ITF 44 digits not starting with 8 = boleto, Code128 44 digits = DANFE, QR with "nfse" = NFS-e. Boleto and comprovante pages are left out; anything not identified goes in, marked CONFERIR.
- Images above 200 dpi are reduced in the merged PDF so it fits in an e-mail; the originals stay in `ANEXOS/`.
- SIENGE allows one session per user. When it asks whether to disconnect the other one, `login_sienge` only warns: the decision belongs to the person, since a colleague may be using that account.

---

## Etapa 1: Divisão e renomeação de comprovantes

**Script:** `split_comprovantes.py` | **PDF library:** PyMuPDF (text extraction + page splitting)

File naming convention: `COMPROVANTE-{BANCO}-{DDMMAAAA}-{VALOR}-{NOME_FANTASIA}.pdf`
- Bank: `CEF` or `SANT` (`BANCOS`). The folha has no bank code (always Santander). Files in the old pattern, without the bank (up to v1.4.1), are ignored by the matching (client decision)
- Value: `1608,85` — no `R$`, no thousands separator, comma as decimal
- Name: uppercase, spaces → underscores, accents removed
- Duplicates: `_1DE2`, `_2DE2` suffix when multiple pages share (banco, valor, nome)

Parsing by type:
- **PIX**: value after `Valor\nR$ `; name between `Para\n` and `\nChave\n`
- **BOL**: value after `Valor total pago:\nR$\xa0`; name from last `Nome Fantasia:` before `Dados do Pagador` (prefers Sacador Avalista); fallback to first `Razão Social:`

---

## Etapa 2: Relatório SIENGE

**Script:** `sienge_relatorio.py` | **Credentials:** `sienge_credentials.json` (`login`, `senha`)

### Key selectors (inside iframe `iFramePage`)

| Campo | Seletor |
|---|---|
| Empresa (código) | `#entity\.empresa\.cdEmpresaView` + Tab |
| Data início/fim | `entity.dtPagtoInicio` / `entity.dtPagtoFim` — JS masked input |
| Ordenação | `#tpOrdenacao` |
| Processar parcelas | `#flTodasC` |
| Lupa Tipo de Baixa | `#tipoBaixaCPG img[src*="botProcurar.png"]:first-of-type` |
| Botão Visualizar | `input[value="Visualizar"]` → nova aba |

`select_tipo_baixa()` clicks the Tipo de Baixa lupa, waits for the `spjGenericSearch.do` overlay iframe, and selects **both** "Pagamento" and "Adiantamento" checkboxes before confirming. Both types must be selected to capture all paid entries.

---

## Etapa 3: Extração e matching de lançamentos

**Script:** `extrair_lancamentos.py` | **PDF library:** pdfplumber (structured table extraction from SIENGE report)

Primary match key: `liquido` value. Disambiguation when multiple SIENGE entries share the same value:
- **Positional** — when `_XDE Y` suffix count equals SIENGE entry count, paired in report order
- **Name similarity** — Jaccard token-overlap score between sanitized comprovante name and `credor`
- **Attach to all** — when best and second-best name scores are tied

**Same payment data, different banks** (client rule): comprovantes that differ only in the bank (`_so_muda_o_banco`, in `extrair_lancamentos.py` and `api.py`) must **both** be attached. With enough títulos each one gets its own, in report order; otherwise the same título receives both. They never dispute a title in combinations or in the review dialog.

**Combinations** (`match_combinations`): after the exact pass, each unmatched comprovante is tested against sums of 2+ unmatched lançamentos (DFS over cents, `MAX_SOLUCOES` / `MAX_PASSOS_BUSCA` caps). Candidates must share a significant name token with the comprovante (`STOPWORDS` removed) — except federal retentions (`FAVORECIDOS_FEDERAIS`: Ministério da Fazenda / Previdência, Receita Federal), where any credor is allowed, and municipal ones (`FAVORECIDOS_MUNICIPAIS`: SEFIN/SEMUT, Secretaria Municipal de Finanças/Tributação, Município/Prefeitura de Natal), where only títulos of the credor "Prefeitura Municipal do Natal" are candidates. Auto-associated only when there is exactly one combination, all títulos share the same `cd_cred`, it is neither federal nor municipal and no título is disputed by another comprovante. Everything else goes to `sugestoes` in the JSON and is confirmed by the user in the app's review dialog (`aplicar_escolhas` in api.py), which moves the chosen ones into `pairs`. A comprovante covering several títulos is attached to **all** of them (client decision). With random values and no credor filter, coincidental exact sums are common — keep federal cases confirmation-only.

**Credor check in the exact-value pass:** `match()` only pairs títulos whose credor fits the comprovante name (`_mesmo_favorecido`: shared significant token, same leading initials such as "F P S N", federal recipient, SEFIN/Prefeitura, CEF/FGTS). A comprovante with no such título first goes through the combination pass (a combination of its own credor wins); then `sugerir_por_valor()` offers the free títulos of the same value as a **suggestion** ("valor igual, mas o credor tem outro nome"), since nome fantasia, factoring and coincidence cannot be told apart. `match_combinations()` only uses títulos that equal another pending comprovante when there is no combination without them; otherwise they flood the federal search with coincidental sums. On a real batch of 54 receipts this moved 8 pairs to the review dialog.

**Folha de Pagamento** (identified in `--arquivos`, or forced with `--folha PATH`; `[--folha-valor 45000,00]`; modalidade `FOLHA`): the PDF is **not split**; it is copied whole to `COMPROVANTE-{DDMMAAAA}-{VALOR}-FOLHA_DE_PAGAMENTO.pdf`. The bank statement is usually saved via *Print to PDF*, with **no extractable text**, so `detectar_valor_folha()` takes the total from the file name, then from "Valor Total" in the text, and otherwise the app asks for it. One folha per batch (a new upload replaces the old one).

`match_folha()` only considers títulos whose credor contains "Folha de Pagamento" (withheld from PIX/BOL while a folha PDF is in the batch):
- folha total = título: paired automatically;
- folha total + a subset of PIX sent to people (recipient has a CPF, `_pix_pessoa_fisica`) that have no título = título: **always a suggestion**, never automatic, because the PIX may be unrelated. "All free PIX together" is listed first;
- otherwise: suggestion with the folha alone.

Suggestions carry `extras` (parallel to `opcoes`): the PIX that complete each option. On approval the folha and every PIX are attached to the título.

This repository is public: never put real client data (names, amounts, títulos, PDFs) in code, docs or commit messages.

**Type identification** (`split_comprovantes.identificar_pagina`): done per page, by content only, so one PDF may mix types and banks. Caixa layouts are the ones `ler_caixa()` reads (boleto, DARF and arrecadação count as `BOL`); Santander PIX = "Dados do recebedor" + "ID/Transação"; Santander boleto = "Valor total pago:" + "Dados do Beneficiário"; folha = "Extrato de Pagamentos" + "Folha de Pagamento". Any other page is ignored with a warning, never parsed by guess.

**Caixa Econômica Federal:** one PDF per receipt, without a date in the file name. Rules:
- boleto name = razão social of the cedente (fallback: nome fantasia); DARF name = convênio ("Receita Federal do Brasil", which triggers the federal rule);
- PIX whose situação is not EFETIVADA is ignored; the same payment selected twice counts once (`id` = operation code, or hash of the page text);
- a receipt paid on a date other than the batch date is never paired automatically: `match_fora_da_data()` only offers it as a suggestion;
- `DETALHES.json` (next to `MODALIDADES.json`) stores banco, tipo, data and id. File names always use the batch date; a new payment with the same (valor, nome) as an already split one continues the `_XDEY` numbering instead of overwriting it.

**Scope of a run** (`--somente-envio`, always used by the app): `split_comprovantes.py` writes the files of the last upload to `ENVIO_ATUAL.json` and each file's type to `MODALIDADES.json` (merged across runs; content sniffing is the fallback for older batches). Matching always runs on *all* comprovantes of the batch, so títulos paid in another upload are not offered again; only the output (`pairs`, `sugestoes`, `unmatched_comprovantes`) is restricted to the current upload. A folha sent earlier is suggested again when a PIX of the current upload completes it.

**Approvals:** the review dialog saves what was confirmed to `CONFIRMADOS_{DDMMAAAA}.json` (`{comprovante: [títulos]}`, next to the matching JSON). In later uploads those títulos are taken. Resending a comprovante discards its approval, and that of every comprovante sharing a título with it, so it is asked again.

**Federal suggestions:** combinations made only of federal credores are listed first; the search stops at `MAX_SOLUCOES`, and with a partial upload coincidental sums used to hide the right one.

JSON output:
```json
{
  "escopo": "ENVIO",
  "pairs": [{"comprovante": "COMPROVANTE-....pdf", "lancamento": "71416"}],
  "sugestoes": [{"comprovante": "...", "valor": 250.5, "motivo": "...",
                 "opcoes": [[{"lancamento": "5", "credor": "...", "liquido": 100.25}, ...]],
                 "extras": [[{"comprovante": "COMPROVANTE-....pdf", "valor": 10.5}, ...]]}],
  "unmatched_comprovantes": [],
  "unmatched_lancamentos": [{"lancamento": "71416", "credor": "...", "liquido": 4125.0}]
}
```

`lancamento` stores only the numeric part before `/`.

---

## Melhorias pendentes

**Released in v1.5.0:** bank code in the file name, both banks attached, automatic e-mail at login, choice of PDF format in the notas module (checked on a real downloaded week, without SIENGE). The e-mail step was tested on the real login page with submission blocked; the full login and the upload were not.

**Released in v1.4.0:** new name and data folder, new interface, Notas e Recibos module, Caixa receipts, automatic type identification with a single file list, results restricted to the current upload, saved approvals, and the credor check in the exact-value pass. One real sample of each Caixa layout (PIX, boleto, DARF) parsed and matched to the right título on the real SIENGE (read-only); upload of Caixa receipts not tested.

**Verified for 1.4.0:** report emission, download and merge of a whole week on the real SIENGE (read-only), each step run separately; Windows build, window and upgrade over v1.3.0 in the workflow. The notas routine was also run from the real window (Linux) in one go, with a fresh login. **Not verified:** the installer on a PC without WebView2; upload of receipts from the new interface.

**Not yet verified on the real SIENGE (released in v1.3.0):** waiting for the Adicionar button, retries and final summary in `sienge_anexar.py` (simulated SIENGE only); upload of the folha PDF; municipal combinations (synthetic data only).

## Etapas 4–5: Navegação e upload de comprovantes

**Script:** `sienge_anexar.py`

For each pair in `LANCAMENTOS_MATCHED_{DATA_LOTE}.json`:
1. Navigate to Títulos SPA via direct URL
2. Fill "Título" → CONSULTAR → Editar
3. Wait for iFramePage of Cadastro de Títulos (content-based detection)
4. Aba Anexos → ADICIONAR → upload in **last row** of grid → SALVAR

**Results and retries:** each pair ends as `OK`, `INCERTO` (saved, but the file never showed up in the grid) or `FALHA`. `process_batch()` goes over the batch once and then repeats only the unconfirmed pairs (`TENTATIVAS` passes in total); an `INCERTO` pair is reopened and checked, re-uploaded only if the file is not in the grid, and dropped after a second `INCERTO` (max. 2 copies). `print_summary()` lists títulos not attached / not confirmed at the end of the log. `_wait_adicionar()` polls the `gridAnexos...` frame for the button and must run **before** `_already_attached()` — checking a grid that is still loading would duplicate the attachment.

**Idempotency:** `_already_attached()` checks whether a file with the same name is already present in the Anexos grid before uploading. Re-running `sienge_anexar.py` on a partially completed batch is safe — already-attached files are skipped.

### Confirmed selectors

| Elemento | Seletor | Contexto |
|---|---|---|
| Campo Título | `input[name="codigoTitulo"]` (fallback: `label` → `for` → `[id="..."]` — React ids like `:r1f:` are invalid as `#id`) | SPA (`page`) |
| Botão CONSULTAR | `#button-consultar-titulos-a-pagar` | SPA (`page`) |
| Botão Editar | `button[aria-label="Editar"]` | SPA (`page`) |
| Aba Anexos | `a:has-text("Anexos")` | iFramePage |
| Botão ADICIONAR | `input[value="Adicionar"]` | iFramePage |
| File input nova linha | `tr:has(input[type="file"])` → last → `input[type="file"]` | iFramePage |
| Descrição nova linha | `tr:has(input[type="file"])` → last → `input[type="text"]:not([readonly])` | iFramePage |
| Botão SALVAR | `#btSalvar` with `force=True` + `scrollIntoView` | iFramePage |

---

## Arquitetura do SIENGE no Playwright — lições aprendidas

### Estrutura de frames

| Frame | Identificador | Uso |
|---|---|---|
| Página principal | SPA React/MUI | sidebar, Consulta de Títulos |
| Formulário clássico | `iframe[name="iFramePage"]` em `/sienge/CPG/...` | relatório, Cadastro de Títulos, Anexos |
| Overlay de busca | URL contendo `spjGenericSearch.do` | resultados de lupas IS_request |

### Login e detecção pós-MFA

`/sienge/` first shows a page with only the button "Entrar com Sienge ID" (`#btnEntrarComSiengeID`); it leads to `login.sienge.com.br`, where the field is `input[name="email"]` (it used to be `username`). `_preencher_usuario()` handles both pages. Up to v1.4.1 the button was clicked after the fill step, so the client had to type the e-mail.

After credentials are submitted, SIENGE may require MFA. The redirect back to the application **stays in the same Playwright page** (it does NOT open a new tab or context). The correct detection pattern:

```python
page.wait_for_url(
    lambda url: (
        'escolengenharia.sienge.com.br' in url and
        'login.sienge.com.br' not in url
    ),
    timeout=600000,
)
```

The post-login URL is `https://escolengenharia.sienge.com.br/sienge/8/index.html` (the `/8/` segment may change with SIENGE versions; do not hardcode it). Do NOT poll `page.url` in a loop or scan `page.context.pages` — the redirect happens in the original tab.

`login_sienge()` (in `sienge_comum.py`, shared by every module) returns `page` so the caller can do `page = login_sienge(page, login, senha)`.

### Detecção do iFramePage

Menu navigation lands the SPA at `#/common/page/NNNN` hash routes; the JSP form then loads asynchronously as a child iframe. Poll up to **60 s** (120 × 0.5 s). Always **exclude the main SPA frame** from the search — its JavaScript bundles contain URL patterns like `filterContaPagas` as strings, causing false positives.

```python
main_url = page.url
frame = None
for _ in range(120):
    frame = page.frame(name='iFramePage')
    if not frame:
        frame = page.frame(url='*filterContaPagas*')
    if not frame:
        for f in page.frames:
            if f.is_detached(): continue
            try:
                u = f.url or ''
                if u == main_url or u.startswith(main_url.split('#')[0] + '#'):
                    continue          # skip main SPA frame
                if any(k in u for k in ('ContaPagas', 'filterContaPagas', 'CPG')):
                    frame = f; break
            except Exception: pass
    # last resort: look for Contas Pagas form elements in non-SPA frames
    if not frame:
        for f in page.frames:
            if f.is_detached(): continue
            try:
                u = f.url or ''
                if u == main_url or u.startswith(main_url.split('#')[0] + '#'):
                    continue
                if (f.query_selector('[name="entity.dtPagtoInicio"]') or
                        f.query_selector('#tipoBaixaCPG') or
                        f.query_selector('[name="entity.empresa.cdEmpresaView"]')):
                    frame = f; break
            except Exception: pass
    if frame: break
    time.sleep(0.5)
```

When the frame is still not found, print `page.frames` URLs before raising to aid debugging.

For the Cadastro de Títulos iframe (in `sienge_anexar.py`), detect by body content:
```python
body = f.inner_text('body')
if 'Cadastro' in body and 'Parcelas' in body:
    return f
```

### Masked inputs

Date and code fields reject `fill()` and `type()`. Use JS native value setter:
```python
frame.evaluate(f'''
    var el = document.getElementById("{field_id}");
    var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
    setter.call(el, "{value}");
    el.dispatchEvent(new Event('input', {{bubbles: true}}));
    el.dispatchEvent(new Event('change', {{bubbles: true}}));
    el.dispatchEvent(new Event('blur', {{bubbles: true}}));
''')
```
Read current value via `frame.evaluate('document.getElementById("id").value')` — never `get_attribute('value')`.

**Never press Enter in the Contas Pagas form:** it triggers *Visualizar* and opens a report with the default dates. Tab alone loads the empresa name; `fill_form()` waits for it and aborts if the code is invalid.

**Reports are stored per server session:** two reports generated at the same time in one session return the same PDF. `extrair_lancamentos.py` aborts when the report has no título paid on the batch date.

### Padrão IS_request / lupas

1. Click lupa inside the form frame
2. Overlay loads in a **new iframe** on the main page (not a new window) — identify by URL (`spjGenericSearch.do`)
3. Interact with checkboxes → confirm with `input[value="Selecionar"]`

### Página travada após o login (lote 17/12/2026, corrigido em 2026-12-28)

`Page.click` timing out with `performing click action` as the **last** log line means the page's main thread was frozen (the selector is fine). An overlay would log `intercepts pointer events` instead. It happened on the client's Edge at the `FIN` click, while SIENGE was loading third-party widgets (Freshchat, Beamer) — the likely trigger, not proven.

- Create contexts with `navegador.new_context()`: it blocks those widgets (chat, push prompt, announcements).
- `navigate_to_form()` retries in a **new tab** (up to `MENU_TENTATIVAS`) and returns `(page, frame)` — keep using the returned `page`. Never call APIs without timeout (`query_selector`, `evaluate`) on a possibly frozen page.
- Opening `#/common/page/1843` (Contas Pagas) directly in a new tab does **not** load the iframe; the menu clicks are required.
- `_run_script` in app.py prints the traceback and exits 1, so the frozen app doesn't open the "Unhandled exception in script" window.

### Notificações push

```python
for sel in ['button:has-text("NÃO, OBRIGADO")', 'button:has-text("Fechar")', '[data-dismiss="modal"]']:
    el = page.query_selector(sel)
    if el and el.is_visible():
        el.click()
```

### Download de relatório PDF

After "Visualizar", a new tab opens `please_wait_frame.jsp?url=/sienge/viewReportSPW.do?...`. Capture the URL via a `response` event listener and download with `requests` + cookies from the Playwright context.

### Arquitetura híbrida SPA + JSP

- **JSP (clássico):** `sienge_relatorio.py` — content in `iFramePage`, masked inputs, IS_request lookups
- **SPA (React/MUI):** `sienge_anexar.py` — content directly in `page`, MUI inputs without `placeholder`

`page.content()` returns only the outer HTML shell — use `frame.content()` to inspect iframes.

### Windows encoding

Always pass `encoding='utf-8'` to `read_text`, `write_text` and `open`: the installed app ignores `PYTHONUTF8`, so the default there is cp1252 and any `Í` or `Á` in a credor name breaks the read (happened in `sienge_anexar.py` up to v1.4.0).

Avoid non-ASCII characters in `print()` statements. The Windows console uses cp1252 by default, which cannot encode characters like `→`. Use ASCII alternatives (e.g. `->`) in all user-facing output. The api.py subprocess launcher sets `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8`, but scripts run directly from the terminal do not have this guarantee.
