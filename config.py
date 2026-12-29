"""Nome do programa e pasta de dados do usuário, usados por todos os módulos."""
from pathlib import Path

APP_NOME = 'Anexa Fácil'
PASTA_NOVA = Path.home() / 'AnexaFacil'
PASTA_ANTIGA = Path.home() / 'QuickAttach'   # nome usado até a versão 1.3.0


def pasta_dados() -> Path:
    """Pasta em uso: a antiga continua valendo enquanto não for possível movê-la."""
    if not PASTA_NOVA.exists() and PASTA_ANTIGA.exists():
        return PASTA_ANTIGA
    return PASTA_NOVA


def migrar_dados() -> str:
    """Renomeia ~/QuickAttach para ~/AnexaFacil. Retorna um aviso, ou '' se deu certo."""
    if PASTA_NOVA.exists() or not PASTA_ANTIGA.exists():
        return ''
    if PASTA_ANTIGA.resolve() == Path(__file__).resolve().parent:
        return ''   # instalação pelo instalar.bat antigo: os próprios scripts estão lá
    try:
        PASTA_ANTIGA.rename(PASTA_NOVA)
    except OSError as e:
        return f'Seus dados continuam em {PASTA_ANTIGA} (não foi possível mover: {type(e).__name__}).'
    return ''
