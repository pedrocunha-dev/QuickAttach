"""Emite no SIENGE o relatório "Contas a Pagar" (por data de vencimento) do período."""
import argparse
import re
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import TimeoutError as PWTimeout, sync_playwright

import sienge_comum as comum
from navegador import launch_browser, new_context
from notas_titulos import data_valida, gravar_titulos

FORMULARIO = comum.SIENGE_URL + 'CPG/filterContaPagar.do'

_JS_PREENCHER = """([id, valor]) => {
    const el = document.getElementById(id);
    Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set.call(el, valor);
    for (const ev of ['input', 'change', 'blur']) el.dispatchEvent(new Event(ev, {bubbles: true}));
    return el.value;
}"""


def _preencher(page, frame, inicio, fim, empresa):
    campo = '[id="entity.empresa.cdEmpresaView"]'
    frame.fill(campo, empresa)
    frame.press(campo, 'Tab')   # nunca Enter: aciona o Visualizar com as datas padrão
    for _ in range(40):
        page.wait_for_timeout(500)
        nome = frame.evaluate(
            'document.getElementById("entity.empresa.nmEmpresa")?.value || ""').strip()
        if nome:
            break
    else:
        raise SystemExit(f'ERRO: o SIENGE não carregou a empresa {empresa}. '
                         'Confira o codigo da empresa e tente novamente.')
    print(f'  Empresa: {empresa} - {nome}')
    for campo_id, valor in (('dtEmissaoInicio', inicio), ('dtEmissaoFim', fim)):   # = Vencimento
        if frame.evaluate(_JS_PREENCHER, [campo_id, valor]) != valor:
            raise SystemExit('ERRO: o SIENGE não aceitou o período informado.')
    frame.select_option('#flOrdenacao', 'V')
    print(f'  Vencimento: {inicio} a {fim}')


def emitir(ctx, page, inicio, fim, empresa):
    """Emite, confere e guarda o relatório. Retorna (pasta, dados) como gravar_titulos()."""
    print('Emitindo o relatório Contas a Pagar...')
    frame = comum.abrir_moldura(page)
    frame.goto(FORMULARIO, timeout=60000)
    frame.wait_for_selector('input[value="Visualizar"]', timeout=60000)
    _preencher(page, frame, inicio, fim, empresa)

    urls = []
    # Só o caminho: a página de espera leva o endereço do relatório como parâmetro
    ctx.on('response', lambda r: urls.append(r.url)
           if 'viewReportSPW' in urlsplit(r.url).path and r.ok else None)
    try:
        with ctx.expect_page(timeout=30000) as info:
            frame.click('input[value="Visualizar"]')
    except PWTimeout:
        if 'Não há registros' in frame.inner_text('body'):
            raise SystemExit(f'ERRO: o SIENGE não encontrou títulos com vencimento de {inicio} a {fim}.')
        raise SystemExit('ERRO: o SIENGE não abriu o relatório. Tente novamente.')
    aba = info.value
    for _ in range(240):   # períodos longos demoram
        if urls:
            break
        m = re.search(r'url=(/sienge/viewReportSPW[^&"]+)', aba.url)
        if m:
            urls.append(urljoin(comum.SIENGE_URL, m.group(1)))
        page.wait_for_timeout(500)
    if not urls:
        raise SystemExit('ERRO: o SIENGE demorou demais para gerar o relatório. Tente novamente.')

    for _ in range(20):
        page.wait_for_timeout(1500)   # o relatório ainda está sendo montado
        conteudo = comum.baixar_relatorio(ctx, urls[0])
        if conteudo[:4] == b'%PDF':
            break
    else:
        raise SystemExit('ERRO: o SIENGE não entregou o relatório em PDF. Tente novamente.')
    aba.close()

    with tempfile.TemporaryDirectory() as tmp:
        pdf = Path(tmp) / 'relatorio.pdf'
        pdf.write_bytes(conteudo)
        # O SIENGE pode devolver o relatório de outra consulta feita na mesma sessão
        return gravar_titulos(pdf, esperado=(inicio, fim, empresa))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-inicio', required=True, type=data_valida, help='DD/MM/AAAA')
    parser.add_argument('--data-fim', required=True, type=data_valida, help='DD/MM/AAAA')
    parser.add_argument('--empresa', default='12', help='Codigo da empresa')
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = launch_browser(p, headless=False)
        ctx = new_context(browser)
        page = comum.login_sienge(ctx.new_page(), *comum.read_credentials())
        pasta, dados = emitir(ctx, page, args.data_inicio, args.data_fim, args.empresa)
        browser.close()
    print(f"{len(dados['titulos'])} títulos no período")
    print(f'PASTA={pasta}')


if __name__ == '__main__':
    main()
