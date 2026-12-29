# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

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

Both scripts install pip dependencies, download Playwright Chromium, and create a desktop shortcut with the `quickattach.ico` icon. The `.ico` file must be present in the project root — it is copied to `%USERPROFILE%\QuickAttach\` during installation.

Manual install:
```bash
pip3 install pymupdf playwright requests pdfplumber
python3 -m playwright install chromium
```

**Credentials file** — create `sienge_credentials.json` in the project folder (preserved across reinstalls):
```json
{ "login": "your_username", "senha": "your_password" }
```

## Windows app (installer)

`.github/workflows/build-windows.yml` builds `QuickAttach.exe` (PyInstaller, onedir, `--windowed`) and wraps it with Inno Setup (`installer/QuickAttach.iss`) into `QuickAttach-Setup.exe` on every push to `master` (download from the run's artifacts). Pushing a tag `v*` also publishes a GitHub Release with the installer. The installer needs no admin rights (installs to `%LOCALAPPDATA%\Programs\QuickAttach`), no Python, and no Playwright Chromium.

- In the frozen app, `app.py` runs each stage as `QuickAttach.exe --run <module> ...` (see `_script_cmd` / `_run_script`); `QuickAttach.exe --selftest` checks imports and the browser.
- `navegador.launch_browser()` tries Playwright Chromium, then falls back to Edge (`channel="msedge"`) or Chrome.
- If no `sienge_credentials.json` exists, the app asks for login/senha on start and saves it to `~/QuickAttach/`; the "Credenciais…" button edits it.
- Bump `APP_VERSION` in `app.py` and `AppVersion` in the `.iss` together.

### Publishing a new version (routine)

Publishing creates a **public** GitHub Release — only do it when the user asks.

1. Bump the version (semver) in both places: `APP_VERSION` in `app.py` and `#define AppVersion` in `installer/QuickAttach.iss`.
2. Update CLAUDE.md if behavior changed; commit and push to `master` (as always).
3. Tag the pushed commit and push the tag:
   ```bash
   git tag -a vX.Y.Z -m "QuickAttach vX.Y.Z"
   git push origin vX.Y.Z
   ```
4. Wait for the tag's workflow run and confirm it succeeded (the smoke test must pass):
   ```bash
   id=$(gh run list --workflow build-windows.yml --branch vX.Y.Z --limit 1 --json databaseId -q '.[0].databaseId')
   gh run watch $id --exit-status
   gh release view vX.Y.Z --json url,assets
   ```
   Optionally replace the generic notes with a changelog in Portuguese: `gh release edit vX.Y.Z --notes "..."`.
5. Give the user the links to send to the client:
   - Release page: `https://github.com/pedrocunha-dev/QuickAttach/releases/tag/vX.Y.Z`
   - Direct download of this version: `https://github.com/pedrocunha-dev/QuickAttach/releases/download/vX.Y.Z/QuickAttach-Setup.exe`
   - Permanent link, always the newest release: `https://github.com/pedrocunha-dev/QuickAttach/releases/latest/download/QuickAttach-Setup.exe`
6. Remind the user: the installer is not code-signed, so Windows SmartScreen may warn ("More info" -> "Run anyway"). Installing over an older version keeps the client's data and credentials in `%USERPROFILE%\QuickAttach`.

Published: v1.1.0 (2026-12-26, SIENGE "Título" field fix + Windows app), v1.2.0 (2026-12-26, title combinations, federal retentions, review dialog, modality selection), v1.2.1 (2026-12-28, frozen page at the FIN menu, repeated título in the review dialog), v1.3.0 (2026-12-28, Folha de Pagamento, municipal retentions, upload retries and final summary, no more wrong first report).

## Running

```bash
# Primary entry point — opens the GUI
python3 app.py        # Linux
pythonw app.py        # Windows (no console window)

# Run individual pipeline stages via CLI
python3 split_comprovantes.py  --pix PATH --bol PATH --folha PATH --data-lote DDMMAAAA --data-pasta AAAAMMDD
python3 sienge_relatorio.py    --data-inicio DD/MM/AAAA --data-fim DD/MM/AAAA --empresa CD --data-pasta AAAAMMDD
python3 extrair_lancamentos.py --data-lote DDMMAAAA --data-pasta AAAAMMDD
python3 sienge_anexar.py       --data-lote DDMMAAAA --data-pasta AAAAMMDD
```

All scripts fall back to hardcoded defaults (`20042026` / `20260420`) when run without arguments.

When running scripts directly on Windows (not via app.py), launch with `python -u` and redirect output to a log file to avoid buffering. The app.py subprocess launcher already sets `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8`.

---

## Purpose

Automates processing of batch payment receipts (*comprovantes de pagamento*) exported from Santander Internet Banking Empresarial:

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
~/QuickAttach/                            <- BASE_DIR (user data)
├── COMPROVANTES/
│   └── COMPROVANTES_{AAAAMMDD}/         <- source PDFs from Santander
│       ├── COMPROVANTE {DDMMAAAA} PIX.pdf
│       └── COMPROVANTE {DDMMAAAA} BOL.pdf
├── COMPROVANTES_SEPARADOS/
│   └── COMPROVANTES_SEP_{AAAAMMDD}/     <- one PDF per comprovante
└── RELATORIO_CONTAS_PAGAS/
    └── RELATORIO_CONTAS_{AAAAMMDD}/     <- SIENGE report + matching JSON
        ├── RELATORIO_CONTAS_PAGAS_{DDMMAAAA}.pdf
        └── LANCAMENTOS_MATCHED_{DDMMAAAA}.json
```

`SCRIPTS_DIR` (`Path(__file__).parent`) and `BASE_DIR` (`Path.home() / 'QuickAttach'`) are separate constants. When the repo is cloned directly to `~/QuickAttach/`, they point to the same directory.

---

## app.py — Interface gráfica

**Framework:** tkinter (built-in). Invokes scripts as subprocesses (`subprocess.Popen`), captures stdout/stderr line-by-line via `queue.Queue` + `root.after(100)`, displays in log widget.

**Three-step state machine (0→1→2→0):**
1. **Subir Comprovantes** (state 0) → `split_comprovantes.py`; on success enables only "Emitir Relatório"
2. **Emitir Relatório** (state 1) → `sienge_relatorio.py` + `extrair_lancamentos.py` in sequence; on success enables only "Anexar Comprovantes"
3. **Anexar Comprovantes ao SIENGE** (state 2) → `sienge_anexar.py`; on success resets to state 0

The batch date field defaults to today's date (`date.today()`) and is overwritten automatically when the user selects a PDF whose filename contains an 8-digit date (DDMMAAAA).

---

## Etapa 1: Divisão e renomeação de comprovantes

**Script:** `split_comprovantes.py` | **PDF library:** PyMuPDF (text extraction + page splitting)

File naming convention: `COMPROVANTE-{DDMMAAAA}-{VALOR}-{NOME_FANTASIA}.pdf`
- Value: `1608,85` — no `R$`, no thousands separator, comma as decimal
- Name: uppercase, spaces → underscores, accents removed
- Duplicates: `_1DE2`, `_2DE2` suffix when multiple pages share (valor, nome)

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

**Combinations** (`match_combinations`): after the exact pass, each unmatched comprovante is tested against sums of 2+ unmatched lançamentos (DFS over cents, `MAX_SOLUCOES` / `MAX_PASSOS_BUSCA` caps). Candidates must share a significant name token with the comprovante (`STOPWORDS` removed) — except federal retentions (`FAVORECIDOS_FEDERAIS`: Ministério da Fazenda / Previdência, Receita Federal), where any credor is allowed, and municipal ones (`FAVORECIDOS_MUNICIPAIS`: SEFIN/SEMUT, Secretaria Municipal de Finanças/Tributação, Município/Prefeitura de Natal), where only títulos of the credor "Prefeitura Municipal do Natal" are candidates. Auto-associated only when there is exactly one combination, all títulos share the same `cd_cred`, it is neither federal nor municipal and no título is disputed by another comprovante. Everything else goes to `sugestoes` in the JSON and is confirmed by the user in the app's review dialog (`revisar_sugestoes` in app.py), which moves the chosen ones into `pairs`. A comprovante covering several títulos is attached to **all** of them (client decision). With random values and no credor filter, coincidental exact sums are common — keep federal cases confirmation-only.

The exact-value pass does **not** check the credor name: a 1:1 value collision between different credores is matched anyway (and can consume a título that belonged to a combination). See "Melhorias pendentes" below.

**Folha de Pagamento** (`--folha PATH [--folha-valor 45000,00]`, modalidade `FOLHA`): the PDF is **not split**; it is copied whole to `COMPROVANTE-{DDMMAAAA}-{VALOR}-FOLHA_DE_PAGAMENTO.pdf`. The bank statement is usually saved via *Print to PDF*, with **no extractable text**, so `detectar_valor_folha()` takes the total from the file name, then from "Valor Total" in the text, and otherwise the app asks for it. One folha per batch (a new upload replaces the old one).

`match_folha()` only considers títulos whose credor contains "Folha de Pagamento" (withheld from PIX/BOL while a folha PDF is in the batch):
- folha total = título: paired automatically;
- folha total + a subset of PIX sent to people (recipient has a CPF, `_pix_pessoa_fisica`) that have no título = título: **always a suggestion**, never automatic, because the PIX may be unrelated. "All free PIX together" is listed first;
- otherwise: suggestion with the folha alone.

Suggestions carry `extras` (parallel to `opcoes`): the PIX that complete each option. On approval the folha and every PIX are attached to the título.

This repository is public: never put real client data (names, amounts, títulos, PDFs) in code, docs or commit messages.

**Caixa Econômica Federal**: `split_comprovantes.ler_caixa()` recognizes Caixa pages by content (PIX, boleto, and arrecadação such as DARF); anything else is parsed as Santander. The **modality is always the field the user chose** (`--pix` / `--bol`), so a DARF counts as BOL when selected there. Caixa issues one PDF per receipt, without a date in the file name, so `--pix` and `--bol` accept several paths and mix banks. Rules:
- boleto name = razão social of the cedente (fallback: nome fantasia); DARF name = convênio ("Receita Federal do Brasil", which triggers the federal rule);
- PIX whose situação is not EFETIVADA is ignored; the same payment selected twice counts once (`id` = operation code, or hash of the page text);
- a receipt paid on a date other than the batch date is never paired automatically: `match_fora_da_data()` only offers it as a suggestion;
- `DETALHES.json` (next to `MODALIDADES.json`) stores banco, tipo, data and id. File names always use the batch date; a new payment with the same (valor, nome) as an already split one continues the `_XDEY` numbering instead of overwriting it.

**Modalidade** (`--modalidade TODAS` or a comma-separated list, e.g. `PIX,FOLHA`; checkboxes in the app): `split_comprovantes.py` records each file's type in `COMPROVANTES_SEP_{AAAAMMDD}/MODALIDADES.json` (merged across runs; content sniffing is the fallback for older batches). Matching always runs on *all* comprovantes of the batch, so títulos paid by another modality are not offered again; only the output (`pairs`, `sugestoes`, `unmatched_comprovantes`) is filtered.

JSON output:
```json
{
  "modalidade": "TODAS",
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

**Unreleased (on `master` since 2026-12-29, after v1.3.0):** Caixa receipts, several PDFs per modality and modality checkboxes. One real sample of each Caixa layout (PIX, boleto, DARF) parsed and matched to the right título on the real SIENGE (read-only); upload of Caixa receipts not tested.

**Not yet verified on the real SIENGE (released in v1.3.0):** waiting for the Adicionar button, retries and final summary in `sienge_anexar.py` (simulated SIENGE only); upload of the folha PDF; municipal combinations (synthetic data only).

### Conferir o credor também no cruzamento por valor exato (recomendado em 2026-12-26, não implementado)

The user may implement this depending on how v1.2.0 performs with real batches — ask before doing it.

**Problem:** `match()` in `extrair_lancamentos.py` pairs by `liquido` only. With one comprovante and one SIENGE entry of the same value (and in the positional `_XDE Y` branch), the pair is made even when the names have nothing in common. Found in the synthetic test: `COMPROVANTE-...-300,00-FORNECEDOR_B.pdf` was matched to título 3 (FORNECEDOR_A, R$ 300,00), which also broke the FORNECEDOR_A combination A+B+C = R$ 1.500,00 from the client's e-mail. Round values (300,00, 500,00…) repeat across credores, and the client's priority is never attaching to the wrong título.

**Proposal:**
- In `match()`, filter `candidates` with `_is_federal(nome_base) or _credor_compativel(nome_base, l['credor'])` before the exact/positional/name-tiebreak branches.
- Do **not** silently drop value matches that fail the name check: bank receipts use *Nome Fantasia* (BOL) or the PIX recipient name, while SIENGE uses the *razão social*, so legitimate pairs can share no token (e.g. "LOJA X" vs "EMPRESA X SA"). Send them to `sugestoes` with motivo "valor igual, credor com nome diferente", so they're confirmed in the review dialog. Only then let the combination pass consider the remaining títulos.
- Tests: the FORNECEDOR_B R$ 300,00 vs FORNECEDOR_A case must end up as a suggestion (not a pair) and the A+B+C combination must be auto-associated; a Nome Fantasia vs razão social pair must become a suggestion; ordinary matches with a common token must stay automatic.
- Check with a real batch how many extra suggestions this creates — if too many, extend `STOPWORDS`/token rules rather than loosening the check.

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

`login_sienge()` returns `page` so the caller can do `page = login_sienge(page, login, senha)`.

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

Avoid non-ASCII characters in `print()` statements. The Windows console uses cp1252 by default, which cannot encode characters like `→`. Use ASCII alternatives (e.g. `->`) in all user-facing output. The app.py subprocess launcher sets `PYTHONUTF8=1` and `PYTHONIOENCODING=utf-8`, but scripts run directly from the terminal do not have this guarantee.
