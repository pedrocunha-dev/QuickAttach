#!/usr/bin/env python3
"""Gera a documentação técnica (para programadores) em dist/Documentacao-Tecnica-Anexa-Facil.pdf."""
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from gerar import APP_VERSION, AQUI, RAIZ, imprimir, telas

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as p:
        browser = p.chromium.launch()
        telas(browser, Path(tmp), APP_VERSION)
        imprimir(browser, AQUI / 'tecnica.html', RAIZ / 'dist' / 'Documentacao-Tecnica-Anexa-Facil.pdf',
                 'Anexa Fácil: documentação técnica', f'Anexa Fácil {APP_VERSION}, documentação técnica',
                 {'versao': APP_VERSION, 'img': Path(tmp).as_uri()})
        browser.close()
