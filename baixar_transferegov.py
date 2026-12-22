"""Atualiza as bases do TransfereGov (ex-Siconv) usadas pelo Emendômetro.

Baixa do repositório oficial (https://repositorio.dados.gov.br/seges/detru/) os
quatro arquivos que o pipeline usa:
  siconv_empenho      -> liga o empenho da emenda ao número do convênio
  siconv_licitacao    -> licitações de cada convênio
  siconv_contrato     -> contratos e fornecedores de cada licitação
  siconv_proponentes  -> CNPJ -> município/UF (rankings de cidades)

Travas: cada arquivo baixa para .novo e só substitui o atual se for um ZIP
válido e tiver pelo menos 90% do tamanho do atual (as bases só crescem).
Se algo falhar, mantém o arquivo antigo e avisa — não interrompe a atualização.
No fim apaga o cache de execução, para o processar_dados.py refazer o cruzamento.

Saída: código 0 se atualizou tudo, 1 se algum arquivo ficou na versão antiga.
"""
import os
import sys
import zipfile
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
from processar_dados import DADOS, DIR_CACHE  # noqa: E402

REPO = "https://repositorio.dados.gov.br/seges/detru/"
ARQUIVOS = ["siconv_empenho.csv.zip", "siconv_licitacao.csv.zip",
            "siconv_contrato.csv.zip", "siconv_proponentes.csv.zip"]


def baixar(nome: str) -> bool:
    destino = Path(DADOS) / nome
    tmp = destino.with_name(nome + ".novo")
    try:
        with requests.get(REPO + nome, stream=True, timeout=300,
                          headers={"User-Agent": "Mozilla/5.0"}) as r:
            if r.status_code != 200:
                print(f"  {nome}: indisponível no repositório (HTTP {r.status_code}); mantive o atual")
                return False
            with open(tmp, "wb") as f:
                for bloco in r.iter_content(1 << 20):
                    f.write(bloco)
    except Exception as e:
        print(f"  {nome}: erro de rede ({str(e)[:80]}); mantive o atual")
        tmp.unlink(missing_ok=True)
        return False

    if not zipfile.is_zipfile(tmp):
        print(f"  {nome}: o que veio não é ZIP; mantive o atual")
        tmp.unlink()
        return False
    atual = destino.stat().st_size if destino.exists() else 0
    novo = tmp.stat().st_size
    if novo < atual * 0.9:
        print(f"  {nome}: novo tem {novo:,} bytes, bem menos que o atual ({atual:,}); mantive o atual")
        tmp.unlink()
        return False
    os.replace(tmp, destino)
    print(f"  {nome}: atualizado ({atual:,} -> {novo:,} bytes)")
    return True


def main():
    ok = [baixar(n) for n in ARQUIVOS]
    if any(ok):
        cache = Path(DIR_CACHE) / "execucao_transferegov.csv.gz"
        if cache.exists():
            cache.unlink()
            print("  cache de execução apagado (será refeito no processamento)")
    sys.exit(0 if all(ok) else 1)


if __name__ == "__main__":
    main()
