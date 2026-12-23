# -*- coding: utf-8 -*-
"""
Baixa a base OFICIAL de empenhos de emenda do Portal da Transparência,
nível de empenho (com Código Empenho), via download de despesas diárias.

Fonte: download-de-dados/despesas/{AAAAMMDD} -> {AAAAMMDD}_Despesas_Empenho.csv
Filtra as linhas de emenda (Autor Emenda != 'SEM EMENDA') — todos os tipos:
individual, bancada, comissão, relator. Sem API, sem WAF.

Resumível por dia. Grava em checkpoints_despesas/ e, no fim, no CSV final.
"""
import os, io, sys, time, zipfile, requests
import pandas as pd
from datetime import date, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PASTA = os.path.dirname(os.path.abspath(__file__))
CKPT = os.path.join(PASTA, "checkpoints_despesas")
os.makedirs(CKPT, exist_ok=True)
CSV = os.path.join(CKPT, "empenhos_emenda.csv")
PROG = os.path.join(CKPT, "dias_feitos.txt")
LOG = os.path.join(CKPT, "log.txt")
# Grava a base final onde o pipeline do Emendômetro a procura:
# Downloads/_dados_brutos (ou EMENDOMETRO_DADOS). Cai em _ferramentas se não houver.
_cand = os.path.join(os.path.dirname(PASTA), "_dados_brutos")
DADOS = os.environ.get("EMENDOMETRO_DADOS") or (_cand if os.path.isdir(_cand) else PASTA)
SAIDA = os.path.join(DADOS, "emendas_oficial_2015_2026.csv")

# Desde dez/2026 o Portal redireciona para o bucket da CGU (AWS WAF): ir direto.
BASE = "https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/despesas/"
DIA_INI = date(2015, 1, 1)
DIA_FIM = date.today()

# Travas de segurança (aprendidas com o incidente de 18/09/2026):
# - o Portal devolve 405 quando bloqueia por volume; NUNCA tratar isso como
#   "dia vazio". Ao bloquear, esperar e repetir o MESMO dia; se insistir,
#   abortar em alto e bom som (sem tocar na base boa).
# - na consolidação, recusar sobrescrever a base se vier pouca linha
#   (download incompleto): salva .PARCIAL em vez de destruir a base.
MIN_LINHAS_OK = 500_000        # abaixo disso, algo deu errado
MAX_BLOQUEIOS_SEGUIDOS = 10    # bloqueios seguidos antes de abortar (~1h de espera)
PAUSA_ENTRE_DIAS = 20.0        # bucket CGU: WAF após rajada; ~20 s tolerado (dez/2026)
PAUSA_MAX = 40.0               # teto do ritmo adaptativo
MAX_INEXISTENTES_SEGUIDOS = 15 # dias seguidos sem arquivo antes de abortar
INEXISTENTES = os.path.join(CKPT, "dias_inexistentes.txt")  # falhas da fonte

S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0"})


def log(msg):
    linha = f"{time.strftime('%H:%M:%S')} {msg}"
    print(linha, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linha + "\n")


def feitos_set():
    if os.path.exists(PROG):
        with open(PROG, encoding="utf-8") as f:
            return {l.strip() for l in f if l.strip()}
    return set()


def dedup_por_id(df):
    """Uma linha por 'Id Empenho', a de data de emissão mais recente.
    Quando um empenho é alterado, o Portal o republica no arquivo de um dia
    posterior (com o valor atualizado) e às vezes mantém a cópia antiga; sem
    isto o empenho conta duas vezes (achado de 23/12/2026: R$ 1,38 bi a mais na
    base montada por janelas incrementais). Linhas sem Id ficam todas."""
    if "Id Empenho" not in df.columns:
        return df, 0
    dt = pd.to_datetime(df["Data Emissão"], dayfirst=True, errors="coerce")
    tmp = df.assign(_dt=dt.values, _pos=range(len(df)))
    tmp = tmp.sort_values(["_dt", "_pos"], kind="stable", na_position="first")
    fica = tmp[tmp["Id Empenho"].isna() | ~tmp.duplicated("Id Empenho", keep="last")]
    fica = fica.sort_values("_pos").drop(columns=["_dt", "_pos"])
    return fica, len(df) - len(fica)


def main():
    feitos = feitos_set()
    log(f"início: {len(feitos)} dias já feitos | de {DIA_INI} a {DIA_FIM}")
    d = DIA_INI
    baixados = bloqueios = inexistentes_seguidos = 0
    pausa = PAUSA_ENTRE_DIAS
    while d <= DIA_FIM:
        chave = d.strftime("%Y%m%d")
        if chave in feitos:
            d += timedelta(days=1)
            continue
        url = f"{BASE}{chave}_Despesas.zip"
        try:
            r = S.get(url, timeout=180)
        except Exception as e:
            bloqueios += 1
            espera = min(300, 15 * bloqueios)
            log(f"{chave}: erro rede ({str(e)[:50]}) — aguardando {espera}s "
                f"(tentativa {bloqueios})")
            if bloqueios >= MAX_BLOQUEIOS_SEGUIDOS:
                log("ABORTANDO: rede instável demais. A base atual NÃO foi alterada.")
                sys.exit(2)
            time.sleep(espera)
            continue   # tenta o MESMO dia de novo

        if r.status_code == 200 and r.content[:2] == b"PK":
            bloqueios = inexistentes_seguidos = 0
            try:
                zf = zipfile.ZipFile(io.BytesIO(r.content))
                nome = next((x for x in zf.namelist()
                             if x.endswith("_Despesas_Empenho.csv")), None)
                if nome:
                    with zf.open(nome) as fh:
                        df = pd.read_csv(fh, sep=";", encoding="latin-1",
                                         decimal=",", low_memory=False)
                    if "Autor Emenda" in df.columns:
                        em = df[df["Autor Emenda"].notna() &
                                (df["Autor Emenda"].astype(str).str.upper() != "SEM EMENDA")]
                        if len(em):
                            em.to_csv(CSV, mode="a",
                                      header=not os.path.exists(CSV), index=False)
            except Exception as e:
                log(f"{chave}: erro zip/csv ({str(e)[:50]}) — pulando")
            # SÓ marca como feito quando veio um ZIP válido.
            with open(PROG, "a", encoding="utf-8") as f:
                f.write(chave + "\n")
            feitos.add(chave)
            baixados += 1
            d += timedelta(days=1)
            if baixados % 50 == 0:
                n = sum(1 for _ in open(CSV, encoding="utf-8")) - 1 if os.path.exists(CSV) else 0
                log(f"progresso: {len(feitos)} dias | ~{n:,} linhas de emenda | ritmo {pausa:.1f}s/dia")
            time.sleep(pausa)
        elif r.status_code in (403, 404) and b"<Code>AccessDenied</Code>" in r.content[:300] \
                or r.status_code == 404:
            # Arquivo do dia NÃO EXISTE no armazenamento do Portal (ex.: 18/01/2015
            # devolve AccessDenied do bucket). Falha da fonte, não bloqueio:
            # registra à parte e segue. Muitos seguidos = algo sistêmico -> aborta.
            inexistentes_seguidos += 1
            with open(INEXISTENTES, "a", encoding="utf-8") as f:
                f.write(chave + "\n")
            log(f"{chave}: arquivo inexistente no Portal (status {r.status_code}) — registrado, seguindo")
            if inexistentes_seguidos >= MAX_INEXISTENTES_SEGUIDOS:
                log(f"ABORTANDO: {inexistentes_seguidos} dias seguidos sem arquivo — "
                    "provável mudança no Portal. A base atual NÃO foi alterada.")
                sys.exit(5)
            with open(PROG, "a", encoding="utf-8") as f:
                f.write(chave + "\n")
            feitos.add(chave)
            d += timedelta(days=1)
            time.sleep(pausa)
        else:
            # Resposta NÃO é ZIP (ex.: 405 = bloqueio por volume). NUNCA tratar
            # como dia vazio: esperar e repetir o mesmo dia; se insistir, abortar.
            bloqueios += 1
            espera = min(600, 120 * bloqueios)
            if bloqueios == 1:
                # ritmo adaptativo: cada novo bloqueio deixa o passo mais lento,
                # até achar uma cadência que o Portal tolere.
                pausa = min(PAUSA_MAX, max(pausa * 2, 2.0))
            log(f"{chave}: resposta não-ZIP (status {r.status_code}, {len(r.content)}b) "
                f"— provável bloqueio; aguardando {espera}s (tentativa {bloqueios}); "
                f"novo ritmo: {pausa:.1f}s/dia")
            if bloqueios >= MAX_BLOQUEIOS_SEGUIDOS:
                log("ABORTANDO: o Portal está bloqueando as requisições (rate-limit). "
                    "Espere ~30-60 min e rode de novo — o progresso já feito é retomado. "
                    "A base atual NÃO foi alterada.")
                sys.exit(3)
            time.sleep(espera)
            # não avança o dia

    # consolida — com trava anti-desastre
    if not os.path.exists(CSV):
        log("nenhuma linha coletada — verifique o endpoint")
        return
    df = pd.read_csv(CSV, low_memory=False)
    df["ano"] = pd.to_datetime(df["Data Emissão"], dayfirst=True, errors="coerce").dt.year

    if INCREMENTAL:
        # Modo --desde: troca a JANELA [DIA_INI, hoje] da base existente pelo
        # que acabou de ser baixado. Cada arquivo diário traz os empenhos
        # emitidos naquele dia, então a troca por data não duplica nada
        # (o Código Empenho NÃO é único na base — não dá para dedup por ele).
        if not os.path.exists(SAIDA):
            log(f"ABORTANDO: modo incremental precisa da base existente em {SAIDA}.")
            sys.exit(6)
        base = pd.read_csv(SAIDA, low_memory=False)
        dt_base = pd.to_datetime(base["Data Emissão"], dayfirst=True, errors="coerce")
        corte = pd.Timestamp(DIA_INI)
        manter = base[~(dt_base >= corte)]   # preserva também datas ilegíveis (NaT)
        saindo = len(base) - len(manter)
        if len(df) < saindo * 0.9:
            log(f"ABORTANDO: a janela nova tem {len(df):,} linhas, menos que as "
                f"{saindo:,} que sairiam da base. Download incompleto? Base NÃO alterada.")
            sys.exit(7)
        novas_cols = [c for c in df.columns if c not in base.columns]
        if novas_cols:
            log(f"aviso: colunas novas no Portal (mantidas): {novas_cols}")
        mesclada = pd.concat([manter, df], ignore_index=True, sort=False)
        # empenho republicado na janela nova com data posterior substitui a
        # cópia antiga que ficou fora da janela
        mesclada, n_dup = dedup_por_id(mesclada)
        if n_dup:
            log(f"{n_dup:,} cópias antigas de empenhos republicados removidas (mesmo Id Empenho)")
        if len(mesclada) < max(MIN_LINHAS_OK, len(base) * 0.98):
            log(f"ABORTANDO: base mesclada ({len(mesclada):,}) ficaria menor que a "
                f"atual ({len(base):,}). Base NÃO alterada.")
            sys.exit(8)
        tmp = SAIDA + ".novo"
        mesclada.to_csv(tmp, index=False)
        os.replace(tmp, SAIDA)
        log(f"CONCLUÍDO (incremental desde {DIA_INI}): saíram {saindo:,} linhas da "
            f"janela antiga, entraram {len(df):,}; base agora com {len(mesclada):,} "
            f"linhas -> {SAIDA}")
        return

    df, n_dup = dedup_por_id(df)
    if n_dup:
        log(f"{n_dup:,} cópias antigas de empenhos republicados removidas (mesmo Id Empenho)")
    if len(df) < MIN_LINHAS_OK:
        parcial = SAIDA + ".PARCIAL"
        df.to_csv(parcial, index=False)
        log(f"ATENÇÃO: só {len(df):,} linhas (< {MIN_LINHAS_OK:,}). Isso indica "
            f"download incompleto/bloqueado. NÃO sobrescrevi a base boa — "
            f"salvei o parcial em {parcial}. Rode de novo mais tarde.")
        sys.exit(4)
    df.to_csv(SAIDA, index=False)
    log(f"CONCLUÍDO: {len(df):,} linhas de emenda -> {SAIDA}")
    log("tipos: " + df["Autor Emenda"].str.extract(r'^(BANCADA|COM\.|RELATOR)')[0]
        .fillna("INDIVIDUAL/OUTRO").value_counts().to_dict().__str__())


def _modo_incremental(desde):
    """Reconfigura para baixar só [desde, hoje], com checkpoint próprio,
    e mesclar na base existente em vez de substituí-la."""
    global DIA_INI, CKPT, CSV, PROG, LOG, INEXISTENTES, INCREMENTAL
    DIA_INI = date.fromisoformat(desde)
    CKPT = os.path.join(PASTA, f"checkpoints_incremental_{desde}")
    os.makedirs(CKPT, exist_ok=True)
    CSV = os.path.join(CKPT, "empenhos_emenda.csv")
    PROG = os.path.join(CKPT, "dias_feitos.txt")
    LOG = os.path.join(CKPT, "log.txt")
    INEXISTENTES = os.path.join(CKPT, "dias_inexistentes.txt")
    INCREMENTAL = True


INCREMENTAL = False

if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--desde", metavar="AAAA-MM-DD",
                    help="incremental: baixa só desta data até hoje e troca essa "
                         "janela na base existente (sem isso, rebuild completo desde 2015)")
    args = ap.parse_args()
    if args.desde:
        _modo_incremental(args.desde)
    main()
