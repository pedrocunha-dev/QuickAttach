"""Classifica os anexos baixados e monta o PDF único de notas, recibos e faturas."""
import argparse
import hashlib
import io
import json
import re
import unicodedata
from pathlib import Path

import fitz
import zxingcpp
from PIL import Image

from notas_titulos import TITULOS, lista_tipos
from split_comprovantes import identificar_pagina

ANEXOS_DIR = 'ANEXOS'
DOWNLOADS = 'DOWNLOADS.json'   # {titulo: {status, arquivos: [{nome, arquivo}]}} (notas_baixar.py)
RESUMO = 'RESUMO.json'         # lido pela interface
IMAGENS = {'.jpg', '.jpeg', '.png', '.bmp', '.gif', '.tif', '.tiff', '.webp'}
CONFERIR = 'NAO IDENTIFICADO'
ENTRAM = ('NOTA FISCAL', 'RECIBO', 'FATURA', CONFERIR)


def _norm(texto):
    t = unicodedata.normalize('NFKD', texto or '').encode('ascii', 'ignore').decode()
    return ' '.join(t.upper().split())


def _pelo_conteudo(texto):
    """Classe de uma página pelo texto, ou None. A ordem importa: ver comentários."""
    if identificar_pagina(texto)[0]:
        return 'COMPROVANTE'            # layouts de pagamento que o módulo de comprovantes lê
    t = _norm(texto)
    # Antes do boleto: a DANFE pode citar boleto/duplicata, e o boleto não cita DANFE
    if re.search(r'\bDANFE\b|\bDANFSE\b|DOCUMENTO AUXILIAR D[AE] (NOTA|NFS)|CHAVE DE ACESSO', t):
        return 'NOTA FISCAL'
    if re.search(r'NOTA FISCAL (DE|ELETRONICA DE) SERVICOS?|\bNFS-?E\b.{0,200}(PRESTADOR|TOMADOR)'
                 r'|(PRESTADOR|TOMADOR) D[EO]S? SERVICOS?', t):
        return 'NOTA FISCAL'
    # Fatura com o boleto na mesma página
    if re.search(r'\bFATURA (DE|N[O.]?|NUMERO)\b.{0,40}(LOCACAO|SERVICO|\d)|NOTA DE DEBITO', t):
        return 'FATURA'
    if re.search(r'FICHA DE COMPENSACAO|RECIBO DO (PAGADOR|SACADO)|LINHA DIGITAVEL', t) or \
            re.search(r'\b\d{5}\.?\d{5} \d{5}\.?\d{6} \d{5}\.?\d{6} \d \d{14}\b', t):
        return 'BOLETO'
    if re.search(r'COMPROVANTE DE (PAGAMENTO|TRANSFERENCIA|TRANSACAO|PIX)', t):
        return 'COMPROVANTE'
    if re.search(r'BOLETIM DE MEDICAO|PLANILHA DE MEDICAO|MEDICAO DE (SERVICOS?|CONTRATO)', t):
        return 'MEDICAO'
    if re.search(r'\bFATURA\b', t):
        return 'FATURA'
    if re.search(r'\bRECIBO\b|\bRECEBI(EMOS)?\b.{0,80}\b(IMPORTANCIA|QUANTIA|VALOR)\b', t):
        return 'RECIBO'
    return None


def _pelo_codigo(page):
    """Classe da página pelos códigos de barras: funciona em documento digitalizado."""
    for largura in (1500, 2500):   # px; digitalizações podem ter folhas enormes
        zoom = largura / page.rect.width
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY)
        img = Image.frombuffer('L', (pix.width, pix.height), pix.samples, 'raw', 'L', pix.stride, 1)
        boleto = False
        for c in zxingcpp.read_barcodes(img):
            digitos = c.text.isdigit() and len(c.text) == 44
            if c.format == zxingcpp.BarcodeFormat.Code128 and digitos:
                return 'NOTA FISCAL'                    # chave de acesso da DANFE
            if c.format == zxingcpp.BarcodeFormat.QRCode and 'nfse' in c.text.lower():
                return 'NOTA FISCAL'
            # 44 dígitos em ITF: boleto bancário; começando com 8 é conta de consumo ou guia
            boleto |= c.format == zxingcpp.BarcodeFormat.ITF and digitos and c.text[0] != '8'
        if boleto:
            return 'BOLETO'
    return None


def _pelo_nome(nome):
    n = re.sub(r'[^A-Z0-9]+', ' ', _norm(Path(nome).stem))
    for classe, padrao in (
            ('COMPROVANTE', r'\bCOMPROVANTE|\bCOMP PG'),
            ('BOLETO', r'\bBOLETOS?\b|\bBOL\b'),
            ('MEDICAO', r'\bMEDICAO\b|\bBM\b'),
            ('NOTA FISCAL', r'\bN ?FS?E?\b|\bNFS?E?\d|\bDANFE\b|\bNOTA'),
            ('FATURA', r'\bFATURA\b|\bFAT\b'),
            ('RECIBO', r'\bRECIBO\b|\bREC\b')):
        if re.search(padrao, n):
            return classe
    return None


def abrir(caminho):
    """Abre PDF ou imagem como documento PDF; exceção se não for possível ler."""
    if caminho.suffix.lower() in IMAGENS:
        with fitz.open(caminho) as img:
            doc = fitz.open('pdf', img.convert_to_pdf())
    else:
        doc = fitz.open(caminho)
        if not doc.is_pdf:
            doc.close()
            raise ValueError('formato não suportado')
    if doc.needs_pass:
        doc.close()
        raise ValueError('protegido por senha')
    if not len(doc):
        doc.close()
        raise ValueError('sem páginas')
    return doc


def classificar(caminho, nome):
    """(classe, motivo, páginas) do anexo.

    motivo só vem preenchido quando algo precisa de conferência. páginas são as que entram
    no PDF (nota e boleto no mesmo arquivo: só a nota), ou None para todas.
    """
    if caminho.suffix.lower() == '.xml':
        return 'XML', '', None
    try:
        with abrir(caminho) as doc:
            textos = [p.get_text() for p in doc]
            # Página sem texto: tenta os códigos de barras
            paginas = [_pelo_conteudo(t) if t.strip() else _pelo_codigo(p)
                       for t, p in zip(textos, doc)]
    except Exception as e:
        motivo = str(e) if isinstance(e, ValueError) else type(e).__name__
        return 'ILEGIVEL', f'arquivo não pode ser aberto ({motivo})', None
    # Um PDF pode juntar nota, boleto e comprovante: basta uma página de nota para entrar
    manter = [n for n, c in enumerate(paginas) if c is None or c in ENTRAM]
    # Digitalizada, depois da 1ª e sem código legível: pode ser a continuação da nota ou um
    # boleto com o código cortado no scanner. Entra, mas avisa
    duvida = [n + 1 for n in manter if n and paginas[n] is None and not textos[n].strip()]
    lista = ', '.join(map(str, duvida))
    aviso = ('' if not duvida else
             f'confira se a página {lista} é da nota ou de um boleto' if len(duvida) == 1 else
             f'confira se as páginas {lista} são da nota ou de um boleto')
    for classe in paginas:
        if classe in ENTRAM:
            return classe, aviso, manter
    pelo_nome = _pelo_nome(nome)
    lida = next((c for c in paginas if c), None)
    # Nota digitalizada seguida do boleto: a 1ª página não tem código, mas o nome diz o que é
    if pelo_nome in ENTRAM and paginas[0] is None and manter:
        return pelo_nome, aviso, manter
    if lida and any(c is None and not t.strip() for c, t in zip(paginas, textos)):
        return CONFERIR, f'parece {lida.lower()}, mas tem página sem texto legível', None
    if lida and pelo_nome in ENTRAM:
        return CONFERIR, f'o nome indica {pelo_nome.lower()}, mas o conteúdo parece {lida.lower()}', None
    if lida or pelo_nome:
        return lida or pelo_nome, '', None
    return CONFERIR, ('tipo não identificado' if any(t.strip() for t in textos)
                      else 'documento sem texto legível'), None


def analisar(pasta, tipos):
    """Junta títulos e anexos, na ordem do relatório, e decide o que entra no PDF."""
    dados = json.loads((pasta / TITULOS).read_text(encoding='utf-8'))
    try:
        downloads = json.loads((pasta / DOWNLOADS).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise SystemExit('ERRO: nenhum documento foi baixado para este período.')
    itens, por_titulo = [], {}
    for t in dados['titulos']:
        if t['tipo'] not in tipos:
            continue
        if t['titulo'] in por_titulo:   # outra parcela do mesmo título: um conjunto de anexos basta
            por_titulo[t['titulo']]['valor'] += t['valor']
            continue
        item = {**t, 'entra': [], 'fora': [], 'avisos': []}
        por_titulo[t['titulo']] = item
        itens.append(item)
        down = downloads.get(t['titulo'], {'status': 'FALHA', 'arquivos': []})
        vistos = set()
        for a in down['arquivos']:
            caminho = pasta / ANEXOS_DIR / t['titulo'] / a['arquivo']
            if not caminho.exists():
                item['avisos'].append(f"{a['nome']}: arquivo não encontrado na pasta")
                continue
            digest = hashlib.sha1(caminho.read_bytes()).hexdigest()
            if digest in vistos:
                continue
            vistos.add(digest)
            classe, motivo, paginas = classificar(caminho, a['nome'])
            reg = {'nome': a['nome'], 'caminho': str(caminho), 'classe': classe,
                   'paginas': paginas}
            if motivo:
                item['avisos'].append(f"{a['nome']}: {motivo}")
            item['entra' if classe in ENTRAM else 'fora'].append(reg)
        if down['status'] != 'OK':
            item['situacao'] = 'FALHA NO DOWNLOAD'
        elif not item['entra'] and not item['avisos']:
            item['situacao'] = 'SEM DOCUMENTO'
        elif item['avisos']:
            item['situacao'] = 'CONFERIR'
        else:
            item['situacao'] = 'OK'
    return dados, itens


def detalhar(item):
    """Explicação curta da situação do título."""
    partes = list(item['avisos'])
    if item['situacao'] == 'SEM DOCUMENTO':
        classes = sorted({a['classe'].lower() for a in item['fora']})
        partes.append(f"anexos: {', '.join(classes)}" if classes else 'nenhum anexo no SIENGE')
    return '; '.join(partes)


def _reais(v):
    return f'{v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


class _Resumo:
    """Páginas de resumo (A4) no início do PDF."""
    COLUNAS = ((36, 'Título'), (84, 'Documento'), (166, 'Credor'), (392, 'Valor (R$)'),
               (452, 'Página'), (490, 'Situação'))

    def __init__(self):
        self.doc = fitz.open()
        self.y = 999

    def _nova(self):
        self.page = self.doc.new_page(width=595, height=842)
        self.y = 48

    def linha(self, celulas, negrito=False, cor=(0, 0, 0), tam=8, altura=13):
        if self.y > 800:
            self._nova()
        fonte = 'hebo' if negrito else 'helv'
        for i, (x, texto) in enumerate(celulas):
            limite = (celulas[i + 1][0] if i + 1 < len(celulas) else 565) - x - 4
            texto = str(texto)
            while texto and fitz.get_text_length(texto, fonte, tam) > limite:
                texto = texto[:-1]
            self.page.insert_text((x, self.y), texto, fontname=fonte, fontsize=tam, color=cor)
        self.y += altura
        return self.page, self.y

    def cabecalho(self):
        self.linha([(x, n) for x, n in self.COLUNAS], negrito=True)


VERMELHO = (0.75, 0.1, 0.1)


def _paginas_do_resumo(dados, itens, pagina_de, tipos):
    """Monta o resumo. Retorna (doc, [(página do resumo, y, item)]) para criar os links."""
    r = _Resumo()
    r._nova()
    r.linha([(36, 'Notas, recibos e faturas')], negrito=True, tam=15, altura=20)
    r.linha([(36, f"{dados['empresa']}   |   Vencimentos de {dados['inicio']} a {dados['fim']}")], tam=9)
    r.linha([(36, f"Tipos incluídos: {', '.join(tipos)}   |   {len(itens)} títulos")], tam=9, altura=20)

    pend = [i for i in itens if i['situacao'] != 'OK']
    if pend:
        r.linha([(36, f'Atenção: {len(pend)} título(s) precisam de conferência')],
                negrito=True, cor=VERMELHO, tam=10, altura=15)
        for i in pend:
            detalhe = detalhar(i)
            r.linha([(36, f"{i['titulo']}  {i['credor'][:45]}  -  {i['situacao'].capitalize()}"
                          + (f' ({detalhe})' if detalhe else ''))], cor=VERMELHO)
        r.y += 10

    links, vencimento = [], None
    for i in itens:
        if i['vencimento'] != vencimento:
            vencimento = i['vencimento']
            if r.y > 750:
                r._nova()
            r.y += 5
            r.linha([(36, f'Vencimento {vencimento}')], negrito=True, tam=9)
            r.cabecalho()
        pag = pagina_de.get(i['titulo'])
        page, y = r.linha([(x, v) for (x, _), v in zip(r.COLUNAS, (
            i['titulo'], f"{i['tipo']} {i['numero']}", i['credor'], _reais(i['valor']),
            pag or '-', i['situacao'].capitalize()))],
            cor=(0, 0, 0) if i['situacao'] == 'OK' else VERMELHO)
        if pag:
            links.append((page.number, y, pag))
    return r.doc, links


def _reduzir_imagens(doc):
    """Digitalizações a 300 dpi vão a 200 dpi, para o PDF caber em um e-mail."""
    feitas = set()
    for page in doc:
        for img in page.get_images():
            xref, mascara = img[0], img[1]
            if xref in feitas or mascara or img[8] != 'DCTDecode':
                continue
            feitas.add(xref)
            areas = page.get_image_rects(xref)
            if not areas:
                continue
            escala = max(max(r.width, r.height) for r in areas) / 72 * 200 / max(img[2], img[3])
            if escala > 0.85:
                continue
            try:
                dados = doc.extract_image(xref)['image']
                pil = Image.open(io.BytesIO(dados))
                if pil.mode not in ('L', 'RGB'):
                    continue
                menor = pil.resize((round(pil.width * escala), round(pil.height * escala)),
                                   Image.LANCZOS)
                saida = io.BytesIO()
                menor.save(saida, 'JPEG', quality=80)
                if saida.tell() < len(dados):
                    doc.update_stream(xref, saida.getvalue(), compress=False)
                    for chave, valor in (('Filter', '/DCTDecode'), ('DecodeParms', 'null'),
                                         ('Width', str(menor.width)), ('Height', str(menor.height))):
                        doc.xref_set_key(xref, chave, valor)
            except Exception as e:
                print(f'  AVISO: imagem mantida no tamanho original ({type(e).__name__})')


def consolidar(pasta, tipos):
    dados, itens = analisar(pasta, tipos)
    if not itens:
        raise SystemExit('ERRO: nenhum título dos tipos escolhidos neste período.')

    corpo, marcas = fitz.open(), []
    inicio_de, retiradas = {}, 0
    for i in itens:
        for a in list(i['entra']):
            try:
                with abrir(Path(a['caminho'])) as doc:
                    antes = len(corpo)
                    if a['paginas'] is not None and len(a['paginas']) < len(doc):
                        retiradas += len(doc) - len(a['paginas'])
                        doc.select(a['paginas'])
                    corpo.insert_pdf(doc)
            except Exception as e:
                i['avisos'].append(f"{a['nome']}: não foi possível incluir ({type(e).__name__})")
                i['situacao'] = 'CONFERIR'
                i['entra'].remove(a)
                i['fora'].append(a)
                continue
            if i['titulo'] not in inicio_de:
                inicio_de[i['titulo']] = antes
                marcas.append([1, f"{i['titulo']} - {i['tipo']} {i['numero']} - {i['credor']}", antes])

    # O resumo vem antes, e o número de páginas dele desloca as demais
    n = len(_paginas_do_resumo(dados, itens, {t: 9999 for t in inicio_de}, tipos)[0])
    pagina_de = {t: p + n + 1 for t, p in inicio_de.items()}
    final, links = _paginas_do_resumo(dados, itens, pagina_de, tipos)
    assert len(final) == n
    if len(corpo):
        _reduzir_imagens(corpo)
        final.insert_pdf(corpo)
    for num, y, pag in links:
        final[num].insert_link({'kind': fitz.LINK_GOTO, 'from': fitz.Rect(36, y - 22, 565, y - 10),
                                'page': pag - 1})
    final.set_toc([[1, 'Resumo', 1]] + [[nv, tit, p + n + 1] for nv, tit, p in marcas])

    a, b = (d.replace('/', '-') for d in (dados['inicio'], dados['fim']))
    destino = pasta / f'NOTAS_E_RECIBOS_{a}_a_{b}.pdf'
    try:
        final.save(destino, garbage=3, deflate=True)
    except Exception as e:
        raise SystemExit(f'ERRO: não foi possível gravar {destino.name} ({type(e).__name__}). '
                         'Se ele estiver aberto, feche e tente de novo.')
    contagem = {}
    for i in itens:
        contagem[i['situacao']] = contagem.get(i['situacao'], 0) + 1
    (pasta / RESUMO).write_text(json.dumps(
        {'pdf': str(destino), 'paginas': len(final), 'retiradas': retiradas,
         'contagem': contagem, 'titulos': itens},
        ensure_ascii=False, indent=2), encoding='utf-8')
    if retiradas:
        print(f'  {retiradas} pagina(s) de boleto ou comprovante ficaram fora do PDF')
    return destino, itens, contagem


def imprimir_resumo(destino, itens, contagem):
    print(f'\n=== RESUMO ({len(itens)} títulos) ===')
    for situacao, quantidade in contagem.items():
        print(f'  {situacao}: {quantidade}')
    for i in itens:
        if i['situacao'] != 'OK':
            print(f"  {i['titulo']} {i['credor']}: {i['situacao']}"
                  + (f' ({detalhar(i)})' if detalhar(i) else ''))
    print(f'PDF: {destino}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pasta', required=True, help='Pasta do período (com TITULOS.json)')
    parser.add_argument('--tipos', default='NF,NFS,REC,FAT', type=lista_tipos,
                        help='Tipos separados por virgula, ou TODOS')
    args = parser.parse_args()
    pasta = Path(args.pasta)
    dados = json.loads((pasta / TITULOS).read_text(encoding='utf-8'))
    tipos = args.tipos or list(dict.fromkeys(t['tipo'] for t in dados['titulos']))
    imprimir_resumo(*consolidar(pasta, tipos))


if __name__ == '__main__':
    main()
