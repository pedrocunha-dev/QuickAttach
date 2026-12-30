import argparse
import fitz
import hashlib
import json
import re
import os
import shutil
import unicodedata
from config import pasta_dados


def sanitize(name):
    name = unicodedata.normalize('NFD', name)
    name = ''.join(c for c in name if unicodedata.category(c) != 'Mn')
    name = name.upper().replace(' ', '_')
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f\x7f-\x9f]', '', name)
    name = re.sub(r'_+', '_', name).strip('_')
    return name


def extract_valor_pix(text):
    m = re.search(r'Valor\nR\$\s*([\d.,]+)', text)
    if m:
        return m.group(1).replace('.', '')
    return 'VALOR_DESCONHECIDO'


def extract_valor_bol(text):
    m = re.search(r'Valor total pago:\nR\$[\xa0\s]*([\d.,]+)', text)
    if m:
        return m.group(1).replace('.', '')
    return 'VALOR_DESCONHECIDO'


def extract_nome_pix(text):
    m = re.search(r'Para\n(.+?)\nChave\n', text, re.DOTALL)
    if m:
        name = m.group(1).strip().replace('\n', ' ')
        return sanitize(name)
    return 'NOME_DESCONHECIDO'


def _extract_multiline_field(text_after_label):
    lines = []
    for line in text_after_label.split('\n'):
        if not line.strip():
            break
        if re.match(r'(Dados|CNPJ:|Razão Social:|Nome Fantasia:|Código|Nosso Número)', line):
            break
        lines.append(line.strip())
    return ' '.join(lines)


def extract_nome_bol(text):
    before_pagador = text.split('Dados do Pagador')[0]

    # Try Nome Fantasia first (last occurrence = Sacador Avalista when present)
    parts = before_pagador.split('Nome Fantasia:\n')
    if len(parts) >= 2:
        name = _extract_multiline_field(parts[-1])
        if name:
            return sanitize(name)

    # Fallback: use Razão Social of beneficiary (first occurrence)
    parts_rs = before_pagador.split('Razão Social:\n')
    if len(parts_rs) >= 2:
        name = _extract_multiline_field(parts_rs[1])
        if name:
            return sanitize(name)

    return 'NOME_DESCONHECIDO'


# ---------------------------------------------------------------------------
# Caixa Econômica Federal (Gerenciador CAIXA)
# ---------------------------------------------------------------------------

_VALOR = r'(?:R\$\s*)?([\d.]+,\d{2})'
_DATA = r'\s*(\d{2})/(\d{2})/(\d{4})'


def _corrigir_acentos(s):
    """Desfaz UTF-8 lido como cp1252 ('SAÃšDE' -> 'SAÚDE'), comum nos PIX da Caixa."""
    if 'Ã' not in s and 'Â' not in s:
        return s
    raw = bytearray()
    for ch in s:
        if ch == '\x00':
            raw.append(0x81)        # byte sem glifo na fonte do PDF (segundo byte de 'Á')
            continue
        try:
            raw += ch.encode('cp1252')
        except UnicodeEncodeError:
            if ord(ch) > 255:
                return s
            raw.append(ord(ch))
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return s                    # acentos já estavam corretos


def ler_caixa(text):
    """Dados de um comprovante da Caixa, ou None se a página não for da Caixa.

    Layouts: PIX, boleto e arrecadação (DARF e outros pagamentos com convênio).
    """
    if 'CAIXA' not in text:
        return None

    def achar(padrao, trecho=text):
        m = re.search(padrao, trecho or '', re.DOTALL)
        return m.group(1).strip() if m else ''

    if 'Comprovante de Transação Pix' in text:
        tipo = 'PIX'
        destino = achar(r'\nDestino\s*\n(.*)')
        nome = achar(r'Nome:\s*(.*?)\s*(?:CNPJ|CPF)[^\n]*:', destino)
        valor = achar(r'Valor Atualizado:\s*' + _VALOR)
        if valor in ('', '0,00'):
            valor = achar(r'Valor Original:\s*' + _VALOR)
        data = re.search(r'Data e Hora:' + _DATA, text)
    elif 'Comprovante de Pagamento de Boleto' in text:
        tipo = 'BOLETO'
        cedente = achar(r'Beneficiário original\s*/\s*Cedente(.*?)Pagador Sacado')
        # Razão social primeiro: é como o credor aparece no SIENGE
        nome = (achar(r'Nome/Razão Social:\s*(.*?)\s*CPF/CNPJ', cedente)
                or achar(r'Nome Fantasia:\s*(.*?)\s*(?:Nome/Razão|CPF/CNPJ)', cedente))
        valor = achar(r'Valor Pago \(R\$\):\s*' + _VALOR)
        data = re.search(r'Data de Efetivação\s*/\s*Agendamento:' + _DATA, text)
    elif 'Agente arrecadador' in text and 'Convênio:' in text:
        tipo = 'DARF' if 'DARF' in text else 'ARRECADACAO'
        nome = achar(r'Convênio:\s*([^\n]+)')
        valor = achar(r'Valor total:\s*' + _VALOR)
        data = re.search(r'Data do pagamento:' + _DATA, text)
    else:
        return None

    nome = _corrigir_acentos(re.sub(r'[ \n\r\t\xa0]+', ' ', nome))
    return {
        'banco': 'CAIXA',
        'tipo': tipo,
        'valor': valor.replace('.', '') or 'VALOR_DESCONHECIDO',
        'nome': sanitize(nome) or 'NOME_DESCONHECIDO',
        'data': ''.join(data.groups()) if data else None,       # DDMMAAAA
        'situacao': achar(r'Situação:\s*(\S+)').upper(),
        'operacao': achar(r'Código da operação:\s*(\w+)'),
    }


def detectar_data_caixa(pdf_path):
    """Data de pagamento (DDMMAAAA) da primeira página, se for comprovante da Caixa."""
    try:
        with fitz.open(pdf_path) as doc:
            dados = ler_caixa(doc[0].get_text())
    except Exception:
        return None
    return dados['data'] if dados else None


# ---------------------------------------------------------------------------
# Divisão
# ---------------------------------------------------------------------------

def identificar_pagina(text):
    """(modalidade, rótulo) da página, pelo conteúdo.

    modalidade: 'PIX', 'BOL', 'FOLHA', '' (não reconhecida) ou None (sem texto).
    """
    if not text.strip():
        return None, 'Sem texto legível'
    caixa = ler_caixa(text)
    if caixa:
        rotulo = {'PIX': 'PIX', 'BOLETO': 'Boleto', 'DARF': 'DARF'}.get(caixa['tipo'], 'Arrecadação')
        return ('PIX' if caixa['tipo'] == 'PIX' else 'BOL'), f'{rotulo} Caixa'
    if 'Dados do recebedor' in text and 'ID/Transação' in text:
        return 'PIX', 'PIX Santander'
    if 'Valor total pago:' in text and 'Dados do Beneficiário' in text:
        return 'BOL', 'Boleto Santander'
    if 'Extrato de Pagamentos' in text and 'Folha de Pagamento' in text:
        return 'FOLHA', 'Folha de pagamento'
    return '', 'Não reconhecido'


def identificar_arquivo(pdf_path):
    """Resumo do PDF, usado pelo app para montar a lista de arquivos.

    folha      o arquivo inteiro é uma folha de pagamento (não é dividido)
    sem_texto  nenhuma página tem texto e o nome não diz que é folha
    contagem   {rótulo: páginas} dos comprovantes reconhecidos
    ignoradas  páginas que não serão usadas
    erro       motivo, se o PDF não abriu
    """
    info = {'folha': False, 'sem_texto': False, 'contagem': {}, 'ignoradas': 0, 'erro': ''}
    try:
        with fitz.open(pdf_path) as doc:
            paginas = [identificar_pagina(page.get_text()) for page in doc]
    except Exception as e:
        info['erro'] = type(e).__name__
        return info
    modalidades = [m for m, _ in paginas]
    if all(m is None for m in modalidades):
        info['folha'] = 'FOLHA' in os.path.basename(pdf_path).upper()
        info['sem_texto'] = not info['folha']
    elif 'FOLHA' in modalidades and not {'PIX', 'BOL'} & set(modalidades):
        info['folha'] = True
    else:
        for m, rotulo in paginas:
            if m in ('PIX', 'BOL'):
                info['contagem'][rotulo] = info['contagem'].get(rotulo, 0) + 1
            else:
                info['ignoradas'] += 1
    return info


def ler_pagina(text, modalidade):
    """Dados de uma página já identificada como PIX ou BOL."""
    dados = ler_caixa(text)
    if dados is None:
        pix = modalidade == 'PIX'
        dados = {
            'banco': 'SANTANDER',
            'tipo': modalidade,
            'valor': extract_valor_pix(text) if pix else extract_valor_bol(text),
            'nome': extract_nome_pix(text) if pix else extract_nome_bol(text),
            'data': None, 'situacao': '', 'operacao': '',
        }
    # Identidade do pagamento: a 2ª via da Caixa muda o cabeçalho, não a operação
    if dados['operacao']:
        chave = f"CAIXA|{dados['operacao']}|{dados['valor']}"
    else:
        chave = ' '.join(text.split())
    dados['id'] = hashlib.sha1(chave.encode('utf-8', 'replace')).hexdigest() if chave else None
    return dados


# Código do banco no nome do arquivo. A folha de pagamento não leva: é sempre do Santander
BANCOS = {'CAIXA': 'CEF', 'SANTANDER': 'SANT'}


def _nomear(paginas, output_dir, data_lote, detalhes):
    """Define dados['filename'] de cada página, sem sobrescrever outro pagamento do lote.

    Páginas com o mesmo (banco, valor, nome) recebem _XDEY. Um pagamento já separado em
    execução anterior mantém o nome; um novo com os mesmos dados continua a numeração.
    """
    grupos = {}
    for d in paginas:
        grupos.setdefault((BANCOS[d['banco']], d['valor'], d['nome']), []).append(d)
    for (banco, valor, nome), grupo in grupos.items():
        base = f'COMPROVANTE-{banco}-{data_lote}-{valor}-{nome}'
        padrao = re.compile(re.escape(base) + r'(_\d+DE\d+)?\.pdf')
        antigos = {det['id']: f for f, det in detalhes.items()
                   if det.get('id') and padrao.fullmatch(f)
                   and os.path.exists(os.path.join(output_dir, f))}
        novos = []
        for d in grupo:
            if d['id'] in antigos:
                d['filename'] = antigos[d['id']]
            else:
                novos.append(d)
        total = len(antigos) + len(novos)
        usados = set(antigos.values())
        idx = len(antigos)
        for d in novos:
            idx += 1
            while f'{base}_{idx}DE{total}.pdf' in usados:
                idx += 1
            d['filename'] = f'{base}_{idx}DE{total}.pdf' if total > 1 else f'{base}.pdf'


def split_pdfs(caminhos, output_dir, data_lote, detalhes):
    """Separa os PDFs de comprovantes, um por página, identificando cada página.

    Retorna {filename: {modalidade, banco, tipo, data, id}} do que foi gravado.
    """
    os.makedirs(output_dir, exist_ok=True)
    paginas, vistos, avisos = [], {}, []
    for path in caminhos:
        origem = os.path.basename(path)
        if not os.path.exists(path):
            avisos.append(f'arquivo não encontrado: {path}')
            continue
        try:
            doc = fitz.open(path)
        except Exception as e:
            avisos.append(f'{origem}: não foi possível abrir o PDF ({type(e).__name__})')
            continue
        if doc.needs_pass:
            avisos.append(f'{origem}: ignorado, PDF protegido por senha')
            continue
        for n, page in enumerate(doc):
            onde = f'{origem}, página {n + 1}'
            text = page.get_text()
            modalidade, rotulo = identificar_pagina(text)
            if modalidade == 'FOLHA':
                avisos.append(f'{onde}: ignorada, folha de pagamento deve vir em um PDF separado')
                continue
            if not modalidade:
                avisos.append(f'{onde}: ignorada, {rotulo.lower()}')
                continue
            d = ler_pagina(text, modalidade)
            if d['situacao'] and not d['situacao'].startswith('EFETIVAD'):
                avisos.append(f"{onde}: ignorado, situação {d['situacao']}")
                continue
            if d['id'] and d['id'] in vistos:
                avisos.append(f"{onde}: ignorado, mesmo pagamento de {vistos[d['id']]}")
                continue
            if d['id']:
                vistos[d['id']] = onde
            if d['valor'] == 'VALOR_DESCONHECIDO':
                avisos.append(f'{onde}: valor não identificado, não será associado')
            if d['data'] and d['data'] != data_lote:
                dt = d['data']
                avisos.append(f'{onde}: pago em {dt[:2]}/{dt[2:4]}/{dt[4:]}, fora da data do '
                              'lote; só será associado com a sua confirmação')
            paginas.append({**d, 'modalidade': modalidade, 'rotulo': rotulo, 'doc': doc, 'n': n})

    _nomear(paginas, output_dir, data_lote, detalhes)

    gravados = {}
    for rotulo in dict.fromkeys(d['rotulo'] for d in paginas):
        do_tipo = [d for d in paginas if d['rotulo'] == rotulo]
        print(f'\n=== {rotulo} ({len(do_tipo)}) ===')
        for i, d in enumerate(do_tipo, 1):
            new_doc = fitz.open()
            new_doc.insert_pdf(d['doc'], from_page=d['n'], to_page=d['n'])
            new_doc.save(os.path.join(output_dir, d['filename']))
            new_doc.close()
            print(f"  [{i:02d}] {d['filename']}")
            gravados[d['filename']] = {k: d[k] for k in ('modalidade', 'banco', 'tipo', 'data', 'id')}
    if avisos:
        print(f'\n=== AVISOS ({len(avisos)}) ===')
        for a in avisos:
            print(f'  AVISO: {a}')
    return gravados


def detectar_valor_folha(pdf_path):
    """Total da folha como '45000,00', pelo nome do arquivo ou pelo texto; None se não achar.

    O extrato do Santander costuma vir de "Imprimir em PDF", sem texto extraível.
    """
    valor = r'(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})(?!\d)'
    m = re.search(valor, os.path.basename(pdf_path))
    if not m:
        try:
            with fitz.open(pdf_path) as doc:
                text = '\n'.join(page.get_text() for page in doc)
        except Exception:
            return None
        m = re.search(r'Valor\s+Total:?\s*R\$\s*' + valor, text, re.IGNORECASE)
    return f"{m.group(1).replace('.', '')},{m.group(2)}" if m else None


def copiar_folha(pdf_path, output_dir, data_lote, valor=None):
    """Folha de pagamento: um PDF cobre vários funcionários, então não é dividido."""
    fitz.open(pdf_path).close()   # falha aqui se o arquivo não for um PDF válido
    os.makedirs(output_dir, exist_ok=True)
    # Uma folha por lote: a nova substitui a anterior (o valor no nome pode ter mudado)
    for antigo in os.listdir(output_dir):
        if re.fullmatch(r'COMPROVANTE-\d{8}-([\d,]+-)?FOLHA_DE_PAGAMENTO\.pdf', antigo):
            os.remove(os.path.join(output_dir, antigo))
    valor = valor or detectar_valor_folha(pdf_path)
    if not valor:
        print('  AVISO: valor total da folha não identificado.')
    filename = f"COMPROVANTE-{data_lote}-{valor + '-' if valor else ''}FOLHA_DE_PAGAMENTO.pdf"
    shutil.copyfile(pdf_path, os.path.join(output_dir, filename))
    print(f"  [01] {filename} (arquivo inteiro, sem divisão)")
    return [(1, filename)]


def _ler_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--arquivos', nargs='+', default=[],
                        help='PDFs de qualquer tipo (PIX, boleto, DARF, folha); o tipo e identificado')
    parser.add_argument('--folha', default=None,
                        help='PDF da folha de pagamento, sem passar pela identificacao')
    parser.add_argument('--folha-valor', default=None, help='Valor total da folha (ex: 45000,00)')
    parser.add_argument('--data-lote', default='20042026', help='Data no formato DDMMAAAA')
    parser.add_argument('--data-pasta', default='20260420', help='Data no formato AAAAMMDD')
    args = parser.parse_args()

    base = str(pasta_dados())
    DATA_LOTE = args.data_lote
    DATA_PASTA = args.data_pasta

    lote_dir = os.path.join(base, 'COMPROVANTES', f'COMPROVANTES_{DATA_PASTA}')
    output = os.path.join(base, 'COMPROVANTES_SEPARADOS', f'COMPROVANTES_SEP_{DATA_PASTA}')

    arquivos = list(dict.fromkeys(args.arquivos))
    if not arquivos and not args.folha and os.path.isdir(lote_dir):
        arquivos = [os.path.join(lote_dir, f) for f in sorted(os.listdir(lote_dir))
                    if f.lower().endswith('.pdf')]
    folhas = [args.folha] if args.folha else []
    folhas += [p for p in arquivos if p not in folhas and identificar_arquivo(p)['folha']]
    arquivos = [p for p in arquivos if p not in folhas]
    if len(folhas) > 1:
        raise SystemExit('ERRO: só é possível usar uma folha de pagamento por lote. Recebidas: '
                         + ', '.join(os.path.basename(p) for p in folhas))

    # Lidos por extrair_lancamentos.py. Acumulam entre execuções para permitir
    # subir arquivos do mesmo lote em momentos diferentes.
    #   MODALIDADES.json: {arquivo: 'PIX' | 'BOL' | 'FOLHA'}
    #   DETALHES.json:    {arquivo: {modalidade, banco, tipo, data, id}}
    # ENVIO_ATUAL.json traz só os arquivos desta execução (--somente-envio).
    manifest_path = os.path.join(output, 'MODALIDADES.json')
    detalhes_path = os.path.join(output, 'DETALHES.json')
    modalidades = _ler_json(manifest_path)
    detalhes = _ler_json(detalhes_path)

    gravados = split_pdfs(arquivos, output, DATA_LOTE, detalhes) if arquivos else {}
    detalhes.update(gravados)
    modalidades.update({f: d['modalidade'] for f, d in gravados.items()})

    enviados = list(gravados)

    for folha in folhas:
        print(f'\n=== Folha de pagamento ({os.path.basename(folha)}) ===')
        if os.path.exists(folha):
            for _, filename in copiar_folha(folha, output, DATA_LOTE, args.folha_valor):
                modalidades[filename] = 'FOLHA'
                enviados.append(filename)
        else:
            print(f'  AVISO: arquivo não encontrado, pulando: {folha}')

    total = len(enviados)
    if not total:
        raise SystemExit('ERRO: nenhum comprovante foi separado. Confira os arquivos selecionados.')

    for path, dados in ((manifest_path, modalidades), (detalhes_path, detalhes),
                        (os.path.join(output, 'ENVIO_ATUAL.json'), enviados)):
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(dados, f, ensure_ascii=False, indent=2)

    print(f"\nConcluído: {total} comprovantes salvos em {output}")
    print(f"Fonte: {lote_dir}")


if __name__ == '__main__':
    main()
