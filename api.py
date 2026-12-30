"""Ações chamadas pela interface (interface/app.js). Não depende da janela: ver app.py."""
import json
import os
import re
import subprocess
import sys
import threading
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from config import APP_NOME, pasta_dados

APP_VERSION = '1.5.0'
FROZEN      = getattr(sys, 'frozen', False)  # True no programa instalado (.exe)
SCRIPTS_DIR = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))

# Tipos de documento do SIENGE; os que não estiverem aqui aparecem só com a sigla
TIPOS = {'NF': 'Nota fiscal', 'NFS': 'Nota de serviço', 'REC': 'Recibo', 'FAT': 'Fatura',
         'DAM': 'Guia municipal', 'BO': 'Boleto'}


def script_cmd(name: str, *args: str) -> list:
    """Comando que executa uma etapa em outro processo."""
    if FROZEN:
        return [sys.executable, '--run', name, *args]
    return [sys.executable, str(SCRIPTS_DIR / f'{name}.py'), *args]


def _fmt_valor(v: float) -> str:
    return f'R$ {v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def _nome_comprovante(filename: str) -> str:
    """'COMPROVANTE-CEF-15122026-380,00-FORNECEDOR.pdf' -> 'FORNECEDOR (CEF)'"""
    m = re.fullmatch(r'COMPROVANTE-(?:(CEF|SANT)-)?\d{8}-(.*?)(?:\.pdf)?', filename)
    if not m:
        return filename
    nome = m.group(2).split('-', 1)[-1].replace('_', ' ')
    return f'{nome} ({m.group(1)})' if m.group(1) else nome


def _so_muda_o_banco(a: str, b: str) -> bool:
    """Mesmo valor e nome, um da Caixa e outro do Santander: podem ir para o mesmo título."""
    def partes(f):
        m = re.fullmatch(r'COMPROVANTE-(CEF|SANT)-(.+?)(?:_\d+DE\d+)?\.pdf', f)
        return m.groups() if m else ('', f)
    (banco_a, resto_a), (banco_b, resto_b) = partes(a), partes(b)
    return banco_a != banco_b and resto_a == resto_b


def _br(iso: str) -> str:
    """'2026-12-17' -> '17/12/2026'; '' se a data for inválida."""
    try:
        return datetime.strptime(iso or '', '%Y-%m-%d').strftime('%d/%m/%Y')
    except ValueError:
        return ''


def _iso(br: str) -> str:
    return datetime.strptime(br, '%d/%m/%Y').strftime('%Y-%m-%d')


def _ler_json(path: Path, padrao):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return padrao


def _gravar_json(path: Path, dados) -> None:
    path.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')


def data_dos_arquivos(paths: list) -> str:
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


def ler_valor(texto: str) -> str:
    """'R$ 45.000,00' -> '45000,00'; '' se não for um valor."""
    m = re.fullmatch(r'(?:R\$)?\s*(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{2}))?', (texto or '').strip())
    return f"{m.group(1).replace('.', '')},{m.group(2) or '00'}" if m else ''


def gravar_confirmados(json_path: Path, revisados: list, pares: list) -> None:
    """Guarda as aprovações do lote: extrair_lancamentos.py não oferece esses títulos de novo."""
    path = json_path.with_name(json_path.name.replace('LANCAMENTOS_MATCHED_', 'CONFIRMADOS_'))
    salvos = _ler_json(path, {})
    for c in revisados:
        salvos.pop(c, None)
    for p in pares:
        titulos = salvos.setdefault(p['comprovante'], [])
        if p['lancamento'] not in titulos:
            titulos.append(p['lancamento'])
    _gravar_json(path, salvos)


def aplicar_escolhas(json_path: Path, escolhas: list) -> dict:
    """Move para 'pairs' as sugestões aprovadas. escolhas: índice da opção, ou -1.

    Retorna {'erro': ...} sem gravar nada, ou {'confirmadas': n, 'pares': [...]}.
    """
    data = _ler_json(json_path, {})
    sugestoes = data.get('sugestoes') or []
    if len(escolhas) != len(sugestoes):
        return {'erro': 'A lista de sugestões mudou. Emita o relatório novamente.'}
    usados, comps_usados, novos, n_conf = {}, {}, [], 0
    for s, n in zip(sugestoes, escolhas):
        if not 0 <= n < len(s['opcoes']):
            continue
        extras = s.get('extras') or []
        comps = [s['comprovante']] + [p['comprovante'] for p in (extras[n] if n < len(extras) else [])]
        for c in comps:
            if c in comps_usados:
                return {'erro': f'O comprovante {_nome_comprovante(c)} foi escolhido em duas sugestões: '
                                f'{_nome_comprovante(comps_usados[c])} e {_nome_comprovante(s["comprovante"])}.'}
            comps_usados[c] = s['comprovante']
        for l in s['opcoes'][n]:
            dono = usados.get(l['lancamento'])
            if dono == s['comprovante']:
                continue  # duas parcelas do mesmo título: um anexo basta
            if dono and not _so_muda_o_banco(dono, s['comprovante']):
                return {'erro': f"O título {l['lancamento']} foi escolhido para dois comprovantes: "
                                f'{_nome_comprovante(dono)} e {_nome_comprovante(s["comprovante"])}.'}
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
    _gravar_json(json_path, data)
    gravar_confirmados(json_path, sugeridos, novos)
    return {'confirmadas': n_conf, 'pares': novos}


class Api:
    """Métodos públicos são visíveis no JavaScript como pywebview.api.<nome>()."""

    def __init__(self, aviso: str = ''):
        self._janela = None        # definida em app.py; só para os diálogos de arquivo
        self._aviso = aviso
        self._eventos: list = []
        self._trava = threading.Lock()
        self._proc = None
        self._rodando = ''         # 'comprovantes' | 'notas' | ''
        self._cancelado = False
        self._arquivos: list = []  # {path, tipo, usar, folha, valor, pergunta, atencao}
        self._etapa = 0            # 0 separar | 1 emitir | 2 anexar
        self._lote = ('', '', '')  # (DD/MM/AAAA, DDMMAAAA, AAAAMMDD) do envio atual
        self._pasta_notas = None
        self._pasta_conferida = None   # período pronto para gerar o PDF

    # ── Geral ────────────────────────────────────────────────────────────────

    def inicio(self) -> dict:
        hoje = date.today()
        return {'nome': APP_NOME, 'versao': APP_VERSION, 'aviso': self._aviso,
                'login': self._login(), 'hoje': hoje.isoformat(),
                'fim_semana': (hoje + timedelta(days=6)).isoformat(), 'tipos': TIPOS,
                'comprovantes': self._estado()}

    def eventos(self) -> list:
        with self._trava:
            novos, self._eventos = self._eventos, []
        return novos

    def _evento(self, tipo: str, **dados) -> None:
        with self._trava:
            self._eventos.append({'tipo': tipo, **dados})

    def cancelar(self) -> None:
        """Interrompe a rotina em andamento e fecha o navegador dela."""
        self._cancelado = True
        proc = self._proc
        if proc and proc.poll() is None:
            if sys.platform == 'win32':
                subprocess.run(['taskkill', '/F', '/T', '/PID', str(proc.pid)],
                               capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                proc.terminate()

    def _executar(self, modulo: str, passos: list, ao_terminar) -> dict:
        """Roda os comandos em sequência, em segundo plano. ao_terminar(rc, linhas) -> dict."""
        with self._trava:
            if self._rodando:
                return {'erro': 'Aguarde a rotina em andamento terminar.'}
            self._rodando = modulo
        self._cancelado = False

        def trabalho() -> None:
            linhas, rc = [], 0
            try:
                for cmd in passos:
                    if self._cancelado:
                        rc = 1
                        break
                    env = {**os.environ, 'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8',
                           'PYTHONUNBUFFERED': '1'}
                    self._proc = subprocess.Popen(
                        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                        encoding='utf-8', errors='replace', cwd=str(SCRIPTS_DIR), env=env,
                        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                    for linha in self._proc.stdout:
                        linha = linha.rstrip()
                        linhas.append(linha)
                        self._evento('log', texto=linha)
                        self._sinalizar(linha)
                    rc = self._proc.wait()
                    if rc or self._cancelado:
                        rc = rc or 1
                        break
                resultado = ao_terminar(rc, linhas)
            except Exception as e:
                rc, resultado = 1, {}
                linhas.append(f'ERRO: {type(e).__name__}: {e}')
                self._evento('log', texto=linhas[-1])
            erro = ''
            if self._cancelado:
                erro = 'Rotina interrompida.'
            elif rc:
                erros = [l for l in linhas if re.match(r'\s*ERRO', l)]
                erro = (re.sub(r'^\s*ERRO:?\s*', '', erros[-1]) if erros
                        else 'Algo deu errado. Abra "Detalhes" para ver o que aconteceu.')
            self._proc, self._rodando = None, ''
            self._evento('fim', modulo=modulo, ok=rc == 0, erro=erro, **(resultado or {}))

        threading.Thread(target=trabalho, daemon=True).start()
        return {'ok': True}

    def _pode_fechar(self) -> bool:
        """Evento de fechar a janela: False mantém aberta enquanto uma rotina trabalha."""
        if self._rodando:
            self._evento('alerta', texto='Há uma rotina em andamento. Clique em Parar antes de fechar.')
            return False
        return True

    def _sinalizar(self, linha: str) -> None:
        m = re.match(r'\s*\[(\d+)/(\d+)\]', linha)
        if m:
            self._evento('progresso', feito=int(m.group(1)), total=int(m.group(2)))
        elif re.match(r'\s*ATENÇÃO:', linha):
            self._evento('alerta', texto=re.sub(r'^\s*\S+\s*', '', linha))
        elif 'Login OK' in linha:
            self._evento('login_ok')

    def abrir(self, caminho: str) -> dict:
        """Abre um arquivo ou pasta, somente dentro da pasta de dados do programa."""
        alvo = Path(caminho).resolve()
        if pasta_dados().resolve() not in (alvo, *alvo.parents) or not alvo.exists():
            return {'erro': 'Arquivo não encontrado.'}
        if sys.platform == 'win32':
            os.startfile(str(alvo))
        else:
            subprocess.Popen(['xdg-open', str(alvo)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        return {'ok': True}

    # ── Credenciais ──────────────────────────────────────────────────────────

    @staticmethod
    def _credenciais() -> Path:
        for d in (SCRIPTS_DIR, pasta_dados()):
            if (d / 'sienge_credentials.json').exists():
                return d / 'sienge_credentials.json'
        return pasta_dados() / 'sienge_credentials.json'

    def _login(self) -> str:
        """Só o usuário: a senha nunca é enviada para a tela."""
        return _ler_json(self._credenciais(), {}).get('login', '')

    def salvar_credenciais(self, login: str, senha: str) -> dict:
        login = (login or '').strip()
        if not login or not senha:
            return {'erro': 'Preencha o usuário e a senha.'}
        path = self._credenciais()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'login': login, 'senha': senha}, ensure_ascii=False),
                        encoding='utf-8')
        return {'login': login}

    def _sem_credenciais(self) -> dict:
        return {} if self._login() else {
            'erro': 'Cadastre o usuário e a senha do SIENGE em Configurações.'}

    # ── Comprovantes ─────────────────────────────────────────────────────────

    def _estado(self, **extra) -> dict:
        campos = ('tipo', 'usar', 'pergunta', 'atencao')
        return {'etapa': self._etapa, 'data': _iso(self._lote[0]) if self._lote[0] else '',
                'arquivos': [{'nome': os.path.basename(a['path']), **{c: a[c] for c in campos}}
                             for a in self._arquivos], **extra}

    @staticmethod
    def _descrever_folha(item: dict) -> None:
        item['pergunta'] = '' if item['valor'] else 'valor'
        item['atencao'] = not item['valor']
        item['tipo'] = 'Folha de pagamento, ' + (
            _fmt_valor(float(item['valor'].replace(',', '.'))) if item['valor'] else 'valor não informado')

    def _novo_arquivo(self, path: str) -> dict:
        """Identifica o PDF pelo conteúdo. 'pergunta' diz o que a tela precisa perguntar."""
        from split_comprovantes import detectar_valor_folha, identificar_arquivo
        info = identificar_arquivo(path)
        item = {'path': path, 'usar': True, 'folha': info['folha'], 'valor': '',
                'pergunta': '', 'atencao': False, 'tipo': ''}
        if info['folha']:
            item['valor'] = detectar_valor_folha(path) or ''
            self._descrever_folha(item)
        elif info['contagem']:
            item['tipo'] = ' + '.join(f'{r} ({n})' for r, n in info['contagem'].items())
            if info['ignoradas']:
                item['tipo'] += f" | {info['ignoradas']} pág. não reconhecida(s)"
                item['atencao'] = True
        else:
            motivo = ('Não foi possível abrir' if info['erro'] else
                      'Sem texto legível' if info['sem_texto'] else 'Não reconhecido')
            item.update(usar=False, atencao=True, tipo=f'{motivo}, será ignorado',
                        pergunta='folha' if info['sem_texto'] else '')
        return item

    def adicionar_arquivos(self) -> dict:
        paths = self._escolher(varios=True)
        ja = {a['path'] for a in self._arquivos}
        novos = [p for p in dict.fromkeys(paths) if p not in ja]
        if not novos or self._etapa or self._rodando:
            return self._estado()
        itens = [self._novo_arquivo(p) for p in novos]
        self._arquivos.extend(itens)
        data = data_dos_arquivos([a['path'] for a in itens if a['usar']])
        return self._estado(data_sugerida=_iso(data) if data else '')

    def responder_folha(self, indice: int, sim: bool, valor: str = '') -> dict:
        """Resposta às perguntas 'é a folha?' e 'qual o valor total?'."""
        item = self._arquivos[indice]
        if not sim:
            item['pergunta'] = ''
            return self._estado()
        if not item['folha']:
            from split_comprovantes import detectar_valor_folha
            item.update(folha=True, usar=True, valor=detectar_valor_folha(item['path']) or '')
        if valor:
            item['valor'] = ler_valor(valor)
            if not item['valor']:
                self._descrever_folha(item)
                return self._estado(erro='Valor inválido. Exemplo: 45.000,00')
        self._descrever_folha(item)
        return self._estado()

    def remover_arquivo(self, indice: int) -> dict:
        if not self._etapa and not self._rodando and 0 <= indice < len(self._arquivos):
            self._arquivos.pop(indice)
        return self._estado()

    def recomecar(self) -> dict:
        if not self._rodando:
            self._etapa, self._arquivos = 0, []
            self._lote = ('', '', '')
        return self._estado()

    def separar(self, data_iso: str) -> dict:
        data = _br(data_iso)
        usar = [a for a in self._arquivos if a['usar']]
        folhas = [a for a in usar if a['folha']]
        if not data:
            return {'erro': 'Informe a data do lote, no formato dd/mm/aaaa.'}
        if not usar:
            return {'erro': 'Adicione os PDFs dos comprovantes.' if not self._arquivos
                    else 'Nenhum arquivo da lista foi reconhecido como comprovante.'}
        if len(folhas) > 1:
            return {'erro': 'Só é possível usar uma folha de pagamento por lote. Remova uma delas: '
                            + ', '.join(os.path.basename(a['path']) for a in folhas)}
        d, m, a = data.split('/')
        self._lote = (data, d + m + a, a + m + d)
        cmd = script_cmd('split_comprovantes', '--data-lote', self._lote[1], '--data-pasta', self._lote[2])
        outros = [x['path'] for x in usar if not x['folha']]
        if outros:
            cmd += ['--arquivos', *outros]
        if folhas:
            cmd += ['--folha', folhas[0]['path']]
            if folhas[0]['valor']:
                cmd += ['--folha-valor', folhas[0]['valor']]

        def fim(rc, linhas):
            self._etapa = 0 if rc else 1
            avisos = [re.sub(r'^\s*AVISO:\s*', '', l) for l in linhas if re.match(r'\s*AVISO:', l)]
            m = re.search(r'Concluído: (\d+)', '\n'.join(linhas))
            return {'acao': 'separar', 'avisos': avisos, 'total': int(m.group(1)) if m else 0,
                    'estado': self._estado()}
        return self._executar('comprovantes', [cmd], fim)

    def _json_lote(self) -> Path:
        return (pasta_dados() / 'RELATORIO_CONTAS_PAGAS' / f'RELATORIO_CONTAS_{self._lote[2]}'
                / f'LANCAMENTOS_MATCHED_{self._lote[1]}.json')

    def _cruzamento(self) -> dict:
        """Resultado do cruzamento, pronto para a tela."""
        d = _ler_json(self._json_lote(), {})
        return {
            'automaticos': len({p['comprovante'] for p in d.get('pairs', [])}),
            'sem_titulo': [_nome_comprovante(c) for c in d.get('unmatched_comprovantes', [])],
            'sugestoes': [{
                'nome': _nome_comprovante(s['comprovante']),
                'valor': _fmt_valor(s['valor']) if s.get('valor') is not None else '',
                'motivo': s['motivo'],
                'opcoes': [{
                    'titulos': [{'titulo': l['lancamento'], 'credor': l['credor'],
                                 'valor': _fmt_valor(l['liquido'])} for l in opcao],
                    'extras': [{'nome': _nome_comprovante(p['comprovante']),
                                'valor': _fmt_valor(p['valor'])}
                               for p in ((s.get('extras') or [])[n] if n < len(s.get('extras') or []) else [])],
                } for n, opcao in enumerate(s['opcoes'])],
            } for s in d.get('sugestoes') or []],
        }

    def emitir(self, empresa: str) -> dict:
        if self._etapa != 1:
            return {'erro': 'Separe os comprovantes primeiro.'}
        if self._sem_credenciais():
            return self._sem_credenciais()
        data, lote, pasta = self._lote
        passos = [
            script_cmd('sienge_relatorio', '--data-inicio', data, '--data-fim', data,
                       '--empresa', (empresa or '').strip() or '12', '--data-pasta', pasta),
            script_cmd('extrair_lancamentos', '--data-lote', lote, '--data-pasta', pasta,
                       '--somente-envio'),
        ]

        def fim(rc, linhas):
            self._etapa = 1 if rc else 2
            return {'acao': 'emitir', 'cruzamento': {} if rc else self._cruzamento(),
                    'estado': self._estado()}
        return self._executar('comprovantes', passos, fim)

    def confirmar(self, escolhas: list) -> dict:
        r = aplicar_escolhas(self._json_lote(), [int(n) for n in escolhas])
        return r if 'erro' in r else {**r, 'cruzamento': self._cruzamento()}

    def anexar(self) -> dict:
        if self._etapa != 2:
            return {'erro': 'Emita o relatório primeiro.'}
        d = _ler_json(self._json_lote(), {})
        if d.get('sugestoes'):
            return {'erro': 'Confira as associações sugeridas antes de anexar.'}
        if not d.get('pairs'):
            return {'erro': 'Nenhum comprovante foi associado a um título.'}
        cmd = script_cmd('sienge_anexar', '--data-lote', self._lote[1], '--data-pasta', self._lote[2])

        def fim(rc, linhas):
            texto = '\n'.join(linhas)
            m = re.search(r'Confirmados=(\d+)\s+Sem confirmação=(\d+)\s+Não anexados=(\d+)', texto)
            ok, incertos, falhas = map(int, m.groups()) if m else (0, 0, 0)
            pendentes = [{'titulo': t, 'nome': _nome_comprovante(c.strip()), 'motivo': motivo.strip()}
                         for t, c, motivo in re.findall(
                             r'  Título (\S+)  \|  (.+)\n\s+Motivo: (.*)', texto)]
            self._etapa = 0
            # Com pendências a lista fica, para tentar de novo sem procurar os arquivos
            if m and not rc and not incertos and not falhas:
                self._arquivos = []
                self._lote = ('', '', '')
            return {'acao': 'anexar', 'confirmados': ok, 'incertos': incertos, 'falhas': falhas,
                    'pendentes': pendentes, 'estado': self._estado()}
        return self._executar('comprovantes', [cmd], fim)

    # ── Notas e recibos ──────────────────────────────────────────────────────

    def _periodo(self, pasta: Path, dados: dict) -> dict:
        self._pasta_notas = pasta
        tipos = Counter(t['tipo'] for t in dados['titulos'])
        return {'empresa': dados['empresa'], 'inicio': dados['inicio'], 'fim': dados['fim'],
                'total': len(dados['titulos']),
                'tipos': [{'tipo': t, 'nome': TIPOS.get(t, ''), 'n': n} for t, n in tipos.most_common()]}

    def escolher_relatorio(self) -> dict:
        paths = self._escolher(varios=False)
        if not paths:
            return {}
        from notas_titulos import gravar_titulos
        try:
            return self._periodo(*gravar_titulos(paths[0]))
        except SystemExit as e:
            return {'erro': re.sub(r'^ERRO:\s*', '', str(e))}

    def baixar_notas(self, pedido: dict) -> dict:
        """pedido: {origem: 'sienge' | 'pdf', inicio, fim, empresa, tipos, refazer}"""
        tipos = [t for t in pedido.get('tipos') or [] if re.fullmatch(r'[A-Z0-9?]+', t)]
        if not tipos:
            return {'erro': 'Escolha pelo menos um tipo de documento.'}
        if self._sem_credenciais():
            return self._sem_credenciais()
        if pedido.get('origem') == 'pdf':
            if not self._pasta_notas:
                return {'erro': 'Escolha o PDF do relatório de Contas a Pagar.'}
            args = ['--pasta', str(self._pasta_notas)]
        else:
            inicio, fim = _br(pedido.get('inicio')), _br(pedido.get('fim'))
            if not inicio or not fim:
                return {'erro': 'Informe o período de vencimento, no formato dd/mm/aaaa.'}
            if pedido['inicio'] > pedido['fim']:
                return {'erro': 'A data inicial é maior que a data final.'}
            args = ['--data-inicio', inicio, '--data-fim', fim,
                    '--empresa', (pedido.get('empresa') or '').strip() or '12']
        args += ['--tipos', ','.join(tipos)] + (['--refazer'] if pedido.get('refazer') else [])

        def fim_notas(rc, linhas):
            pasta = next((l[6:] for l in linhas if l.startswith('PASTA=')), '')
            if rc or not pasta:
                return {'acao': 'notas'}
            return {'acao': 'notas', **self._resumo_notas(Path(pasta))}
        return self._executar('notas', [script_cmd('notas_baixar', *args)], fim_notas)

    def gerar_notas(self, formato: str) -> dict:
        """Gera o PDF da última conferência. formato: 'completo' ou 'documentos'."""
        from notas_consolidar import FORMATOS
        pasta = self._pasta_conferida
        if formato not in FORMATOS or not pasta:
            return {'erro': 'Baixe os documentos primeiro.'}

        def fim(rc, linhas):   # com erro também: a tela volta a oferecer as opções
            return {'acao': 'gerar', 'formato': formato, **self._resumo_notas(pasta)}
        return self._executar('notas', [script_cmd('notas_consolidar', '--pasta', str(pasta),
                                                   '--conferido', '--formato', formato)], fim)

    def _resumo_notas(self, pasta: Path) -> dict:
        from notas_consolidar import RESUMO, detalhar
        r = _ler_json(pasta / RESUMO, {})
        self._pasta_conferida = pasta
        return {
            'pdfs': r['pdfs'], 'pasta': str(pasta), 'retiradas': r['retiradas'],
            'contagem': r['contagem'],
            'pendentes': [{'titulo': t['titulo'], 'documento': f"{t['tipo']} {t['numero']}",
                           'credor': t['credor'], 'valor': _fmt_valor(t['valor']),
                           'situacao': t['situacao'], 'detalhe': detalhar(t)}
                          for t in r['titulos'] if t['situacao'] != 'OK'],
        }

    def _escolher(self, varios: bool) -> list:
        """Diálogo de arquivos do sistema (substituído nos testes)."""
        import webview
        return list(self._janela.create_file_dialog(
            webview.FileDialog.OPEN, allow_multiple=varios,
            file_types=('Arquivos PDF (*.pdf)', 'Todos os arquivos (*.*)')) or [])
