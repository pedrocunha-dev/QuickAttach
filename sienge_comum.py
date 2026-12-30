"""Acesso ao SIENGE usado por todos os módulos: credenciais e login."""
import json
import time
from pathlib import Path

import requests

from config import pasta_dados

SIENGE_URL = 'https://escolengenharia.sienge.com.br/sienge/'
MOLDURA = 'anexaFacil'


def _find_credentials():
    """Procura sienge_credentials.json na pasta dos scripts e depois na pasta de dados."""
    for d in (Path(__file__).parent, pasta_dados()):
        p = d / 'sienge_credentials.json'
        if p.exists():
            return p
    raise SystemExit(
        'ERRO: sienge_credentials.json não encontrado. Crie o arquivo em '
        f'{Path(__file__).parent} com {{"login": "...", "senha": "..."}}'
    )


def read_credentials():
    creds = json.loads(_find_credentials().read_text(encoding='utf-8'))
    return creds['login'], creds['senha']


def _preencher_usuario(page, login):
    """Passa pela página "Entrar com Sienge ID", quando ela aparece, e envia o e-mail."""
    campo = page.locator('input[name="email"]:visible, input[type="email"]:visible, '
                         'input[name="username"]:visible').first
    entrar = page.locator('#btnEntrarComSiengeID:visible, '
                          'button:has-text("Entrar com Sienge ID"):visible').first
    campo.or_(entrar).first.wait_for(timeout=30000)
    if not campo.is_visible():
        entrar.click()
        campo.wait_for(timeout=30000)
    for _ in range(5):   # a página pode limpar o campo enquanto termina de carregar
        campo.fill(login)
        page.wait_for_timeout(300)
        if campo.input_value() == login:
            break
    page.locator('button[type="submit"]:visible').first.click()


def login_sienge(page, login, senha):
    print('[1] Abrindo SIENGE...')
    page.goto(SIENGE_URL, timeout=30000)
    try:
        _preencher_usuario(page, login)
    except Exception as e:
        print(f'  AVISO: usuário não preenchido automaticamente ({type(e).__name__})')
        print('  ATENÇÃO: digite o e-mail do SIENGE no navegador e clique em Continuar.')

    # A etapa da senha pode demorar: sem esperar por ela, o login parava sem aviso
    try:
        page.wait_for_selector('input[type="password"]', state='visible', timeout=60000)
        page.fill('input[type="password"]', senha)
        page.click('button[type="submit"]')
    except Exception as e:
        print(f'  AVISO: senha não preenchida automaticamente ({type(e).__name__}); '
              'digite-a no navegador.')

    print('[2] Aguardando login/MFA (complete no browser se solicitado)...')
    if 'multifactor-authentication' in page.url:
        print('  MFA detectado — complete a verificacao no browser e aguarde.')

    # Aguarda navegação para qualquer URL fora do domínio login.sienge.com.br
    try:
        page.wait_for_url(
            lambda url: (
                'escolengenharia.sienge.com.br' in url and
                'login.sienge.com.br' not in url
            ),
            timeout=600000,
        )
    except Exception as e:
        raise SystemExit('ERRO: o login no SIENGE não foi concluído '
                         f'({type(e).__name__}). Tente novamente.')

    # O SIENGE aceita uma sessão por usuário e pergunta se deve desconectar a outra. Quem
    # decide é a pessoa: pode haver alguém trabalhando com o mesmo usuário.
    avisou, limite = False, time.time() + 40
    while time.time() < limite:
        time.sleep(2)
        try:
            texto = page.inner_text('body')
        except Exception:
            continue
        if 'Olá' in texto or page.query_selector('[aria-label="FIN"]'):
            break
        if 'já está conectado' in texto and not avisou:
            avisou, limite = True, time.time() + 600
            print('  ATENÇÃO: este usuário já está conectado ao SIENGE em outro lugar. '
                  'No navegador, clique em PROSSEGUIR para desconectar a outra sessão, '
                  'ou em CANCELAR.')
    else:
        if avisou:
            raise SystemExit('ERRO: o login foi interrompido porque o usuário já estava '
                             'conectado ao SIENGE em outro lugar.')
    print(f'  Login OK! ({page.url[:80]})')
    time.sleep(2)
    return page


def abrir_moldura(page):
    """Cria na página do SIENGE uma moldura (iframe) própria, onde as telas clássicas abrem.

    Fora de uma moldura, essas telas redirecionam para o login.
    """
    page.goto(SIENGE_URL, timeout=60000)
    page.wait_for_selector('[aria-label="FIN"]', timeout=60000)
    page.evaluate("""nome => {
        const f = document.createElement('iframe');
        f.name = nome;
        f.style.cssText = 'position:fixed;left:0;top:0;width:100%;height:100%;z-index:99999;background:#fff';
        document.body.appendChild(f);
    }""", MOLDURA)
    for _ in range(40):
        frame = page.frame(name=MOLDURA)
        if frame:
            return frame
        page.wait_for_timeout(250)
    raise RuntimeError('não foi possível preparar a página do SIENGE')


def baixar_relatorio(ctx, url):
    """Conteúdo do relatório com os cookies da sessão.

    Fora do contexto do navegador de propósito: a resposta não altera os cookies da sessão.
    """
    cookies = ctx.cookies(urls=[SIENGE_URL])
    return requests.get(url, timeout=120, headers={
        'Cookie': '; '.join(f"{c['name']}={c['value']}" for c in cookies),
        'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36',
        'Referer': 'https://escolengenharia.sienge.com.br/',
    }).content
