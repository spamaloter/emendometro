# -*- coding: utf-8 -*-
"""
Extrai município + UF dos CNPJs dos favorecidos, direto da base da Receita
(receita.zip, dados abertos de CNPJ). É o que permite dizer a cidade de um
"Fundo Municipal de Saúde" genérico que não está na base do TransfereGov.

Só varre os CNPJs que aparecem como favorecidos (lidos das fatias de empresas),
para não guardar os 60 milhões de estabelecimentos. Grava
receita_favorecidos_municipio.csv (cnpj, municipio, uf).
"""
import zipfile, io, json, glob, os, shutil, csv, re, sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
BASE = os.path.dirname(os.path.abspath(__file__))
# Bases grandes em Downloads/_dados_brutos (ou onde EMENDOMETRO_DADOS apontar);
# cai na pasta-pai do repo se não existir (comportamento histórico).
_cand = os.path.join(os.path.dirname(os.path.dirname(BASE)), "_dados_brutos")
DADOS = os.environ.get("EMENDOMETRO_DADOS") or (_cand if os.path.isdir(_cand) else os.path.dirname(BASE))
RECEITA = os.path.join(DADOS, "receita.zip")
TMP = os.environ.get("TEMP") or BASE          # caminho ASCII para o zip interno
SAIDA = os.path.join(DADOS, "receita_favorecidos_municipio.csv")
UF_RE = re.compile(r"^[A-Z]{2}$")


def main():
    alvos = set()
    for f in glob.glob(os.path.join(BASE, "site", "data", "empresas", "*.json")):
        alvos.update(json.load(open(f, encoding="utf-8")).keys())
    print(f"alvos (CNPJs de favorecidos): {len(alvos):,}", flush=True)

    z = zipfile.ZipFile(RECEITA)
    mz = zipfile.ZipFile(io.BytesIO(z.read("Municipios.zip")))
    muni = {}
    for line in mz.read(mz.namelist()[0]).decode("latin-1").splitlines():
        p = line.replace('"', "").split(";")
        if len(p) >= 2:
            muni[p[0]] = p[1]
    print(f"municípios (código->nome): {len(muni):,}", flush=True)

    achados = {}
    for i in range(10):
        interno = f"Estabelecimentos{i}.zip"
        tmpzip = os.path.join(TMP, interno)
        with z.open(interno) as src, open(tmpzip, "wb") as dst:
            shutil.copyfileobj(src, dst, 1024 * 1024)
        ez = zipfile.ZipFile(tmpzip)
        n = 0
        with ez.open(ez.namelist()[0]) as fh:
            for raw in io.TextIOWrapper(fh, encoding="latin-1", newline=""):
                n += 1
                p = raw.rstrip("\n").split(";")
                if len(p) < 21:
                    continue
                cnpj = (p[0] + p[1] + p[2]).replace('"', "")
                if cnpj in alvos and cnpj not in achados:
                    uf = p[19].replace('"', "")
                    if not UF_RE.match(uf):
                        continue                       # linha desalinhada; ignora
                    achados[cnpj] = (muni.get(p[20].replace('"', ""), ""), uf)
        ez.close()
        os.remove(tmpzip)
        print(f"  Estabelecimentos{i}: {n:,} linhas | achados: {len(achados):,}", flush=True)

    with open(SAIDA, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cnpj", "municipio", "uf"])
        for c, (m, u) in achados.items():
            w.writerow([c, m, u])
    print(f"PRONTO: {len(achados):,} CNPJs resolvidos -> {SAIDA}", flush=True)


if __name__ == "__main__":
    main()
