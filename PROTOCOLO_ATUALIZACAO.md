# Protocolo de atualização do Emendômetro

Receita de bolo para atualizar os dados e republicar o site. Siga de cima a
baixo. Não precisa decidir nada no caminho — as decisões já estão aqui.

- **Tempo total:** ~1h a 1h30 (a maior parte é o pipeline rodando sozinho).
- **Onde:** PowerShell, na pasta do projeto.
- **Site no ar:** https://emendometro.pages.dev
- Detalhes de cada script estão no `MANUAL.md`. Aqui é só a sequência.

---

## 🟢 Jeito fácil: o programinha de um clique

Você **não precisa** rodar os passos abaixo à mão. Há um atalho que faz tudo:

> **Dê dois cliques em `Atualizar-Emendometro.bat`** (na pasta
> `_projetos\emendometro`).

Ele pergunta duas coisas rápidas (baixar a base? / baixou receita.zip nova?) e
depois roda sozinho: baixa → processa → gera os recortes → **confere se os
números fazem sentido** (se caírem >10%, ele *para* e não publica) → sobe o `?v=`
→ publica no Cloudflare → confere no ar. No fim mostra o endereço.

- **Onde estão as bases:** o programinha procura em `Emendometro\_dados_brutos` (ou na pasta de `EMENDOMETRO_DADOS`)
  automaticamente (foi para lá que a faxina moveu tudo). Se um dia mudarem de
  lugar, defina a variável `EMENDOMETRO_DADOS` apontando para a pasta nova.
- **Segurança:** ele nunca publica dados que pareçam quebrados — se algo estiver
  estranho, o site no ar continua intacto.

O resto deste documento é o **passo a passo manual** — útil para entender o que o
programinha faz por dentro, ou para rodar só uma etapa.

---

## Antes de começar

Abra o PowerShell e entre na pasta (e ative o ambiente Python, se usar venv):

```powershell
cd C:\Users\Usuário\Emendometro\_projetos\emendometro
# se tiver venv:  .venv\Scripts\activate
```

**Nem toda rodada precisa de tudo.** Só baixe de novo a base que mudou:

| Base | Com que frequência muda | Baixar de novo? |
|---|---|---|
| `emendas_oficial_2015_2026.csv` (empenhos) | a cada rodada | **sim, sempre** (Passo 1) |
| `receita.zip` (CNPJ → cidade) | ~trimestral | só quando sair versão nova (Passo 2) |
| `Relacao-de-indicacoes-Consolidado.xlsx` / `Apoiamentos...csv` (ADPF/orçamento secreto) | quando a CMO/ADPF liberar | só quando sair versão nova |
| TransfereGov (`siconv_empenho`, `_licitacao`, `_contrato`, `_proponentes`) | a cada atualização (`baixar_transferegov.py`, automático no atualizar.ps1) | sempre; se o repositório estiver fora, mantém a versão anterior |
| PNTP | ocasional/anual | raramente |

> Regra prática: se você só quer os empenhos mais recentes, faça **Passo 1 → 3 →
> 4 → 5 → 6 → 7 → 8** e pule o Passo 2.

---

## Passo 1 — Baixar a base oficial de empenhos *(sempre)*

```powershell
python baixar_despesas_diarias.py
```

Gera/atualiza `emendas_oficial_2015_2026.csv` na pasta-pai. É retomável — se cair,
rode de novo que ele continua de onde parou. **Demora** (é a base grande).

---

## Passo 2 — Remapear CNPJ → município *(só se baixou receita.zip nova)*

```powershell
python extrair_municipios_receita.py
```

Varre a `receita.zip` e gera `receita_favorecidos_municipio.csv` (~30 min). É o
que dá cidade ao "Fundo Municipal de Saúde" genérico. **Pule se a receita.zip não
mudou.**

---

## Passo 3 — Rodar o pipeline principal

```powershell
python processar_dados.py
```

Gera quase todo o `site/data/*.json` (~35 min). Para uma rodada rápida offline:
`python processar_dados.py --sem-enriquecimento --sem-fotos`.

---

## Passo 4 — Gerar os recortes por favorecido

```powershell
python gerar_brutos_favorecido.py
```

Cria os `brutos_favorecido/*.json.gz` (o botão "Baixar CSV" do favorecido).

Em seguida, os rankings prontos (cidades, empresas, linha do tempo; ~4 min,
busca o IPCA na API do Banco Central):

```powershell
python gerar_rankings.py
```

Confira no fim a linha "cidades | X% do valor transferido a municípios
identificado" (deve ficar perto de 100%). Se aparecer município "sem casamento
com o IBGE" com valor alto, acrescente a grafia em `GRAFIAS` no script.

---

## Passo 5 — Conferir o resumo (sanity check)

O `processar_dados.py` imprime um resumo no fim. Confira antes de publicar:

- [ ] **Total** na mesma ordem de grandeza da rodada anterior. O número do topo
      da home é o **"Total empenhado (bruto)"** = `total_bruto_geral` = soma de
      todos os empenhos positivos, **sem** descontar cancelamentos (hoje
      **~R$ 350,8 bi**). O valor *líquido* (`total_geral` = bruto − cancelados,
      hoje ~R$ 286,6 bi) aparece na página de metodologia. Se o bruto despencou
      ou explodiu, **pare** e investigue — provavelmente a base baixou incompleta.
- [ ] **Nº de parlamentares** parecido com o de sempre (não caiu pela metade).
- [ ] Sem uma enxurrada nova de avisos de "nome não encontrado".

Se algo estiver estranho, **não publique** — os dados antigos continuam no ar,
então não há pressa.

---

## Passo 6 — Quebrar o cache (subir o `?v=`)

**Nunca pule este passo** — sem ele, os visitantes continuam vendo os dados
velhos que ficaram no cache do navegador. Este script sobe o número sozinho nos
dois HTML:

```powershell
$dir  = "C:\Users\Usuário\Emendometro\_projetos\emendometro\site"
$enc  = New-Object System.Text.UTF8Encoding($false)   # UTF-8 sem BOM (preserva acentos)
$html = Get-ChildItem "$dir\*.html"
$atual = [int]([regex]::Match((Get-Content $html[0] -Raw), '\?v=(\d+)').Groups[1].Value)
$novo  = $atual + 1
foreach ($f in $html) {
  $t = [System.IO.File]::ReadAllText($f.FullName)
  $t = [regex]::Replace($t, '\?v=\d+', "?v=$novo")
  [System.IO.File]::WriteAllText($f.FullName, $t, $enc)
}
Write-Host "Cache-busting: v=$atual -> v=$novo"
```

Ele imprime, por exemplo, `Cache-busting: v=28 -> v=29`. O `app.js` usa esse
mesmo número para versionar os pedidos de dados — por isso basta subir o `?v=`.

---

## Passo 7 — Publicar (deploy)

```powershell
npx wrangler pages deploy site --project-name emendometro --branch main --commit-dirty=true
```

Sobe a pasta `site/` para o Cloudflare Pages. No fim ele imprime
`Deployment complete!` e um endereço. O endereço **fixo** que você divulga é
sempre **https://emendometro.pages.dev** (o link com um código na frente, tipo
`5118c5d5.emendometro.pages.dev`, é só daquele deploy específico).

- **Login:** já está feito nesta máquina. Se um dia pedir login de novo:
  `npx wrangler login` (abre o navegador; aprove e volte).
- **Se o upload cair com um erro vazio** (`Error: {})`) no meio: é soluço de
  rede. **Rode o mesmo comando de novo** — ele reaproveita o que já subiu.

---

## Passo 8 — Conferir no ar

1. Abra https://emendometro.pages.dev numa **aba anônima** (garante que não é
   cache seu).
2. [ ] O total no topo bate com o do Passo 5.
3. [ ] Abra um parlamentar qualquer — os gráficos carregam.
4. [ ] "Busque por favorecido" → digite uma empresa conhecida (ex.: `XCMG`) →
       aparece o resultado. *(A 1ª busca de favorecido leva ~1s pra baixar o
       índice; depois é instantânea.)*

Deu tudo certo? Atualização concluída. ✅

---

## Se precisar voltar atrás (rollback)

O Cloudflare **guarda todos os deploys anteriores**. Se uma atualização saiu com
problema, você não perde o site antigo:

1. Acesse o painel: https://dash.cloudflare.com → Workers & Pages → **emendometro**.
2. Aba **Deployments** → ache o deploy bom anterior → **⋯ → Rollback**.

Ou simplesmente conserte o dado e refaça os Passos 6–7 (um novo deploy vira a
versão ativa).

---

## Resumo de uma linha (rodada normal, só empenhos novos)

```powershell
cd C:\Users\Usuário\Emendometro\_projetos\emendometro
python baixar_despesas_diarias.py
python processar_dados.py
python gerar_brutos_favorecido.py
python gerar_rankings.py
# (rode o script do Passo 6 para subir o ?v=)
npx wrangler pages deploy site --project-name emendometro --branch main --commit-dirty=true
```

## Depois de um rebuild completo (desde 2015)

O rebuild (`_ferramentas\rebuild_completo.ps1`) baixa de novo todos os arquivos
diários e **substitui** a base. Antes de publicar:

1. **Compare com a base anterior** (guarde uma cópia antes de começar). Diferença
   grande por ano é sinal de problema.
2. **Empenhos que o Portal perdeu.** Alguns empenhos continuam no Portal, mas sem
   data de emissão ("sem informação"), e por isso saem de todos os arquivos
   diários (em dez/2026: 1.336 com autor, R$ 55 mi; ex. 135098000012022NE000031).
   Eles precisam voltar da base anterior, com a coluna `Nota Emendômetro`. O
   script de dez/2026 faz isso: `_ferramentas\corrigir_base_2026-12-23.py`
   (ajuste o nome do arquivo de backup no topo).
3. **Uma linha por empenho.** O Portal republica o empenho alterado no arquivo de
   um dia posterior, com o mesmo `Id Empenho` e o valor atualizado. O downloader
   fica só com a cópia mais recente (`dedup_por_id`), no rebuild e no
   incremental. Sem isso, em dez/2026 a base contava R$ 1,38 bi em dobro.
