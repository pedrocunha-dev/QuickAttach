#!/usr/bin/env python3
"""Gera o manual da cliente em dist/Manual-Anexa-Facil.pdf, com telas reais e dados fictícios."""
import re
import sys
import tempfile
from pathlib import Path

import fitz
from playwright.sync_api import sync_playwright

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
sys.path.insert(0, str(RAIZ))
from api import APP_VERSION  # noqa: E402

SAIDA = RAIZ / 'dist' / 'Manual-Anexa-Facil.pdf'

MARCAR = '''seletores => {
  document.querySelectorAll('.marca-manual').forEach(e => e.remove());
  seletores.forEach((s, i) => {
    // '>' à direita, '<' à esquerda, '^' acima; sem prefixo, no canto do elemento
    const onde = '<>^'.includes(s[0]) ? s[0] : '';
    const r = document.querySelector(onde ? s.slice(1) : s).getBoundingClientRect();
    const [x, y] = { '>': [r.right + 6, r.top - 3], '<': [r.left - 36, r.top - 3], '^': [r.left + r.width / 2 - 15, r.top - 26] }[onde]
      || [r.left - 15, r.top - 15];
    const m = document.createElement('div');
    m.className = 'marca-manual'; m.textContent = i + 1;
    m.style.cssText = `position:fixed;z-index:99;left:${Math.max(x, 2)}px;top:${Math.max(y, 2)}px;` +
      'width:30px;height:30px;border-radius:50%;background:#c2261c;color:#fff;font:700 17px/30px sans-serif;' +
      'text-align:center;box-shadow:0 0 0 3px #fff';
    document.body.append(m);
  });
}'''


def telas(browser, pasta: Path, versao: str) -> None:
    page = browser.new_page(viewport={'width': 1120, 'height': 700}, device_scale_factor=2)
    page.add_init_script(f'window.__versao = {versao!r};' + (AQUI / 'exemplo.js').read_text(encoding='utf-8'))
    page.goto((RAIZ / 'interface' / 'index.html').as_uri())
    page.wait_for_selector('#tela-inicio:not([hidden])')

    def foto(nome, marcas=(), altura=700, no_fim=False):
        page.set_viewport_size({'width': 1120, 'height': altura})
        if no_fim:
            page.evaluate("document.querySelector('main').scrollTop = 1e6")
        page.wait_for_timeout(200)
        page.evaluate(MARCAR, list(marcas))
        page.screenshot(path=str(pasta / f'{nome}.png'))
        page.evaluate(MARCAR, [])

    page.click('[data-tela=config]')
    foto('config', altura=430)
    page.click('[data-tela=comprovantes]')
    page.click('#c-adicionar')
    page.wait_for_selector('#c-arquivos li')
    foto('c1', ['#c-adicionar', '#c-arquivos', '^#c-data', '#c-separar'], altura=640)
    page.click('#c-separar')
    page.click('#passo-1.ativo #c-emitir')
    page.wait_for_selector('#passo-revisao.ativo')
    foto('c2', ['>.sugestao legend', '<.sugestao label', '<.sugestao label:last-child', '#c-confirmar'], altura=930)
    page.check('input[name=s0][value="0"]')
    page.check('input[name=s1][value="0"]')
    page.click('#c-confirmar')
    page.click('#passo-2.ativo #c-anexar')
    page.wait_for_selector('#c-resultado .resultado')
    foto('c3', altura=420, no_fim=True)
    page.click('[data-tela=notas]')
    # Início de outra sessão: sem o rodapé da rotina anterior
    page.evaluate("document.getElementById('andamento').hidden = true")
    foto('n1', ['.abas', '^#n-inicio', '#n-tipos', '<#n-refazer', '#n-baixar'], altura=520)
    page.click('#n-baixar')
    page.wait_for_selector('#parar:not([hidden])')
    page.evaluate("__eventos.push({tipo:'progresso',feito:12,total:27})")
    page.wait_for_function("document.getElementById('status').textContent.startsWith('12')")
    page.wait_for_timeout(500)
    page.locator('#andamento').screenshot(path=str(pasta / 'n2.png'))
    page.evaluate('__notas()')
    page.wait_for_selector('#n-resultado .resultado')
    page.click('.formato button')
    page.wait_for_selector('.formato .principal')
    foto('n3', ['<#n-resultado h2', '<#n-resultado table', '<.formato', '<.formato:nth-of-type(2)', '#n-resultado .simples'],
         altura=680, no_fim=True)
    page.close()


def imprimir(browser, origem: Path, saida: Path, titulo: str, rodape: str, trocas: dict) -> None:
    """HTML -> PDF, com sumário ({{p-<id da seção>}}), marcadores e rodapé."""
    html = origem.read_text(encoding='utf-8')
    for de, para in trocas.items():
        html = html.replace('{{%s}}' % de, para)
    saida.parent.mkdir(exist_ok=True)
    fonte = origem.with_name('_' + origem.name)   # ao lado do original, por causa do ícone
    paginas = {}
    try:
        for _ in range(2):   # a 1ª passada descobre em que página cai cada seção
            fonte.write_text(re.sub(r'\{\{p-(\w+)\}\}', lambda m: str(paginas.get(m[1], 0)), html),
                             encoding='utf-8')
            page = browser.new_page()
            page.goto(fonte.as_uri(), wait_until='load')
            titulos = page.evaluate("Object.fromEntries([...document.querySelectorAll('section[id]')]"
                                    ".map(s => [s.id, s.querySelector('h1').textContent]))")
            page.pdf(path=str(saida), prefer_css_page_size=True, print_background=True, outline=True, tagged=True)
            page.close()
            with fitz.open(saida) as doc:
                paginas = {i: next(n + 1 for n, pg in enumerate(doc) if n > 1 and any(
                    s['text'].strip() == t and s['size'] > 18
                    for b in pg.get_text('dict')['blocks'] for l in b.get('lines', []) for s in l['spans']))
                    for i, t in titulos.items()}
    finally:
        fonte.unlink(missing_ok=True)
    with fitz.open(saida) as doc:
        for n, pg in enumerate(doc):
            if n:
                pg.insert_text((48, 818), rodape, fontsize=8.5, color=(.34, .38, .47))
                pg.insert_text((530, 818), str(n + 1), fontsize=8.5, color=(.34, .38, .47))
        doc.set_metadata({'title': titulo, 'author': 'Pedro Cunha'})
        doc.saveIncr()
        print(f'{saida} ({len(doc)} páginas, {saida.stat().st_size / 1e6:.1f} MB) {paginas}')


def main() -> None:
    versao = sys.argv[1] if len(sys.argv) > 1 else APP_VERSION
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch()
        telas(browser, Path(tmp), versao)
        imprimir(browser, AQUI / 'manual.html', SAIDA, 'Anexa Fácil: manual de uso', f'Anexa Fácil {versao}',
                 {'versao': versao, 'img': Path(tmp).as_uri()})
        browser.close()


if __name__ == '__main__':
    main()
