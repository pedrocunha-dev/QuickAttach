#!/usr/bin/env python3
"""Janela do Anexa Fácil. A tela fica em interface/ e as ações em api.py."""

import importlib
import os
import sys
import threading
import traceback

import config
from api import APP_VERSION, SCRIPTS_DIR, Api

SCRIPTS = ('split_comprovantes', 'sienge_relatorio', 'extrair_lancamentos', 'sienge_anexar',
           'notas_titulos', 'notas_relatorio', 'notas_baixar', 'notas_consolidar')


def ensure_dirs() -> None:
    for sub in ('COMPROVANTES', 'COMPROVANTES_SEPARADOS', 'RELATORIO_CONTAS_PAGAS', 'NOTAS_E_RECIBOS'):
        (config.pasta_dados() / sub).mkdir(parents=True, exist_ok=True)


def _run_script(name: str, args: list) -> None:
    """Modo '--run': executa main() de uma etapa dentro do programa instalado."""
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


def _abrir_janela(api: Api, oculta: bool = False, ao_abrir=None) -> None:
    if sys.platform != 'win32':
        # Sem aceleração de vídeo: com Vulkan indisponível, o Qt mostra a janela em branco
        os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = (
            os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '') + ' --disable-gpu').strip()
    import webview
    webview.settings['OPEN_EXTERNAL_LINKS_IN_BROWSER'] = True
    janela = webview.create_window(
        config.APP_NOME, str(SCRIPTS_DIR / 'interface' / 'index.html'), js_api=api,
        width=1120, height=780, min_size=(820, 600), hidden=oculta, text_select=True)
    api._janela = janela
    janela.events.closing += api._pode_fechar
    webview.start(ao_abrir, janela if ao_abrir else None,
                  # Sem o WebView2 o pywebview usaria o Internet Explorer, que não abre a tela
                  gui='edgechromium' if sys.platform == 'win32' else 'qt',
                  icon=str(SCRIPTS_DIR / 'quickattach.ico'))


def _selftest() -> None:
    """Modo '--selftest': confere dependências, navegador e abertura da janela.

    Sempre termina sozinho: no programa sem console, uma exceção abriria uma caixa de diálogo.
    """
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    limite = threading.Timer(120, lambda: (print('ERRO: o teste nao terminou'), os._exit(1)))
    limite.daemon = True
    limite.start()
    try:
        _conferir_instalacao()
    except BaseException:
        print(traceback.format_exc())
        os._exit(1)
    print('SELFTEST OK')
    os._exit(0)


def _conferir_instalacao() -> None:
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

    versao = []

    def conferir(janela) -> None:
        print('OK janela criada')
        try:
            for _ in range(60):
                versao[:] = [janela.evaluate_js('document.getElementById("versao").textContent')]
                if versao[0]:
                    break
                threading.Event().wait(0.5)
        except Exception:
            print(traceback.format_exc())
        finally:
            janela.destroy()

    _abrir_janela(Api(), oculta=True, ao_abrir=conferir)
    if versao != [f'Versão {APP_VERSION}']:
        raise RuntimeError(f'a tela nao carregou ({versao})')
    print(f'OK janela: {versao[0]}')


def _erro_fatal(texto: str) -> None:
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, config.APP_NOME, 0x10)
    else:
        print(texto, file=sys.stderr)
    sys.exit(1)


def main() -> None:
    aviso = config.migrar_dados()
    ensure_dirs()
    try:
        _abrir_janela(Api(aviso))
    except Exception as e:
        _erro_fatal('Não foi possível abrir a janela do programa.\n\n'
                    + ('Instale o "Microsoft Edge WebView2 Runtime" e tente de novo.\n\n'
                       if sys.platform == 'win32' else 'Execute instalar.sh e tente de novo.\n\n')
                    + f'{type(e).__name__}: {e}')


if __name__ == '__main__':
    if len(sys.argv) > 2 and sys.argv[1] == '--run':
        _run_script(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) > 1 and sys.argv[1] == '--selftest':
        _selftest()
    else:
        main()
