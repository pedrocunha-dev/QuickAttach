"""Baixa do SIENGE os anexos dos títulos do período. Só leitura: não abre o título em edição."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import quote, urljoin

from playwright.sync_api import sync_playwright

import sienge_comum as comum
from navegador import launch_browser, new_context
from notas_consolidar import ANEXOS_DIR, DOWNLOADS, FORMATOS, conferir, gerar, imprimir_resumo
from notas_relatorio import emitir
from notas_titulos import TITULOS, data_valida, gravar_titulos, lista_tipos

TENTATIVAS = 3
ESPERA_LISTA = 20000   # ms por título
LISTA = comum.SIENGE_URL + 'CPG/gridAnexosTitulo.do?entity.tituloPK.nuTitulo='

# As duas listas da aba Anexos: a do título e a da medição de contrato (preenchida por script)
_JS_LINKS = r"""() => [...document.querySelectorAll('a[href*="execDownloadAnexo"]')]
    .map(a => ({href: a.getAttribute('href'), tr: a.closest('tr')}))
    .filter(x => x.tr && x.tr.style.display !== 'none' && /=.*\d/.test(x.href))
    .map(x => ({href: x.href,
                nome: (x.tr.querySelector('input[id*="nmAnexo"], input[id*="nomeAnexo"]') || {}).value || '',
                texto: x.tr.innerText.trim()}))"""


def nome_seguro(nome, usados):
    """Nome de arquivo válido no Windows e único dentro da pasta do título."""
    p = Path(re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', nome).strip(' .') or 'anexo')
    base, ext = p.stem[:90].strip(' .') or 'anexo', p.suffix[:10]
    candidato, n = base + ext, 2
    while candidato.lower() in usados:
        candidato, n = f'{base} ({n}){ext}', n + 1
    usados.add(candidato.lower())
    return candidato


def _nome_na_linha(texto):
    """Nome do arquivo no texto da linha (a lista da medição não tem campo próprio para ele)."""
    partes = [p.strip() for p in re.split(r'[\t\n]+', texto) if p.strip()]
    com_extensao = [p for p in partes if re.search(r'\.\w{2,5}$', p)]
    return (com_extensao or partes or ['anexo'])[-1]


def listar_anexos(page, frame, titulo):
    """[{nome, href}] dos anexos do título e da medição de contrato vinculada a ele."""
    with page.expect_response(lambda r: 'buscaAnexoMedicaoVinculadoAoTitulo' in r.url,
                              timeout=ESPERA_LISTA) as info:
        frame.goto(LISTA + quote(titulo), timeout=ESPERA_LISTA)
    resposta = info.value.text()
    if '_handleResponse' not in resposta:
        raise RuntimeError('o SIENGE não informou os anexos da medição')
    esperados = len(re.findall(r'\.nomeAnexo\s*=', resposta))
    if f'nuTitulo={titulo}' not in frame.url:
        raise RuntimeError('o SIENGE abriu outra pagina')
    anexos = {}
    for _ in range(20):   # a lista da medição é desenhada logo após a resposta
        anexos = {a['href']: a for a in frame.evaluate(_JS_LINKS)}
        if sum('execDownloadAnexoME' in h for h in anexos) >= esperados:
            break
        page.wait_for_timeout(250)
    else:
        raise RuntimeError('a lista de anexos da medição não carregou')
    m = re.search(r'Quantidade de registros:\s*(\d+)', frame.inner_text('body'))
    do_titulo = sum('execDownloadAnexoTitulo' in h for h in anexos)
    if not m or int(m.group(1)) != do_titulo:
        raise RuntimeError(f"lista incompleta ({do_titulo} de {m.group(1) if m else '?'} anexos)")
    return [{'href': h, 'nome': a['nome'] or _nome_na_linha(a['texto'])}
            for h, a in anexos.items()]


def baixar_titulo(ctx, page, frame, titulo, pasta):
    """Baixa os anexos do título. Exceção se algum não vier: o título inteiro é repetido."""
    anexos = listar_anexos(page, frame, titulo)
    destino = pasta / ANEXOS_DIR / titulo
    arquivos, usados = [], set()
    for a in anexos:
        url = urljoin(comum.SIENGE_URL, a['href'].replace(' ', '%20'))
        resp = ctx.request.get(url, timeout=60000)
        corpo = resp.body()
        tipo = resp.headers.get('content-type', '').lower()
        # Sessão vencida ou erro do SIENGE chega como página HTML com status 200
        if not resp.ok or not corpo or ('html' in tipo and not a['nome'].lower().endswith(('.htm', '.html'))):
            raise RuntimeError(f"{a['nome']}: download recusado (status {resp.status}, {tipo or 'sem tipo'})")
        destino.mkdir(parents=True, exist_ok=True)
        arquivo = nome_seguro(a['nome'], usados)
        (destino / arquivo).write_bytes(corpo)
        arquivos.append({'nome': a['nome'], 'arquivo': arquivo})
    return arquivos


def _ler_registro(pasta):
    try:
        return json.loads((pasta / DOWNLOADS).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _resolvido(feitos, titulo):
    """Título sem anexo é sempre consultado de novo: a nota pode ter sido anexada depois."""
    d = feitos.get(titulo, {})
    return d.get('status') == 'OK' and bool(d['arquivos'])


def tudo_baixado(pasta, titulos):
    feitos = _ler_registro(pasta)
    return all(_resolvido(feitos, t) for t in titulos)


def processar(ctx, page, titulos, pasta, refazer=False):
    """Baixa todos os títulos; repete os que falharam e continua de onde parou."""
    registro = pasta / DOWNLOADS
    feitos = _ler_registro(pasta)

    def salvar():
        registro.write_text(json.dumps(feitos, ensure_ascii=False, indent=2), encoding='utf-8')

    pendentes = [t for t in titulos if refazer or not _resolvido(feitos, t)]
    if len(pendentes) < len(titulos):
        print(f'  {len(titulos) - len(pendentes)} títulos já baixados antes')
    # Um título repetido agora não pode herdar o resultado antigo se esta tentativa falhar
    for t in pendentes:
        feitos[t] = {'status': 'FALHA', 'arquivos': []}
    salvar()

    concluidos = len(titulos) - len(pendentes)
    for tentativa in range(1, TENTATIVAS + 1):
        if not pendentes:
            break
        if tentativa > 1:
            print(f'\nTentativa {tentativa}/{TENTATIVAS}: {len(pendentes)} título(s) pendente(s)')
            page.wait_for_timeout(3000)
        try:
            frame = comum.abrir_moldura(page)
        except Exception as e:
            print(f'  AVISO: {str(e).splitlines()[0]}')
            continue
        falhas = []
        for t in pendentes:
            try:
                arquivos = baixar_titulo(ctx, page, frame, t, pasta)
            except Exception as e:
                falhas.append(t)
                print(f'  AVISO: título {t}: {str(e).splitlines()[0]}')
                frame = page.frame(name=comum.MOLDURA) or frame
                continue
            feitos[t] = {'status': 'OK', 'arquivos': arquivos}
            salvar()
            concluidos += 1
            print(f'[{concluidos}/{len(titulos)}] título {t}: {len(arquivos)} anexo(s)')
        pendentes = falhas
    return pendentes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    origem = parser.add_mutually_exclusive_group(required=True)
    origem.add_argument('--relatorio', help='PDF do relatório Contas a Pagar já emitido')
    origem.add_argument('--pasta', help='Pasta de um período já processado')
    origem.add_argument('--data-inicio', type=data_valida, help='DD/MM/AAAA: emite o relatório no SIENGE')
    parser.add_argument('--data-fim', type=data_valida, help='DD/MM/AAAA')
    parser.add_argument('--empresa', default='12', help='Codigo da empresa (com --data-inicio)')
    parser.add_argument('--tipos', default='NF,NFS,REC,FAT', type=lista_tipos,
                        help='Tipos separados por virgula, ou TODOS')
    parser.add_argument('--refazer', action='store_true', help='Baixa de novo o que já foi baixado')
    parser.add_argument('--formato', choices=FORMATOS,
                        help='Gera tambem o PDF; sem isto, termina na conferencia')
    args = parser.parse_args()
    if args.data_inicio and not args.data_fim:
        parser.error('informe --data-fim')

    pasta = dados = None
    if args.relatorio:
        pasta, dados = gravar_titulos(args.relatorio)
    elif args.pasta:
        pasta = Path(args.pasta)
        dados = json.loads((pasta / TITULOS).read_text(encoding='utf-8'))

    # Emissão e download no mesmo acesso: o SIENGE pede um código por e-mail a cada login
    falhas = []
    with sync_playwright() as p:
        browser = ctx = page = None

        def entrar():
            nonlocal browser, ctx, page
            if browser is None:
                browser = launch_browser(p, headless=False)
                ctx = new_context(browser)
                page = comum.login_sienge(ctx.new_page(), *comum.read_credentials())

        if dados is None:
            entrar()
            pasta, dados = emitir(ctx, page, args.data_inicio, args.data_fim, args.empresa)
        print(f'PASTA={pasta}')
        tipos = args.tipos or list(dict.fromkeys(t['tipo'] for t in dados['titulos']))
        titulos = list(dict.fromkeys(t['titulo'] for t in dados['titulos'] if t['tipo'] in tipos))
        if not titulos:
            raise SystemExit('ERRO: nenhum título dos tipos escolhidos neste período.')
        print(f"{len(dados['titulos'])} títulos no período, {len(titulos)} dos tipos escolhidos")
        if args.refazer or not tudo_baixado(pasta, titulos):
            entrar()
            falhas = processar(ctx, page, titulos, pasta, args.refazer)
        else:
            print('Todos os documentos já foram baixados antes.')
        if browser:
            browser.close()
    if falhas:
        print(f"\nAVISO: {len(falhas)} título(s) sem download: {', '.join(falhas)}")

    print('\nConferindo os documentos...')
    imprimir_resumo(conferir(pasta, tipos))
    if args.formato:
        gerar(pasta, args.formato)


if __name__ == '__main__':
    main()
