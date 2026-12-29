#!/usr/bin/env python3
"""Interface gráfica QuickAttach — anexo de comprovantes no SIENGE."""

import importlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
import traceback
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

APP_VERSION = '1.3.0'
FROZEN      = getattr(sys, 'frozen', False)  # True quando empacotado (QuickAttach.exe)
SCRIPTS_DIR = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))  # onde estão os .py
BASE_DIR    = Path.home() / 'QuickAttach'   # pasta de dados do usuário
PYTHON = sys.executable
SCRIPTS = ('split_comprovantes', 'sienge_relatorio', 'extrair_lancamentos', 'sienge_anexar')

_log_q: queue.Queue = queue.Queue()
_arquivos: list = []     # PDFs da lista: {path, tipo, usar, folha, valor}

# Widget refs (preenchidos por build_ui)
root: tk.Tk = None
btn_subir: ttk.Button = None
btn_relatorio: ttk.Button = None
btn_anexar: ttk.Button = None
date_entry: ttk.Entry = None
empresa_entry: ttk.Entry = None
arquivos_tree: ttk.Treeview = None
btns_arquivos: list = []   # Adicionar / Remover / Limpar
log_text: scrolledtext.ScrolledText = None
status_var: tk.StringVar = None


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

def ensure_dirs() -> None:
    for sub in ('', 'COMPROVANTES', 'COMPROVANTES_SEPARADOS', 'RELATORIO_CONTAS_PAGAS'):
        (BASE_DIR / sub).mkdir(parents=True, exist_ok=True)


def _credentials_path():
    for d in (SCRIPTS_DIR, BASE_DIR):
        p = d / 'sienge_credentials.json'
        if p.exists():
            return p
    return None


def edit_credentials(required: bool = False) -> None:
    """Pede login/senha do SIENGE e grava em BASE_DIR/sienge_credentials.json."""
    current = {}
    path = _credentials_path()
    if path:
        try:
            current = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            pass
    login = simpledialog.askstring('Credenciais SIENGE', 'Usuário do SIENGE:',
                                   initialvalue=current.get('login', ''), parent=root)
    if not login:
        if required:
            messagebox.showwarning('Credenciais SIENGE',
                                   'Sem credenciais as etapas 2 e 3 não funcionam.\n'
                                   'Use o botão "Credenciais…" para cadastrar.')
        return
    senha = simpledialog.askstring('Credenciais SIENGE', 'Senha do SIENGE:', show='*', parent=root)
    if not senha:
        return
    target = path or (BASE_DIR / 'sienge_credentials.json')
    target.write_text(json.dumps({'login': login.strip(), 'senha': senha}, ensure_ascii=False),
                      encoding='utf-8')
    _append_log(f'Credenciais salvas em {target}')


def _ensure_credentials() -> None:
    if not _credentials_path():
        edit_credentials(required=True)


def _script_cmd(name: str, *args: str) -> list:
    """Comando para executar uma etapa do pipeline como subprocesso."""
    if FROZEN:
        return [sys.executable, '--run', name, *args]
    return [PYTHON, str(SCRIPTS_DIR / f'{name}.py'), *args]


def _run_script(name: str, args: list) -> None:
    """Modo '--run': executa main() de uma etapa dentro do QuickAttach.exe."""
    if name not in SCRIPTS:
        raise SystemExit(f'Etapa desconhecida: {name}')
    if sys.stdout is None:
        sys.stdout = sys.stderr = open(os.devnull, 'w')
    else:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
        sys.stderr = sys.stdout
    sys.argv = [name, *args]
    try:
        importlib.import_module(name).main()
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code)
            sys.exit(1)
        raise
    except Exception:
        # Sem isto o .exe abre a janela "Unhandled exception in script"
        traceback.print_exc()
        sys.exit(1)


def _selftest() -> None:
    """Modo '--selftest': confere dependências e abertura do navegador."""
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    for name in SCRIPTS:
        importlib.import_module(name)
        print(f'OK import {name}')
    from playwright.sync_api import sync_playwright
    from navegador import launch_browser
    with sync_playwright() as p:
        browser = launch_browser(p, headless=True)
        page = browser.new_page()
        page.set_content('<p>ok</p>')
        print(f'OK navegador: {page.inner_text("p")}')
        browser.close()
    print('SELFTEST OK')


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_date(s: str):
    """'20/04/2026' → ('20042026', '20260420') ou (None, None) se inválida."""
    m = re.match(r'^(\d{2})/(\d{2})/(\d{4})$', s.strip())
    if not m:
        return None, None
    dd, mm, yyyy = m.group(1), m.group(2), m.group(3)
    return dd + mm + yyyy, yyyy + mm + dd


def _apply_state(state: int) -> None:
    """Aplica o estado do pipeline aos botões de ação.

    0 — inicial / após anexação : Subir=ON  Emitir=OFF Anexar=OFF
    1 — após upload              : Subir=OFF Emitir=ON  Anexar=OFF
    2 — após relatório           : Subir=OFF Emitir=OFF Anexar=ON
    """
    configs = {
        0: ('normal',   'disabled', 'disabled'),
        1: ('disabled', 'normal',   'disabled'),
        2: ('disabled', 'disabled', 'normal'),
    }
    s, r, a = configs.get(state, configs[0])
    if btn_subir:     btn_subir.configure(state=s)
    if btn_relatorio: btn_relatorio.configure(state=r)
    if btn_anexar:    btn_anexar.configure(state=a)
    for btn in btns_arquivos:   # a lista só muda antes do envio
        btn.configure(state=s)


def _disable_all() -> None:
    for btn in (btn_subir, btn_relatorio, btn_anexar, *btns_arquivos):
        if btn:
            btn.configure(state='disabled')


def _append_log(text: str) -> None:
    log_text.configure(state='normal')
    log_text.insert('end', text + '\n')
    log_text.see('end')
    log_text.configure(state='disabled')


def _poll_queue() -> None:
    try:
        while True:
            item = _log_q.get_nowait()
            if isinstance(item, tuple) and item[0] == 'DONE':
                rc, callback = item[1], item[2]
                status_var.set('Concluído.' if rc == 0 else f'Erro (código {rc}).')
                if callback:
                    callback(rc)
            else:
                _append_log(str(item))
    except queue.Empty:
        pass
    root.after(100, _poll_queue)


def clear_log() -> None:
    log_text.configure(state='normal')
    log_text.delete('1.0', 'end')
    log_text.configure(state='disabled')
    status_var.set('Pronto.')


def _run_chain(steps: list[list], label: str, on_complete=None) -> None:
    """Executa uma lista de comandos sequencialmente numa thread em background.

    Posta linhas de saída no _log_q. Ao final, posta ('DONE', returncode, on_complete).
    """
    _disable_all()
    status_var.set(f'Executando: {label}…')

    def _worker() -> None:
        final_rc = 0
        for i, cmd in enumerate(steps):
            display = ' '.join(os.path.basename(c) if os.sep in c else c for c in cmd)
            _log_q.put(f'\n>>> {display}\n')
            env = os.environ.copy()
            env['PYTHONUTF8'] = '1'
            env['PYTHONIOENCODING'] = 'utf-8'
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                cwd=str(SCRIPTS_DIR),
                env=env,
            )
            for line in proc.stdout:
                _log_q.put(line.rstrip())
            proc.wait()
            final_rc = proc.returncode
            if final_rc != 0:
                _log_q.put(f'\n[ERRO no passo {i + 1} — código {final_rc}]')
                break
        _log_q.put(('DONE', final_rc, on_complete))

    threading.Thread(target=_worker, daemon=True).start()


# ---------------------------------------------------------------------------
# Acções dos botões
# ---------------------------------------------------------------------------

def _obter_valor_folha(path: str) -> str:
    """Total da folha pelo nome/texto do PDF; se não achar, pergunta ao usuário."""
    from split_comprovantes import detectar_valor_folha
    valor = detectar_valor_folha(path)
    aviso = ''
    while not valor:
        resp = simpledialog.askstring(
            'Valor total da folha',
            f'{aviso}Informe o "Valor Total" que aparece no comprovante da folha\n'
            '(ex: 45.000,00). Ele é usado para encontrar o título no SIENGE.', parent=root)
        if not resp:
            return ''
        m = re.fullmatch(r'(?:R\$)?\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?', resp.strip())
        if m:
            valor = f"{m.group(1).replace('.', '')},{m.group(2) or '00'}"
        aviso = 'Valor inválido.\n\n'
    return valor


def _data_dos_arquivos(paths: list) -> str:
    """Data (DD/MM/AAAA) pelo nome dos arquivos (DDMMAAAA) ou pelo conteúdo (Caixa)."""
    for path in paths:
        m = re.search(r'(?<!\d)(\d{2})(\d{2})(20\d{2})(?!\d)', os.path.basename(path))
        if m:
            dd, mm, yyyy = m.groups()
            try:
                date(int(yyyy), int(mm), int(dd))
                return f'{dd}/{mm}/{yyyy}'
            except ValueError:
                pass   # 8 dígitos que não são uma data
    from split_comprovantes import detectar_data_caixa
    for path in paths:
        d = detectar_data_caixa(path)
        if d:
            return f'{d[:2]}/{d[2:4]}/{d[4:]}'
    return ''


def _novo_arquivo(path: str) -> dict:
    """Identifica o PDF pelo conteúdo; pergunta só quando ele não tem texto legível."""
    from split_comprovantes import identificar_arquivo
    info = identificar_arquivo(path)
    item = {'path': path, 'usar': True, 'folha': info['folha'], 'valor': ''}
    if info['sem_texto']:
        item['folha'] = messagebox.askyesno(
            'Arquivo sem texto legível',
            f'Não foi possível ler o conteúdo de:\n{os.path.basename(path)}\n\n'
            'Este arquivo é a folha de pagamento?', parent=root)
    if item['folha']:
        item['valor'] = _obter_valor_folha(path)
        valor = _fmt_valor(float(item['valor'].replace(',', '.'))) if item['valor'] else 'valor não informado'
        item['tipo'] = f'Folha de pagamento, {valor}'
    elif info['contagem']:
        item['tipo'] = ' + '.join(f'{r} ({n})' for r, n in info['contagem'].items())
        if info['ignoradas']:
            item['tipo'] += f" | {info['ignoradas']} pág. não reconhecida(s)"
    else:
        item['usar'] = False
        motivo = ('Não foi possível abrir' if info['erro'] else
                  'Sem texto legível' if info['sem_texto'] else 'Não reconhecido')
        item['tipo'] = f'{motivo}, será ignorado'
    return item


def _mostrar_arquivos() -> None:
    arquivos_tree.delete(*arquivos_tree.get_children())
    for i, a in enumerate(_arquivos):
        atencao = not a['usar'] or 'não reconhecida' in a['tipo'] or 'não informado' in a['tipo']
        arquivos_tree.insert('', 'end', iid=str(i), tags=('atencao',) if atencao else (),
                             values=(os.path.basename(a['path']), a['tipo']))


def adicionar_arquivos() -> None:
    paths = filedialog.askopenfilenames(
        title='Adicionar comprovantes (PIX, boletos, DARF, folha de pagamento)',
        filetypes=[('PDF', '*.pdf'), ('Todos os ficheiros', '*.*')],
        initialdir=str(BASE_DIR))
    ja_na_lista = {a['path'] for a in _arquivos}
    novos = [p for p in dict.fromkeys(paths) if p not in ja_na_lista]
    if not novos:
        return
    havia = any(a['usar'] for a in _arquivos)
    itens = [_novo_arquivo(p) for p in novos]
    _arquivos.extend(itens)
    _mostrar_arquivos()
    data = _data_dos_arquivos([a['path'] for a in itens if a['usar']])
    if data:
        anterior = date_entry.get().strip()
        if data != anterior and havia:
            _append_log(f'  Obs.: a data do lote mudou de {anterior} para {data} por causa dos '
                        'arquivos adicionados. Confira antes de continuar.')
        date_entry.delete(0, 'end')
        date_entry.insert(0, data)


def remover_arquivos() -> None:
    marcados = {int(i) for i in arquivos_tree.selection()}
    if not marcados:
        messagebox.showinfo('Remover', 'Clique no arquivo que deseja remover da lista.', parent=root)
        return
    _arquivos[:] = [a for i, a in enumerate(_arquivos) if i not in marcados]
    _mostrar_arquivos()


def limpar_arquivos() -> None:
    _arquivos.clear()
    _mostrar_arquivos()


def _matched_json(data_lote: str, data_pasta: str) -> Path:
    return (BASE_DIR / 'RELATORIO_CONTAS_PAGAS' / f'RELATORIO_CONTAS_{data_pasta}'
            / f'LANCAMENTOS_MATCHED_{data_lote}.json')


def _fmt_valor(v: float) -> str:
    return f'R$ {v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def subir_comprovantes() -> None:
    date_str = date_entry.get().strip()
    data_lote, data_pasta = _parse_date(date_str)
    if not data_lote:
        messagebox.showerror('Data inválida', 'Use o formato DD/MM/AAAA  (ex: 20/04/2026).')
        return
    usar = [a for a in _arquivos if a['usar']]
    folhas = [a for a in usar if a['folha']]
    if not usar:
        messagebox.showerror('Sem arquivo', 'Adicione à lista os PDFs dos comprovantes.' if not _arquivos
                             else 'Nenhum arquivo da lista foi reconhecido como comprovante.')
        return
    if len(folhas) > 1:
        messagebox.showerror(
            'Mais de uma folha', 'Só é possível usar uma folha de pagamento por lote. '
            'Remova da lista a que não deve ser usada:\n\n'
            + '\n'.join(os.path.basename(a['path']) for a in folhas))
        return

    cmd = _script_cmd('split_comprovantes', '--data-lote', data_lote, '--data-pasta', data_pasta)
    outros = [a['path'] for a in usar if not a['folha']]
    if outros:
        cmd += ['--arquivos', *outros]
    if folhas:
        cmd += ['--folha', folhas[0]['path']]
        if folhas[0]['valor']:
            cmd += ['--folha-valor', folhas[0]['valor']]

    _append_log(f'=== Subir Comprovantes — {date_str} ===')
    for a in _arquivos:
        _append_log(f"  {os.path.basename(a['path'])}: {a['tipo']}")
    _run_chain([cmd], 'Subir Comprovantes',
               on_complete=lambda rc: _apply_state(1 if rc == 0 else 0))


def emitir_relatorio() -> None:
    date_str = date_entry.get().strip()
    data_lote, data_pasta = _parse_date(date_str)
    if not data_lote:
        messagebox.showerror('Data inválida', 'Use o formato DD/MM/AAAA  (ex: 20/04/2026).')
        return
    empresa = empresa_entry.get().strip() or '12'

    cmd_rel = _script_cmd(
        'sienge_relatorio',
        '--data-inicio', date_str,
        '--data-fim', date_str,
        '--empresa', empresa,
        '--data-pasta', data_pasta,
    )
    cmd_ext = _script_cmd(
        'extrair_lancamentos',
        '--data-lote', data_lote,
        '--data-pasta', data_pasta,
        '--somente-envio',
    )

    def _done(rc: int) -> None:
        if rc == 0:
            revisar_sugestoes(_matched_json(data_lote, data_pasta))
        _apply_state(2 if rc == 0 else 1)

    _append_log(f'=== Emitir Relatório + Matching — {date_str} ===')
    _run_chain([cmd_rel, cmd_ext], 'Emitir Relatório', on_complete=_done)


def _extras(sugestao: dict, n: int) -> list:
    """Comprovantes que completam a opção n (folha + PIX); vazio nas demais sugestões."""
    extras = sugestao.get('extras') or []
    return extras[n] if n < len(extras) else []


def _nome_comprovante(filename: str) -> str:
    return filename.removesuffix('.pdf').split('-', 3)[-1].replace('_', ' ')


def _gravar_confirmados(json_path: Path, revisados: list, pares: list) -> None:
    """Guarda as aprovações do lote: extrair_lancamentos.py não oferece esses títulos de novo."""
    path = json_path.with_name(json_path.name.replace('LANCAMENTOS_MATCHED_', 'CONFIRMADOS_'))
    try:
        salvos = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        salvos = {}
    for c in revisados:
        salvos.pop(c, None)
    for p in pares:
        titulos = salvos.setdefault(p['comprovante'], [])
        if p['lancamento'] not in titulos:
            titulos.append(p['lancamento'])
    path.write_text(json.dumps(salvos, ensure_ascii=False, indent=2), encoding='utf-8')


def revisar_sugestoes(json_path: Path) -> None:
    """Mostra as combinações sugeridas e grava no JSON só as confirmadas."""
    try:
        data = json.loads(json_path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as e:
        _append_log(f'AVISO: não foi possível ler {json_path.name}: {e}')
        return
    sugestoes = data.get('sugestoes') or []
    if not sugestoes:
        return

    win = tk.Toplevel(root)
    win.title('Conferir associações sugeridas')
    win.geometry('820x560')
    win.transient(root)
    win.grab_set()

    ttk.Label(
        win, padding='12 10 12 4', justify='left', font=('Helvetica', 9), wraplength=780,
        text='Estes comprovantes podem corresponder aos títulos abaixo, mas precisam de conferência. '
             'Escolha a opção correta de cada um, ou "Não associar". '
             'Cada comprovante da opção será anexado em todos os títulos dela.',
    ).pack(fill='x')

    outer = ttk.Frame(win)
    outer.pack(fill='both', expand=True, padx=12)
    canvas = tk.Canvas(outer, bg='#ecf0f1', highlightthickness=0)
    scroll = ttk.Scrollbar(outer, orient='vertical', command=canvas.yview)
    body = ttk.Frame(canvas)
    body.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.create_window((0, 0), window=body, anchor='nw')
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side='left', fill='both', expand=True)
    scroll.pack(side='right', fill='y')

    def rolar(event) -> None:
        passo = -1 if event.num == 4 or event.delta > 0 else 1
        canvas.yview_scroll(passo * 3, 'units')

    for evento in ('<MouseWheel>', '<Button-4>', '<Button-5>'):   # Windows | Linux
        win.bind(evento, rolar)

    escolhas = []
    for s in sugestoes:
        box = ttk.LabelFrame(body, padding='8 4',
                             text=s['comprovante'] + (
                                 '' if s['valor'] is None else f"  —  {_fmt_valor(s['valor'])}"))
        box.pack(fill='x', pady=4, padx=2)
        ttk.Label(box, text=s['motivo'], foreground='#c0392b',
                  font=('Helvetica', 9, 'italic')).pack(anchor='w')
        var = tk.IntVar(value=-1)
        for n, opcao in enumerate(s['opcoes']):
            linhas = '\n'.join(f"      título {l['lancamento']}  {_fmt_valor(l['liquido']):>14}   {l['credor']}"
                               for l in opcao)
            extras = _extras(s, n)
            if extras:
                linhas += f"\n      =  {_fmt_valor(s['valor']):>14}   folha de pagamento"
                linhas += ''.join(f"\n      + {_fmt_valor(p['valor']):>14}   PIX {_nome_comprovante(p['comprovante'])}"
                                  for p in extras)
            ttk.Radiobutton(box, variable=var, value=n,
                            text=f'Opção {n + 1}:\n{linhas}').pack(anchor='w', pady=2)
        ttk.Radiobutton(box, variable=var, value=-1, text='Não associar').pack(anchor='w', pady=2)
        escolhas.append(var)

    def confirmar() -> None:
        usados, comps_usados, novos = {}, {}, []
        n_conf = 0
        for s, var in zip(sugestoes, escolhas):
            n = var.get()
            if n < 0:
                continue
            comps = [s['comprovante']] + [p['comprovante'] for p in _extras(s, n)]
            for c in comps:
                if c in comps_usados:
                    messagebox.showerror(
                        'Comprovante repetido',
                        f"O comprovante {c} foi escolhido em duas sugestões:\n"
                        f"{comps_usados[c]}\n{s['comprovante']}", parent=win)
                    return
                comps_usados[c] = s['comprovante']
            for l in s['opcoes'][n]:
                dono = usados.get(l['lancamento'])
                if dono == s['comprovante']:
                    continue  # duas parcelas do mesmo título: um anexo basta
                if dono:
                    messagebox.showerror(
                        'Título repetido',
                        f"O título {l['lancamento']} foi escolhido para dois comprovantes:\n"
                        f"{usados[l['lancamento']]}\n{s['comprovante']}", parent=win)
                    return
                usados[l['lancamento']] = s['comprovante']
                novos += [{'comprovante': c, 'lancamento': l['lancamento']} for c in comps]
            n_conf += 1

        data['pairs'].extend(novos)
        sugeridos = [c for s in sugestoes for c in
                     [s['comprovante']] + [p['comprovante'] for e in s.get('extras', []) for p in e]]
        data['unmatched_comprovantes'] = [
            c for c in dict.fromkeys(data.get('unmatched_comprovantes', []) + sugeridos)
            if c not in comps_usados]
        data['sugestoes'] = []
        data['unmatched_lancamentos'] = [l for l in data.get('unmatched_lancamentos', [])
                                         if l['lancamento'] not in usados]
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        _gravar_confirmados(json_path, sugeridos, novos)
        _append_log(f'\nConferência: {n_conf} de {len(sugestoes)} sugestões confirmadas '
                    f'({len(novos)} pares adicionados).')
        for p in novos:
            _append_log(f"  {p['comprovante']} -> {p['lancamento']}")
        win.destroy()

    def nenhuma() -> None:
        for var in escolhas:
            var.set(-1)
        confirmar()

    btns = ttk.Frame(win, padding='12 8')
    btns.pack(fill='x')
    ttk.Button(btns, text='Confirmar', style='Action.TButton', command=confirmar).pack(side='right')
    ttk.Button(btns, text='Não associar nenhuma', command=nenhuma).pack(side='right', padx=8)
    win.protocol('WM_DELETE_WINDOW', nenhuma)
    root.wait_window(win)


def anexar_comprovantes() -> None:
    date_str = date_entry.get().strip()
    data_lote, data_pasta = _parse_date(date_str)
    if not data_lote:
        messagebox.showerror('Data inválida', 'Use o formato DD/MM/AAAA  (ex: 20/04/2026).')
        return

    cmd = _script_cmd(
        'sienge_anexar',
        '--data-lote', data_lote,
        '--data-pasta', data_pasta,
    )

    def _done(rc: int) -> None:
        _apply_state(0)
        if rc == 0:
            limpar_arquivos()   # o próximo lote começa com a lista vazia

    _append_log(f'=== Anexar Comprovantes — {date_str} ===')
    _run_chain([cmd], 'Anexar Comprovantes', on_complete=_done)


# ---------------------------------------------------------------------------
# Construção da interface
# ---------------------------------------------------------------------------

def build_ui() -> tk.Tk:
    global root, btn_subir, btn_relatorio, btn_anexar
    global date_entry, empresa_entry, arquivos_tree
    global log_text, status_var

    root = tk.Tk()
    root.title('QuickAttach')
    root.geometry(f'880x{max(600, min(860, root.winfo_screenheight() - 90))}')
    root.resizable(True, True)
    root.configure(bg='#ecf0f1')
    ico = SCRIPTS_DIR / 'quickattach.ico'
    if sys.platform == 'win32' and ico.exists():
        try:
            root.iconbitmap(str(ico))
        except tk.TclError:
            pass

    style = ttk.Style()
    style.theme_use('clam')
    style.configure('TLabelframe', background='#ecf0f1')
    style.configure('TLabelframe.Label', background='#ecf0f1', font=('Helvetica', 9, 'bold'))
    style.configure('TFrame', background='#ecf0f1')
    style.configure('TLabel', background='#ecf0f1')
    style.configure('TButton', font=('Helvetica', 9))
    style.configure('Action.TButton', font=('Helvetica', 10, 'bold'), padding=6)

    status_var = tk.StringVar(value='Pronto.')

    # ── Cabeçalho ────────────────────────────────────────────────────────────
    hdr = ttk.Frame(root, padding='12 10 12 6')
    hdr.pack(fill='x')
    ttk.Label(hdr, text='QuickAttach', font=('Helvetica', 17, 'bold'),
              foreground='#2c3e50').pack(side='left')
    ttk.Label(hdr, text='— Anexação automática de comprovantes no SIENGE',
              font=('Helvetica', 11), foreground='#7f8c8d').pack(side='left', padx=8)
    ttk.Button(hdr, text='Credenciais…', command=edit_credentials).pack(side='right')
    ttk.Separator(root, orient='horizontal').pack(fill='x', padx=12)

    # ── Configuração do lote ─────────────────────────────────────────────────
    cfg = ttk.LabelFrame(root, text='Configuração do Lote', padding='10 6')
    cfg.pack(fill='x', padx=12, pady=8)

    ttk.Label(cfg, text='Data do lote (DD/MM/AAAA):').grid(row=0, column=0, sticky='w', padx=4)
    date_entry = ttk.Entry(cfg, width=14, font=('Helvetica', 10))
    date_entry.insert(0, date.today().strftime('%d/%m/%Y'))
    date_entry.grid(row=0, column=1, padx=4)

    ttk.Label(cfg, text='Empresa (código):').grid(row=0, column=2, sticky='w', padx=(20, 4))
    empresa_entry = ttk.Entry(cfg, width=8, font=('Helvetica', 10))
    empresa_entry.insert(0, '12')
    empresa_entry.grid(row=0, column=3, padx=4)

    # ── Área em duas colunas ─────────────────────────────────────────────────
    cols = ttk.Frame(root, padding='8 0')
    cols.pack(fill='x', padx=12, pady=4)
    cols.columnconfigure(0, weight=1)

    # ── Coluna 1: Subir Comprovantes ─────────────────────────────────────────
    cf = ttk.LabelFrame(cols, text='1. Subir Comprovantes', padding='10 8')
    cf.grid(row=0, column=0, sticky='nsew', padx=(0, 6))

    ttk.Label(
        cf,
        text='⚠  Adicione comprovantes de uma única data. O tipo de cada PDF\n'
             '    (PIX, boleto, DARF, folha) é identificado automaticamente.',
        foreground='#c0392b', justify='left', font=('Helvetica', 9),
    ).pack(anchor='w', pady=(0, 6))

    lista = ttk.Frame(cf)
    lista.pack(fill='both', expand=True)
    arquivos_tree = ttk.Treeview(lista, columns=('arquivo', 'tipo'), show='headings', height=5)
    arquivos_tree.heading('arquivo', text='Arquivo', anchor='w')
    arquivos_tree.heading('tipo', text='Tipo identificado', anchor='w')
    arquivos_tree.column('arquivo', width=270)
    arquivos_tree.column('tipo', width=270)
    arquivos_tree.tag_configure('atencao', foreground='#c0392b')
    barra = ttk.Scrollbar(lista, orient='vertical', command=arquivos_tree.yview)
    arquivos_tree.configure(yscrollcommand=barra.set)
    arquivos_tree.pack(side='left', fill='both', expand=True)
    barra.pack(side='right', fill='y')

    linha = ttk.Frame(cf)
    linha.pack(fill='x', pady=(6, 0))
    btns_arquivos.clear()
    for texto, comando in (('Adicionar PDFs…', adicionar_arquivos), ('Remover', remover_arquivos),
                           ('Limpar', limpar_arquivos)):
        btn = ttk.Button(linha, text=texto, command=comando)
        btn.pack(side='left', padx=(0, 6))
        btns_arquivos.append(btn)

    btn_subir = ttk.Button(cf, text='Subir Comprovantes', style='Action.TButton',
                           command=subir_comprovantes)
    btn_subir.pack(pady=(12, 2), fill='x')

    # ── Coluna 2: Relatório de Contas Pagas ──────────────────────────────────
    rf = ttk.LabelFrame(cols, text='2. Relatório de Contas Pagas', padding='10 8')
    rf.grid(row=0, column=1, sticky='nsew')

    ttk.Label(
        rf,
        text='Acessa o SIENGE, gera o relatório\n'
             '"Contas Pagas" (PDF) e cria\n'
             'automaticamente o arquivo de\n'
             'matching (JSON) para o lote.',
        foreground='#555', justify='left', font=('Helvetica', 9),
    ).pack(anchor='w', pady=(0, 14))

    btn_relatorio = ttk.Button(rf, text='Emitir Relatório', style='Action.TButton',
                               command=emitir_relatorio)
    btn_relatorio.pack(fill='x')

    # ── Upload SIENGE ────────────────────────────────────────────────────────
    uf = ttk.LabelFrame(root, text='3. Upload SIENGE', padding='10 8')
    uf.pack(fill='x', padx=12, pady=4)

    ttk.Label(
        uf,
        text='Navega até cada lançamento no SIENGE e faz o upload do comprovante correspondente na aba Anexos.',
        foreground='#555', font=('Helvetica', 9),
    ).pack(anchor='w', pady=(0, 8))

    btn_anexar = ttk.Button(uf, text='Anexar Comprovantes ao SIENGE', style='Action.TButton',
                            command=anexar_comprovantes)
    btn_anexar.pack(anchor='w')

    # ── Log de execução ──────────────────────────────────────────────────────
    lf = ttk.LabelFrame(root, text='Log de execução', padding='6')
    lf.pack(fill='both', expand=True, padx=12, pady=(4, 10))

    lhdr = ttk.Frame(lf)
    lhdr.pack(fill='x', pady=(0, 4))
    ttk.Label(lhdr, textvariable=status_var, foreground='#2980b9',
              font=('Helvetica', 9, 'italic')).pack(side='left')
    ttk.Button(lhdr, text='Limpar', command=clear_log, width=8).pack(side='right')

    log_text = scrolledtext.ScrolledText(
        lf, state='disabled', font=('Courier', 9),
        bg='#1e1e1e', fg='#d4d4d4', wrap='none',
        insertbackground='white', relief='flat',
    )
    log_text.pack(fill='both', expand=True)

    ttk.Separator(root).pack(fill='x')
    ttk.Label(root, text=f'QuickAttach v{APP_VERSION}', font=('Helvetica', 8),
              foreground='#aaa').pack(side='right', padx=10, pady=3)

    _apply_state(0)
    root.after(100, _poll_queue)
    root.after(300, _ensure_credentials)
    return root


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--run':
        _run_script(sys.argv[2], sys.argv[3:])
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == '--selftest':
        _selftest()
        sys.exit(0)
    ensure_dirs()
    build_ui()
    root.mainloop()
