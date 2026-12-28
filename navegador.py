"""Abertura do navegador usado pelas etapas SIENGE."""
import re

# Chat (Freshchat) e avisos/push (Beamer) que o SIENGE carrega logo após o login.
# Não são usados pela automação e podem travar ou cobrir a página.
_WIDGETS = re.compile(
    r'^https?://([^/]*\.)?(freshchat\.com|getbeamer\.com|novidades\.sienge\.com\.br)/')


def new_context(browser, **kwargs):
    """Cria o contexto do navegador sem os widgets de terceiros do SIENGE."""
    ctx = browser.new_context(viewport={'width': 1600, 'height': 900}, **kwargs)
    ctx.route(_WIDGETS, lambda route: route.abort())
    return ctx


def launch_browser(p, **kwargs):
    """Abre o Chromium do Playwright; sem ele, usa o Edge ou o Chrome instalado.

    O QuickAttach.exe não traz o Chromium embutido — no Windows o Edge sempre existe.
    """
    try:
        return p.chromium.launch(**kwargs)
    except Exception as first_error:
        for channel in ('msedge', 'chrome'):
            try:
                browser = p.chromium.launch(channel=channel, **kwargs)
                print(f'  Navegador: {channel}')
                return browser
            except Exception:
                pass
        raise first_error
