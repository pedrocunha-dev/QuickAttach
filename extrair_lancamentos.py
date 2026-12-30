"""Etapa 5: Extrair lançamentos do RELATORIO_CONTAS_PAGAS e cruzar com comprovantes."""

import argparse
import json
import re
import unicodedata
from pathlib import Path

import pdfplumber

from config import pasta_dados

BASE_DIR = pasta_dados()
DATA_PASTA = '20260420'    # AAAAMMDD
DATA_LOTE = '20042026'
COMPROVANTES_DIR = BASE_DIR / 'COMPROVANTES_SEPARADOS' / f'COMPROVANTES_SEP_{DATA_PASTA}'
RELATORIO_PDF = (BASE_DIR / 'RELATORIO_CONTAS_PAGAS' / f'RELATORIO_CONTAS_{DATA_PASTA}'
                 / f'RELATORIO_CONTAS_PAGAS_{DATA_LOTE}.pdf')
OUTPUT_JSON = (BASE_DIR / 'RELATORIO_CONTAS_PAGAS' / f'RELATORIO_CONTAS_{DATA_PASTA}'
               / f'LANCAMENTOS_MATCHED_{DATA_LOTE}.json')
MODALIDADES_FILE = 'MODALIDADES.json'   # gravados por split_comprovantes.py
DETALHES_FILE = 'DETALHES.json'         # banco, tipo e data de pagamento
ENVIO_FILE = 'ENVIO_ATUAL.json'         # comprovantes do último envio

# Favorecidos de retenções federais: o credor do título pode ser outro
FAVORECIDOS_FEDERAIS = ('MINISTERIO_DA_FAZENDA', 'MINISTERIO_DA_PREVIDENCIA', 'RECEITA_FEDERAL')

# Retenções/tributos municipais: o comprovante traz a secretaria ou o município, e o
# título no SIENGE fica sempre no credor "Prefeitura Municipal do Natal"
FAVORECIDOS_MUNICIPAIS = re.compile(
    r'SECRETARIA_MUNICIPAL_DE_(FINANCAS|TRIBUTACAO)|(^|_)(SEFIN|SEMUT)(_|$)'
    r'|(PREFEITURA(_MUNICIPAL)?|MUNICIPIO)_D[EO]_NATAL')
CREDOR_MUNICIPAL = re.compile(r'PREFEITURA_MUNICIPAL_D[EO]_NATAL')

# FGTS é pago à Caixa: o comprovante traz o banco e o título, "FGTS"
FAVORECIDOS_CAIXA = re.compile(r'^CEF(_|$)|CAIXA_ECONOMICA')
CREDOR_FGTS = re.compile(r'(^|_)FGTS(_|$)')

# PDF da folha (gravado inteiro por split_comprovantes.py; valor no nome é opcional) e
# trecho do credor que identifica os títulos de folha no SIENGE
FOLHA_NOME = 'FOLHA_DE_PAGAMENTO'
FOLHA_CREDOR = 'FOLHA_DE_PAG'

# Palavras ignoradas ao comparar nome do comprovante com o credor
STOPWORDS = {
    'LTDA', 'ME', 'EPP', 'EIRELI', 'SA', 'S/A', 'MEI', 'CIA', 'DE', 'DA', 'DO', 'DAS', 'DOS',
    'E', 'EM', 'COMERCIO', 'SERVICOS', 'INDUSTRIA', 'INDUSTRIAL', 'CONSTRUCAO', 'CONSTRUCOES',
    'MATERIAIS', 'MATERIAL', 'EMPRESA', 'EQUIPAMENTOS',
}

MAX_SOLUCOES = 10          # combinações listadas por comprovante
MAX_PASSOS_BUSCA = 5000000  # limite da busca de combinações por comprovante (< 1 s)


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------

def _parse_valor(s):
    """'1.458,86T' -> 1458.86"""
    return float(s.strip().rstrip('T').replace('.', '').replace(',', '.'))


def _sanitize(name):
    name = unicodedata.normalize('NFD', name)
    name = ''.join(c for c in name if unicodedata.category(c) != 'Mn')
    return re.sub(r'_+', '_', name.upper().replace(' ', '_').replace('\n', '_')).strip('_')


def parse_relatorio(pdf_path):
    """Return list of lançamento dicts extracted from the PDF report."""
    lancamentos = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                if not table or not table[0] or 'Lançamento' not in table[0]:
                    continue
                idx = {col: i for i, col in enumerate(table[0]) if col}
                for row in table[1:]:
                    lancamento_val = row[idx.get('Lançamento', 3)]
                    if not lancamento_val or lancamento_val == 'Total':
                        continue
                    try:
                        lancamentos.append({
                            'credor': row[idx['Credor']].replace('\n', ' ').strip(),
                            'cd_cred': row[idx['Cd. cred.']],
                            'documento': row[idx['Documento']],
                            'lancamento': lancamento_val.split('/')[0],
                            'data_pagto': row[idx['Dt. pagto.']],
                            'liquido': _parse_valor(row[idx['Líquido']]),
                        })
                    except (ValueError, KeyError, TypeError):
                        pass
    return lancamentos


def _modalidade_por_conteudo(path):
    """Fallback para lotes separados antes do MODALIDADES.json: 'PIX', 'BOL' ou None."""
    try:
        with pdfplumber.open(path) as pdf:
            text = pdf.pages[0].extract_text() or ''
    except Exception:
        return None
    if 'Valor total pago' in text:
        return 'BOL'
    if 'Chave' in text and 'Para' in text:
        return 'PIX'
    return None


def _pix_pessoa_fisica(path):
    """True quando o recebedor do PIX tem CPF (e não CNPJ)."""
    try:
        with pdfplumber.open(path) as pdf:
            text = pdf.pages[0].extract_text() or ''
    except Exception:
        return False
    m = (re.search(r'Dados do recebedor(.*?)Dados do pagador', text, re.DOTALL)      # Santander
         or re.search(r'\nDestino\s*\n(.*?)Instituição', text, re.DOTALL))            # Caixa
    if not m or re.search(r'/\d{4}-\d{2}', m.group(1)):
        return False
    return bool(re.search(r'[\d*]{3}\.[\d*]{3}\.[\d*]{3}-[\d*]{2}', m.group(1)))


def _valores_no_pdf(path):
    """Todos os valores monetários do texto do PDF, em centavos (vazio se for imagem)."""
    try:
        with pdfplumber.open(path) as pdf:
            text = '\n'.join(p.extract_text() or '' for p in pdf.pages)
    except Exception as e:
        print(f"    AVISO: não foi possível ler o texto de {path.name}: {type(e).__name__}")
        return set()
    return {int(re.sub(r'\D', '', v))
            for v in re.findall(r'(?<![\d.,])\d[\d.]*,\d{2}(?!\d)', text)}


def parse_comprovantes(directory):
    """Return list of dicts parsed from filenames in COMPROVANTES_SEPARADOS/.

    Detects the optional _XDE Y suffix added when multiple pages share the
    same (valor, nome), e.g. FORNECEDOR_..._1DE2 and FORNECEDOR_..._2DE2.
    """
    manifest_path = directory / MODALIDADES_FILE
    try:
        modalidades = json.loads(manifest_path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        modalidades = {}
    try:
        detalhes = json.loads((directory / DETALHES_FILE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        detalhes = {}
    comprovantes = []
    for f in sorted(directory.glob('COMPROVANTE-*.pdf')):
        m = re.fullmatch(rf'COMPROVANTE-(\d{{8}})-(?:([\d,]+)-)?{FOLHA_NOME}\.pdf', f.name)
        if m:
            valor = float(m.group(2).replace(',', '.')) if m.group(2) else None
            comprovantes.append({
                'filename': f.name, 'data': m.group(1), 'valor': valor,
                'nome': FOLHA_NOME, 'nome_base': FOLHA_NOME, 'idx': 1, 'total': 1,
                'modalidade': 'FOLHA', 'valores_pdf': _valores_no_pdf(f) if valor is None else set(),
            })
            continue
        m = re.match(r'COMPROVANTE-(CEF|SANT)-(\d{8})-([\d,]+)-(.+)\.pdf', f.name)
        if not m:
            continue   # inclui o padrão antigo, sem o banco (até a versão 1.4.1)
        banco, data, valor_str, nome_raw = m.groups()
        suffix = re.search(r'_(\d+)DE(\d+)$', nome_raw)
        if suffix:
            idx   = int(suffix.group(1))
            total = int(suffix.group(2))
            nome_base = nome_raw[:suffix.start()]
        else:
            idx, total, nome_base = 1, 1, nome_raw
        comprovantes.append({
            'filename':  f.name,
            'banco':     banco,
            'data':      data,
            'valor':     float(valor_str.replace(',', '.')),
            'nome':      nome_raw,
            'nome_base': nome_base,
            'idx':       idx,
            'total':     total,
            'modalidade': modalidades.get(f.name) or _modalidade_por_conteudo(f),
            'data_pagto': detalhes.get(f.name, {}).get('data'),   # DDMMAAAA; só Caixa
        })
    return comprovantes


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

def _tokens(name):
    tokens = set(re.split(r'[_\s.,\-/]+', _sanitize(name)))
    return {t for t in tokens if len(t) > 1 and t not in STOPWORDS}


def _is_federal(nome_comp):
    nome = _sanitize(nome_comp)
    return any(f in nome for f in FAVORECIDOS_FEDERAIS)


def _is_municipal(nome_comp):
    return bool(FAVORECIDOS_MUNICIPAIS.search(_sanitize(nome_comp)))


def _credor_compativel(nome_comp, credor_sienge):
    """True quando o comprovante e o credor compartilham uma palavra significativa."""
    return bool(_tokens(nome_comp) & _tokens(credor_sienge))


def _iniciais(name):
    """Iniciais que abrem o nome: 'F P S N MATERIAL' -> 'FPSN'; '' se menos de duas."""
    m = re.match(r'(?:[A-Z][_\s.,\-/&]+){2,}', _sanitize(name) + '_')
    return re.sub(r'[^A-Z]', '', m.group(0)) if m else ''


def _mesmo_favorecido(nome_comp, credor_sienge):
    """True quando é seguro associar pelo valor sem perguntar ao usuário."""
    nome, credor = _sanitize(nome_comp), _sanitize(credor_sienge)
    if _is_federal(nome):
        return True         # o título da retenção pode estar em qualquer credor
    if _is_municipal(nome) and CREDOR_MUNICIPAL.search(credor):
        return True
    if FAVORECIDOS_CAIXA.search(nome) and CREDOR_FGTS.search(credor):
        return True
    if _credor_compativel(nome, credor):
        return True
    a, b = _iniciais(nome), _iniciais(credor)
    if a and b:
        return a.startswith(b) or b.startswith(a)
    return bool((a and a in _tokens(credor)) or (b and b in _tokens(nome)))


def _name_score(nome_comp, credor_sienge):
    """Token overlap score between comprovante name and SIENGE credor."""
    a = set(_sanitize(nome_comp).split('_'))
    b = set(_sanitize(credor_sienge).split('_'))
    if not a or not b:
        return 0
    return len(a & b) / len(a | b)


def _so_muda_o_banco(a, b):
    """Mesmo valor e nome, um da Caixa e outro do Santander: os dois devem ser anexados."""
    return (a.get('banco') != b.get('banco')
            and (a['valor'], a['nome_base']) == (b['valor'], b['nome_base']))


def match(lancamentos, comprovantes):
    """Match comprovantes -> lançamentos by valor líquido, with positional
    matching when multiple files share the same (valor, nome_base).

    Files with suffix _XDE Y are grouped and matched positionally against the
    SIENGE lançamentos that share the same valor, in report order.  A single
    file without suffix falls back to name-similarity tiebreaking.

    Só considera títulos cujo credor combina com o nome do comprovante; valor
    igual com nome diferente fica sem match e é tratado por sugerir_por_valor().

    Comprovantes que só diferem no banco nunca disputam título: se faltar título para todos,
    cada banco é associado separadamente e o mesmo título recebe os dois.
    """
    # SIENGE lançamentos indexed by valor, preserving report order
    by_valor = {}
    for l in lancamentos:
        by_valor.setdefault(l['liquido'], []).append(l)

    # Group comprovantes by (valor, nome_base), sorted by position index
    groups = {}
    for c in comprovantes:
        key = (c['valor'], c['nome_base'])
        groups.setdefault(key, []).append(c)
    for key in groups:
        groups[key].sort(key=lambda c: (c['banco'], c['idx']))

    matched    = {}   # filename -> [lançamento dict]
    unmatched_c = []

    filas = []
    for (valor, nome_base), group in groups.items():
        n_titulos = sum(_mesmo_favorecido(nome_base, l['credor']) for l in by_valor.get(valor, []))
        if 0 < n_titulos < len(group):
            for banco in dict.fromkeys(c['banco'] for c in group):
                filas.append((valor, nome_base, [c for c in group if c['banco'] == banco]))
        else:
            filas.append((valor, nome_base, group))

    for valor, nome_base, group in filas:
        candidates = [l for l in by_valor.get(valor, [])
                      if _mesmo_favorecido(nome_base, l['credor'])]
        n_comp = len(group)
        n_sien = len(candidates)

        if n_sien == 0:
            unmatched_c.extend(group)

        elif n_comp == n_sien:
            # Counts match: positional assignment (1st file -> 1st lançamento…)
            for c, l in zip(group, candidates):
                matched[c['filename']] = [l]

        elif n_comp == 1 and n_sien > 1:
            # Single comprovante, multiple SIENGE entries: name tiebreaker
            scored = sorted(candidates,
                            key=lambda l: _name_score(nome_base, l['credor']),
                            reverse=True)
            best_score   = _name_score(nome_base, scored[0]['credor'])
            second_score = _name_score(nome_base, scored[1]['credor'])
            if best_score > second_score:
                matched[group[0]['filename']] = [scored[0]]
            else:
                # Indistinguishable — attach to all
                matched[group[0]['filename']] = candidates

        else:
            # Count mismatch (data problem): match as many as possible
            for c, l in zip(group, candidates):
                matched[c['filename']] = [l]
            for c in group[n_sien:]:
                unmatched_c.append(c)

    matched_ids = {l['lancamento'] for cands in matched.values() for l in cands}
    unmatched_l = [l for l in lancamentos if l['lancamento'] not in matched_ids]

    return matched, unmatched_c, unmatched_l


def _cents(v):
    return int(round(v * 100))


def _find_combinations(target, candidates, minimo=2):
    """Combinações de `minimo`+ lançamentos cuja soma de líquido é exatamente target.

    Retorna (lista de combinações, busca_completa). Cada combinação é uma lista
    de lançamentos em ordem do relatório.
    """
    items = sorted(candidates, key=lambda l: l['liquido'], reverse=True)
    values = [_cents(l['liquido']) for l in items]
    goal = _cents(target)
    suffix = [0] * (len(values) + 1)
    for i in range(len(values) - 1, -1, -1):
        suffix[i] = suffix[i + 1] + values[i]

    solutions, chosen = [], []
    steps = 0
    complete = True

    def dfs(start, remaining):
        nonlocal steps, complete
        if remaining == 0:
            if len(chosen) >= minimo:
                solutions.append(sorted((items[i] for i in chosen), key=lambda l: l['_row']))
            return
        for i in range(start, len(values)):
            if len(solutions) >= MAX_SOLUCOES:
                return
            steps += 1
            if steps > MAX_PASSOS_BUSCA:
                complete = False
                return
            if suffix[i] < remaining:
                return              # nem somando todos os restantes chega no valor
            if values[i] > remaining:
                continue
            chosen.append(i)
            dfs(i + 1, remaining - values[i])
            chosen.pop()

    dfs(0, goal)
    return solutions, complete


def sugerir_por_valor(sem_match, sugestoes, unmatched_l):
    """Comprovantes pendentes x títulos livres de mesmo valor e credor com outro nome.

    Pode ser nome fantasia ou cobrança por terceiros, ou só coincidência de valor:
    sempre sugestão. Acrescenta a opção a quem já tem sugestão de combinação.
    Retorna (sugestoes, ainda_sem_match).
    """
    motivo = 'valor igual, mas o credor tem outro nome'

    def iguais(c):
        return [[l] for l in unmatched_l if _cents(l['liquido']) == _cents(c['valor'])]

    sugestoes = [dict(s) for s in sugestoes]
    for s in sugestoes:
        opcoes = iguais(s['comprovante'])
        if opcoes:
            s['opcoes'] = s['opcoes'] + opcoes
            s['motivo'] += f'; ou {motivo}'
    ainda = []
    for c in sem_match:
        opcoes = iguais(c)
        if opcoes:
            sugestoes.append({'comprovante': c, 'opcoes': opcoes, 'motivo': motivo})
        else:
            ainda.append(c)
    return sugestoes, ainda


def match_folha(folhas, titulos, pix_livres):
    """PDF da folha x títulos com credor "Folha de Pagamento".

    - total da folha = valor do título: associa automaticamente;
    - total da folha + PIX a pessoas físicas ainda sem título = valor do título:
      sugestão, sempre confirmada pelo usuário (os PIX podem não ser salários);
    - demais casos: sugestão só com a folha.

    Cada sugestão traz 'extras': os PIX que completam cada opção (mesma ordem de 'opcoes').
    Retorna (auto: {filename: [lançamentos]}, sugestoes, sem_match).
    """
    auto, sugestoes, sem_match = {}, [], []
    for c in folhas:
        if not titulos:
            sem_match.append(c)
            continue
        total = None if c['valor'] is None else _cents(c['valor'])
        if total is None:
            achados = [l for l in titulos if _cents(l['liquido']) in c['valores_pdf']]
        else:
            achados = [l for l in titulos if _cents(l['liquido']) == total]
        if achados and (total is None or len(achados) == 1):
            auto[c['filename']] = achados
            continue

        opcoes, extras, motivos = [], [], []
        if total is not None and not achados:
            if len(titulos) > 1 and sum(_cents(l['liquido']) for l in titulos) == total:
                opcoes.append(titulos)
                extras.append([])
                motivos.append('a folha é igual à soma dos títulos de folha')
            itens = [{'liquido': p['valor'], '_row': i, 'pix': p} for i, p in enumerate(pix_livres)]
            for l in titulos:
                falta = _cents(l['liquido']) - total
                if falta <= 0:
                    continue
                combos, completa = _find_combinations(falta / 100, itens, minimo=1)
                # Todos os PIX livres juntos é a hipótese mais provável: vem primeiro
                if itens and sum(_cents(i['liquido']) for i in itens) == falta:
                    combos = [itens] + [k for k in combos if len(k) != len(itens)]
                combos = combos[:MAX_SOLUCOES]
                for combo in combos:
                    opcoes.append([l])
                    extras.append([i['pix'] for i in combo])
                if combos:
                    motivos.append(f"folha + PIX a pessoas físicas = título {l['lancamento']}; "
                                   'confirme se os PIX são salários')
                if len(combos) >= MAX_SOLUCOES or not completa:
                    motivos.append('podem existir outras combinações')
        if not opcoes:
            opcoes = [[l] for l in (achados or titulos)]
            extras = [[] for _ in opcoes]
            if achados:
                motivos = ['mais de um título com o valor da folha']
            elif total is None:
                motivos = ['valor total da folha não informado']
            else:
                motivos = ['o valor da folha não bate com o título, nem somando os PIX sem título']
        sugestoes.append({'comprovante': c, 'opcoes': opcoes, 'extras': extras,
                          'motivo': '; '.join(motivos)})
    return auto, sugestoes, sem_match


def match_fora_da_data(fora, unmatched_l):
    """Comprovantes pagos em data diferente da do lote x títulos que sobraram.

    O relatório só traz títulos da data do lote, então qualquer coincidência aqui
    é apenas sugestão. Retorna (sugestoes, sem_match).
    """
    matched, resto, livres = match(unmatched_l, fora)
    auto, combinacoes, sem_match = match_combinations(resto, livres)
    usados = {l['_row'] for ls in auto.values() for l in ls}
    combinacoes, sem_match = sugerir_por_valor(
        sem_match, combinacoes, [l for l in livres if l['_row'] not in usados])
    by_name = {c['filename']: c for c in fora}
    sugestoes = [{'comprovante': by_name[f], 'opcoes': [[l] for l in ls], 'motivo': ''}
                 for f, ls in matched.items()]
    sugestoes += [{'comprovante': by_name[f], 'opcoes': [ls], 'motivo': ''}
                  for f, ls in auto.items()]
    sugestoes += combinacoes
    for s in sugestoes:
        d = s['comprovante']['data_pagto']
        aviso = f'pago em {d[:2]}/{d[2:4]}/{d[4:]}, fora da data do lote'
        s['motivo'] = f"{aviso}; {s['motivo']}" if s['motivo'] else aviso
    return sugestoes, sem_match


def match_combinations(unmatched_c, unmatched_l):
    """Etapa extra: comprovantes sem título x soma de 2+ títulos pendentes.

    Associa automaticamente apenas quando é seguro (combinação única, todos os
    títulos do mesmo credor do comprovante, sem disputa com outro comprovante).
    O resto vira sugestão para conferência no app.

    Retorna (auto: {filename: [lançamentos]}, sugestoes, ainda_sem_match).
    """
    # Títulos com o valor exato de outro comprovante pendente (credor com outro nome)
    # só entram numa combinação quando não há nenhuma sem eles.
    valores = {_cents(c['valor']) for c in unmatched_c}
    reservados = {l['_row'] for l in unmatched_l if _cents(l['liquido']) in valores}

    found = {}
    for c in unmatched_c:
        federal = _is_federal(c['nome_base'])
        if _is_municipal(c['nome_base']):
            candidates = [l for l in unmatched_l if CREDOR_MUNICIPAL.search(_sanitize(l['credor']))]
        else:
            candidates = [l for l in unmatched_l
                          if federal or _credor_compativel(c['nome_base'], l['credor'])]
        combos, complete = _find_combinations(
            c['valor'], [l for l in candidates if l['_row'] not in reservados])
        if not combos and any(l['_row'] in reservados for l in candidates):
            combos, complete = _find_combinations(c['valor'], candidates)
        if federal:
            # A busca para em MAX_SOLUCOES: sem isto, somas por coincidência com outros
            # credores podem esconder a combinação que só tem títulos federais.
            primeiro, _ = _find_combinations(
                c['valor'], [l for l in candidates if _is_federal(l['credor'])])
            combos = (primeiro + [o for o in combos if o not in primeiro])[:MAX_SOLUCOES]
        if combos:
            found[c['filename']] = (c, combos, federal, complete)

    def rows(combo):
        return {l['_row'] for l in combo}

    auto, sugestoes = {}, []
    for fname, (c, combos, federal, complete) in found.items():
        others = set()
        for other, (oc_comp, other_combos, _, _) in found.items():
            if other != fname and not _so_muda_o_banco(c, oc_comp):
                for oc in other_combos:
                    others |= rows(oc)
        combo = combos[0]
        same_credor = len({l['cd_cred'] for l in combo}) == 1
        municipal = _is_municipal(c['nome_base'])
        if (len(combos) == 1 and complete and not federal and not municipal and same_credor
                and not (rows(combo) & others)):
            auto[fname] = combo
            continue
        if federal:
            motivo = 'retenção federal: credor do título pode ser diferente do favorecido'
        elif municipal:
            motivo = 'retenção municipal: confirme os títulos da Prefeitura'
            if len(combos) > 1:
                motivo += f' ({len(combos)} combinações possíveis)'
        elif len(combos) > 1:
            motivo = f'{len(combos)} combinações possíveis'
        elif not same_credor:
            motivo = 'títulos de credores diferentes'
        else:
            motivo = 'títulos disputados com outro comprovante'
        if not complete:
            motivo += ' (busca interrompida: podem existir outras combinações)'
        sugestoes.append({'comprovante': c, 'opcoes': combos, 'motivo': motivo})

    # Títulos já usados em associação automática saem das sugestões
    used = {r for combo in auto.values() for r in rows(combo)}
    for s in sugestoes:
        s['opcoes'] = [o for o in s['opcoes'] if not (rows(o) & used)]
    sugestoes = [s for s in sugestoes if s['opcoes']]

    resolved = set(auto) | {s['comprovante']['filename'] for s in sugestoes}
    ainda_sem_match = [c for c in unmatched_c if c['filename'] not in resolved]
    return auto, sugestoes, ainda_sem_match


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def fmt_valor(v):
    if v is None:
        return 'valor não identificado'
    return f"R$ {v:,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')


def print_report(matched, unmatched_c, unmatched_l, auto=None, sugestoes=None):
    auto = auto or {}
    sugestoes = sugestoes or []

    multi = {f: cands for f, cands in matched.items() if len(cands) > 1}
    single = {f: cands for f, cands in matched.items() if len(cands) == 1}

    print(f"\n{'='*70}")
    print(f"  MATCHES 1:1 ({len(single)})")
    print('='*70)
    for fname, cands in sorted(single.items()):
        l = cands[0]
        print(f"  {fname}")
        print(f"    -> {l['lancamento']} | {l['credor']} | {fmt_valor(l['liquido'])}")

    if multi:
        print(f"\n{'='*70}")
        print(f"  MATCHES 1:N — comprovante anexado em todos ({len(multi)})")
        print('='*70)
        for fname, cands in multi.items():
            print(f"  {fname} | {fmt_valor(cands[0]['liquido'])}")
            for l in cands:
                print(f"    -> {l['lancamento']} | {l['credor']} | {l['documento']}")

    if auto:
        print(f"\n{'='*70}")
        print(f"  COMBINAÇÕES ASSOCIADAS AUTOMATICAMENTE ({len(auto)})")
        print('='*70)
        for fname, combo in auto.items():
            print(f"  {fname} | {fmt_valor(sum(l['liquido'] for l in combo))}")
            for l in combo:
                print(f"    -> {l['lancamento']} | {l['credor']} | {fmt_valor(l['liquido'])}")

    if sugestoes:
        print(f"\n{'='*70}")
        print(f"  SUGESTÕES PARA CONFERÊNCIA ({len(sugestoes)}) — confirme no QuickAttach")
        print('='*70)
        for s in sugestoes:
            c = s['comprovante']
            print(f"  {c['filename']} | {fmt_valor(c['valor'])} | {s['motivo']}")
            for n, opcao in enumerate(s['opcoes'], 1):
                desc = ' + '.join(f"{l['lancamento']} ({fmt_valor(l['liquido'])})" for l in opcao)
                print(f"    opção {n}: {desc}")
                for p in (s['extras'][n - 1] if s.get('extras') else []):
                    print(f"        + {p['filename']}")

    if unmatched_c:
        print(f"\n{'='*70}")
        print(f"  COMPROVANTES SEM MATCH NO SIENGE ({len(unmatched_c)})")
        print('='*70)
        for c in unmatched_c:
            print(f"  {c['filename']} | {fmt_valor(c['valor'])}")

    if unmatched_l:
        print(f"\n{'='*70}")
        print(f"  LANÇAMENTOS SIENGE SEM COMPROVANTE ({len(unmatched_l)})")
        print('='*70)
        for l in unmatched_l:
            print(f"  {l['lancamento']} | {l['credor']} | {fmt_valor(l['liquido'])}")

    print(f"\n{'='*70}")
    total_pairs = sum(len(c) for c in matched.values()) + sum(len(c) for c in auto.values())
    print(f"  Comprovantes: {len(matched) + len(auto)}  |  "
          f"Pares (comprovante->lançamento): {total_pairs}  |  "
          f"Sugestões: {len(sugestoes)}  |  Sem match: {len(unmatched_c)}")
    print('='*70)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def carregar_confirmados(path, comprovantes, lancamentos, envio):
    """Associações aprovadas pelo usuário em rodadas anteriores: {filename: [lançamentos]}.

    Um comprovante reenviado (ou que não existe mais) é perguntado de novo, junto com
    todos os que dividem títulos com ele, para permitir corrigir uma aprovação.
    """
    try:
        salvos = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    existentes = {c['filename'] for c in comprovantes}
    refazer = {f for f in salvos if f in envio or f not in existentes}
    while True:
        titulos = {t for f in refazer for t in salvos[f]}
        novos = {f for f, ts in salvos.items() if f not in refazer and titulos & set(ts)}
        if not novos:
            break
        refazer |= novos
    confirmados = {}
    for f, ts in salvos.items():
        linhas = [l for l in lancamentos if l['lancamento'] in ts]
        if f not in refazer and linhas:
            confirmados[f] = linhas
    if refazer:   # a aprovação antiga não pode voltar em um próximo envio
        path.write_text(json.dumps({f: ts for f, ts in salvos.items() if f not in refazer},
                                   ensure_ascii=False, indent=2), encoding='utf-8')
    return confirmados


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--data-lote', default=DATA_LOTE, help='Data no formato DDMMAAAA')
    parser.add_argument('--data-pasta', default=DATA_PASTA, help='Data no formato AAAAMMDD')
    parser.add_argument('--somente-envio', action='store_true',
                        help='Restringe o resultado aos comprovantes do ultimo envio')
    args = parser.parse_args()

    data_lote = args.data_lote
    data_pasta = args.data_pasta

    comprovantes_dir = BASE_DIR / 'COMPROVANTES_SEPARADOS' / f'COMPROVANTES_SEP_{data_pasta}'
    relatorio_pdf = (BASE_DIR / 'RELATORIO_CONTAS_PAGAS' / f'RELATORIO_CONTAS_{data_pasta}'
                     / f'RELATORIO_CONTAS_PAGAS_{data_lote}.pdf')
    output_json = (BASE_DIR / 'RELATORIO_CONTAS_PAGAS' / f'RELATORIO_CONTAS_{data_pasta}'
                   / f'LANCAMENTOS_MATCHED_{data_lote}.json')

    if not relatorio_pdf.exists():
        raise SystemExit(f'ERRO: relatório não encontrado: {relatorio_pdf}')

    print(f"[1] Lendo relatório: {relatorio_pdf.name}")
    lancamentos = parse_relatorio(relatorio_pdf)
    for row, l in enumerate(lancamentos):
        l['_row'] = row
    print(f"    {len(lancamentos)} lançamentos extraídos")
    # O SIENGE pode devolver o relatório de outra consulta feita na mesma sessão
    datas = {re.sub(r'\D', '', l['data_pagto'] or '') for l in lancamentos}
    if lancamentos and data_lote not in datas:
        raise SystemExit('ERRO: o relatório do SIENGE não é da data do lote '
                         f"(veio {', '.join(sorted({l['data_pagto'] or '?' for l in lancamentos}))}). "
                         'Clique em "Encontrar títulos" novamente.')

    print(f"[2] Lendo comprovantes: {comprovantes_dir.name}/")
    comprovantes = parse_comprovantes(comprovantes_dir) if comprovantes_dir.exists() else []
    print(f"    {len(comprovantes)} comprovantes encontrados")

    # O cruzamento usa todos os comprovantes do lote (para que títulos pagos em outro
    # envio não sejam oferecidos de novo); só o resultado é filtrado.
    envio = set()
    if args.somente_envio:
        try:
            envio = set(json.loads((comprovantes_dir / ENVIO_FILE).read_text(encoding='utf-8')))
        except (OSError, ValueError):
            raise SystemExit('ERRO: envio atual não encontrado. Separe os comprovantes primeiro.')

    def selecionado(c):
        return not args.somente_envio or c['filename'] in envio

    if args.somente_envio:
        print(f"    {sum(map(selecionado, comprovantes))} são do envio atual")

    by_name = {c['filename']: c for c in comprovantes}
    confirmados = carregar_confirmados(
        output_json.with_name(f'CONFIRMADOS_{data_lote}.json'), comprovantes, lancamentos, envio)
    if confirmados:
        print(f"    {len(confirmados)} já confirmados por você em envios anteriores")
        linhas = {l['_row'] for ls in confirmados.values() for l in ls}
        lancamentos = [l for l in lancamentos if l['_row'] not in linhas]
        comprovantes = [c for c in comprovantes if c['filename'] not in confirmados]

    # Com o PDF da folha no lote, os títulos de folha não são oferecidos a PIX/BOL
    folhas = [c for c in comprovantes if c['modalidade'] == 'FOLHA']
    titulos_folha = [l for l in lancamentos
                     if folhas and FOLHA_CREDOR in _sanitize(l['credor'])]
    folha_ids = {l['_row'] for l in titulos_folha}

    fora = [c for c in comprovantes if c.get('data_pagto') not in (None, data_lote)]
    nomes_fora = {c['filename'] for c in fora}

    print("[3] Cruzando por valor líquido...")
    matched, unmatched_c, unmatched_l = match(
        [l for l in lancamentos if l['_row'] not in folha_ids],
        [c for c in comprovantes
         if c['modalidade'] != 'FOLHA' and c['filename'] not in nomes_fora])

    print("[4] Procurando combinações de títulos para comprovantes sem match...")
    auto, sugestoes, unmatched_c = match_combinations(unmatched_c, unmatched_l)
    used_rows = {l['_row'] for combo in auto.values() for l in combo}
    unmatched_l = [l for l in unmatched_l if l['_row'] not in used_rows]
    sugestoes, unmatched_c = sugerir_por_valor(unmatched_c, sugestoes, unmatched_l)

    # O outro banco já foi confirmado em um envio anterior, e o título saiu da disputa
    ainda = []
    for c in unmatched_c:
        irmao = next((f for f in confirmados if _so_muda_o_banco(c, by_name[f])), None)
        if irmao:
            sugestoes.append({'comprovante': c, 'opcoes': [confirmados[irmao]],
                              'motivo': 'mesmo valor e nome de um comprovante de outro banco já confirmado'})
        else:
            ainda.append(c)
    unmatched_c = ainda

    if fora:
        print(f"    {len(fora)} comprovante(s) com data diferente da do lote: só com confirmação")
        fora_sug, fora_sem = match_fora_da_data(fora, unmatched_l)
        sugestoes = sugestoes + fora_sug
        unmatched_c = unmatched_c + fora_sem

    if folhas:
        # PIX a pessoas físicas que não foram associados automaticamente a outro título
        associados = set(matched) | set(auto) | nomes_fora
        pix_livres = [c for c in comprovantes
                      if c['modalidade'] == 'PIX' and c['filename'] not in associados
                      and _pix_pessoa_fisica(comprovantes_dir / c['filename'])]
        print(f"[5] Folha de pagamento: {len(pix_livres)} PIX a pessoas físicas sem título...")
        folha_auto, folha_sug, folha_sem = match_folha(folhas, titulos_folha, pix_livres)
        matched.update(folha_auto)
        sugestoes = folha_sug + sugestoes
        unmatched_c = folha_sem + unmatched_c
        usados = {l['_row'] for ls in folha_auto.values() for l in ls}
        unmatched_l = sorted(unmatched_l + [l for l in titulos_folha if l['_row'] not in usados],
                             key=lambda l: l['_row'])

    matched.update(confirmados)
    matched   = {f: ls for f, ls in matched.items() if selecionado(by_name[f])}
    auto      = {f: ls for f, ls in auto.items() if selecionado(by_name[f])}
    # A folha enviada antes volta a ser sugerida se um PIX deste envio a completa
    sugestoes = [s for s in sugestoes if selecionado(s['comprovante'])
                 or any(selecionado(p) for e in s.get('extras', []) for p in e)]
    em_sugestao = {p['filename'] for s in sugestoes for e in s.get('extras', []) for p in e}
    unmatched_c = [c for c in unmatched_c
                   if selecionado(c) and c['filename'] not in em_sugestao]

    print_report(matched, unmatched_c, unmatched_l, auto, sugestoes)
    if args.somente_envio:
        print("  Obs.: resultado somente do envio atual.")

    def lanc_json(l):
        return {'lancamento': l['lancamento'], 'credor': l['credor'], 'liquido': l['liquido']}

    pairs, seen = [], set()
    for fname, cands in list(matched.items()) + list(auto.items()):
        for l in cands:
            if (fname, l['lancamento']) not in seen:   # parcelas do mesmo título
                seen.add((fname, l['lancamento']))
                pairs.append({'comprovante': fname, 'lancamento': l['lancamento']})
    result = {
        'escopo': 'ENVIO' if args.somente_envio else 'LOTE',
        'pairs': pairs,
        'sugestoes': [
            {
                'comprovante': s['comprovante']['filename'],
                'valor': s['comprovante']['valor'],
                'motivo': s['motivo'],
                'opcoes': [[lanc_json(l) for l in opcao] for opcao in s['opcoes']],
                # comprovantes que completam cada opção (folha + PIX)
                'extras': [[{'comprovante': p['filename'], 'valor': p['valor']} for p in e]
                           for e in s.get('extras', [[] for _ in s['opcoes']])],
            }
            for s in sugestoes
        ],
        'unmatched_comprovantes': [c['filename'] for c in unmatched_c],
        'unmatched_lancamentos': [lanc_json(l) for l in unmatched_l],
    }
    output_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[6] Resultado salvo em: {output_json.name}")

    return result


if __name__ == '__main__':
    main()
