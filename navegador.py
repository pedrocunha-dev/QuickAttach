"""Abertura do navegador usado pelas etapas SIENGE."""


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
