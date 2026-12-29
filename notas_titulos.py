"""Lê o relatório "Contas a Pagar" do SIENGE e grava a lista de títulos do período."""
import argparse
import json
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

import pdfplumber

from config import pasta_dados

RELATORIO = 'RELATORIO_CONTAS_A_PAGAR.pdf'
TITULOS = 'TITULOS.json'
TIPOS_PADRAO = ('NF', 'NFS', 'REC', 'FAT')   # marcados na tela por padrão


def _cent(texto):
    """'1.234,56' -> 123456 (centavos, para somar sem erro de arredondamento)."""
    return int(re.sub(r'[^\d-]', '', texto))


def data_valida(texto):
    """Tipo do argparse para DD/MM/AAAA."""
    try:
        return datetime.strptime(texto.strip(), '%d/%m/%Y').strftime('%d/%m/%Y')
    except ValueError:
        raise argparse.ArgumentTypeError('use o formato DD/MM/AAAA')


def lista_tipos(texto):
    """Tipo do argparse: 'NF,NFS' -> ['NF', 'NFS']; 'TODOS' -> None."""
    tipos = [t.strip().upper() for t in texto.split(',') if t.strip()]
    if not tipos:
        raise argparse.ArgumentTypeError('informe pelo menos um tipo, ou TODOS')
    return None if 'TODOS' in tipos else tipos


def pasta_periodo(inicio, fim):
    """Pasta do período; datas em DD/MM/AAAA."""
    a, b = (''.join(reversed(d.split('/'))) for d in (inicio, fim))
    return pasta_dados() / 'NOTAS_E_RECIBOS' / f'NOTAS_{a}_A_{b}'


def ler_relatorio(pdf_path):
    """Retorna {empresa, inicio, fim, titulos}. SystemExit se o PDF não for confiável."""
    dados = {'empresa': '', 'inicio': '', 'fim': '', 'titulos': []}
    total_empresas, vencimento = None, ''
    try:
        pdf = pdfplumber.open(pdf_path)
    except Exception as e:
        raise SystemExit(f'ERRO: nao foi possivel abrir o relatorio ({type(e).__name__}).')
    with pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                for row in table:
                    cel = [(c or '').strip() for c in row]
                    if cel[0] == 'Empresa' and not dados['empresa']:
                        dados['empresa'] = cel[1]
                    elif cel[0] == 'Período':
                        m = re.findall(r'\d{2}/\d{2}/\d{4}', cel[1])
                        if len(m) == 2:
                            dados['inicio'], dados['fim'] = m
                    elif cel[0] == 'Data de vencimento':
                        vencimento = cel[1]
                    elif cel[0] == 'Total da empresa':
                        total_empresas = (total_empresas or 0) + _cent(cel[-1])
                    elif len(cel) >= 11 and re.fullmatch(r'\d+/\d+', cel[3]):
                        doc = re.match(r'([^.\s]+)\.?\s*(.*)', cel[2].replace('\n', ' '))
                        titulo, parcela = cel[3].split('/')
                        dados['titulos'].append({
                            'titulo': titulo, 'parcela': parcela, 'parcelas': cel[4],
                            'vencimento': vencimento,
                            'credor': cel[0].replace('\n', ' '),
                            'tipo': doc.group(1).upper() if doc else '?',
                            'numero': doc.group(2) if doc else '',
                            'valor': _cent(cel[-1]) / 100, 'obs': '',
                        })
                    elif cel[0].startswith('Obs:') and dados['titulos']:
                        dados['titulos'][-1]['obs'] = cel[0][4:].strip()

    if not dados['inicio'] or not dados['titulos']:
        raise SystemExit('ERRO: este PDF nao parece ser o relatorio "Contas a Pagar" do SIENGE, '
                         'ou nao ha titulos no periodo.')
    # Sem esta conferência um título que mudou de layout sumiria sem ninguém perceber
    soma = sum(round(t['valor'] * 100) for t in dados['titulos'])
    if total_empresas is None or soma != total_empresas:
        raise SystemExit(
            'ERRO: a soma dos titulos lidos nao bate com o "Total da empresa" do relatorio '
            f"(lido {soma / 100:.2f}, relatorio {(total_empresas or 0) / 100:.2f}). "
            'Nenhum documento foi baixado.')
    return dados


def gravar_titulos(pdf_path, esperado=None):
    """Lê o relatório, guarda uma cópia na pasta do período e grava TITULOS.json.

    esperado: (início, fim, código da empresa) que o relatório precisa ter.
    """
    dados = ler_relatorio(pdf_path)
    if esperado and (dados['inicio'], dados['fim'],
                     dados['empresa'].split(' ')[0]) != tuple(esperado):
        raise SystemExit('ERRO: o SIENGE devolveu o relatorio de outra consulta '
                         f"({dados['empresa']}, {dados['inicio']} a {dados['fim']}). Tente novamente.")
    pasta = pasta_periodo(dados['inicio'], dados['fim'])
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / RELATORIO
    if Path(pdf_path).resolve() != destino.resolve():
        shutil.copyfile(pdf_path, destino)
    (pasta / TITULOS).write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')
    return pasta, dados


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--relatorio', required=True, help='PDF do relatorio Contas a Pagar')
    args = parser.parse_args()
    pasta, dados = gravar_titulos(args.relatorio)
    tipos = Counter(t['tipo'] for t in dados['titulos'])
    print(f"Empresa : {dados['empresa']}")
    print(f"Periodo : {dados['inicio']} a {dados['fim']}")
    print(f"Titulos : {len(dados['titulos'])} (soma confere com o relatorio)")
    print('Tipos   : ' + ', '.join(f'{t} {n}' for t, n in tipos.most_common()))
    print(f'PASTA={pasta}')


if __name__ == '__main__':
    main()
