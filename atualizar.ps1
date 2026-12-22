# =====================================================================
#  Emendômetro — atualização automática
#  Roda o pipeline (baixar -> processar -> gerar brutos), sobe o ?v=,
#  publica no Cloudflare e confere no ar. NÃO publica se os números
#  parecerem errados.
#  Rode pelo atalho "Atualizar-Emendometro.bat" (dois cliques).
# =====================================================================

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new() } catch {}

# --- caminhos --------------------------------------------------------
$repo        = $PSScriptRoot                                   # ...\_projetos\emendometro
$downloads   = Split-Path (Split-Path $repo)                   # ...\Downloads
# Bases: EMENDOMETRO_DADOS, se definida; senão <raiz>\_dados_brutos.
$dados       = if ($env:EMENDOMETRO_DADOS) { $env:EMENDOMETRO_DADOS } else { Join-Path $downloads '_dados_brutos' }
$ferramentas = Join-Path $downloads '_ferramentas'
$baixador    = Join-Path $ferramentas 'baixar_despesas_diarias.py'
# no repositório público o baixador fica em ferramentas\ dentro do próprio repo
if (-not (Test-Path $baixador)) { $baixador = Join-Path $repo 'ferramentas\baixar_despesas_diarias.py' }
$site        = Join-Path $repo 'site'
$idxPath     = Join-Path $repo 'site\data\index.json'
$estadoPath  = Join-Path $repo '.ultima_atualizacao.json'
$URL_SITE    = 'https://emendometro.pages.dev'

if (Test-Path $dados) { $env:EMENDOMETRO_DADOS = $dados }

# python: usa o venv se existir, senão o python do sistema
$py = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { $py = 'python' }

# --- helpers ---------------------------------------------------------
function Titulo($t) {
  Write-Host ''
  Write-Host ('=' * 64) -ForegroundColor Cyan
  Write-Host "  $t" -ForegroundColor Cyan
  Write-Host ('=' * 64) -ForegroundColor Cyan
}
function Abortar($msg) {
  Write-Host ''
  Write-Host "  ⨯ $msg" -ForegroundColor Red
  Write-Host '  Nada foi publicado. O site no ar continua como estava.' -ForegroundColor Yellow
  Write-Host ''
  Read-Host 'Pressione Enter para fechar'
  exit 1
}
function Rodar($script, $desc) {
  Titulo $desc
  & $py $script
  if ($LASTEXITCODE -ne 0) { Abortar "$desc falhou (código $LASTEXITCODE)." }
}
function SimNao($pergunta, $padraoSim) {
  $dica = if ($padraoSim) { '[S/n]' } else { '[s/N]' }
  $r = Read-Host "$pergunta $dica"
  if ([string]::IsNullOrWhiteSpace($r)) { return $padraoSim }
  return ($r.Trim().ToLower() -eq 's')
}

Titulo 'EMENDÔMETRO — atualização automática'
Write-Host "  Repositório: $repo"
Write-Host "  Bases em:    $dados"
Write-Host "  Publica em:  $URL_SITE"
if (-not (Test-Path $dados)) {
  Abortar "Pasta de bases não encontrada: $dados. As bases foram movidas? Ajuste e rode de novo."
}

# --- 1. baixar empenhos do Portal ------------------------------------
# O Portal libera só ~30 arquivos diários a cada ~10 min. Por isso o padrão é
# INCREMENTAL: baixa da data mais recente da base (menos 7 dias de folga) até
# hoje e troca essa janela na base (~30 min). O rebuild COMPLETO desde 2015
# leva ~1 dia e só vale como acerto de contas periódico.
$baseCsv = Join-Path $dados 'emendas_oficial_2015_2026.csv'
if (SimNao 'Baixar os empenhos novos do Portal? (incremental, ~30 min)' $true) {
  if (-not (Test-Path $baixador)) { Abortar "Não achei o baixador em $baixador" }
  if (SimNao '  Em vez disso, fazer o rebuild COMPLETO desde 2015? (~1 dia, PC ligado)' $false) {
    Titulo '1/5 · Rebuild completo da base (Portal da Transparência)'
    & $py $baixador
  } else {
    $desde = & $py -c "import pandas as pd,sys; d=pd.read_csv(sys.argv[1],usecols=lambda c:c.startswith('Data Emiss'),low_memory=False); m=pd.to_datetime(d.iloc[:,0],dayfirst=True,errors='coerce').max(); print((m-pd.Timedelta(days=7)).date())" $baseCsv
    if ($LASTEXITCODE -ne 0 -or -not $desde) { Abortar 'Não consegui ler a data mais recente da base.' }
    Titulo "1/5 · Baixando empenhos de $desde até hoje (incremental)"
    & $py $baixador --desde $desde
  }
  if ($LASTEXITCODE -ne 0) { Abortar "O download falhou (código $LASTEXITCODE). Se foi bloqueio do Portal, espere ~30 min e rode de novo — ele retoma." }
} else {
  Write-Host '  → Pulando o download; vou reprocessar a base que já está no disco.' -ForegroundColor DarkGray
}

# --- 2. remapear Receita (só se baixou receita.zip nova) -------------
if (SimNao 'Você baixou uma receita.zip NOVA? (remapear CNPJ->cidade, ~30 min)' $false) {
  Rodar (Join-Path $repo 'extrair_municipios_receita.py') '2/5 · Remapeando CNPJ -> município (Receita)'
} else {
  Write-Host '  → Pulando o remapeamento da Receita.' -ForegroundColor DarkGray
}

# --- 2b. convênios do TransfereGov (não aborta se o repositório estiver fora) ---
Titulo '2/5 · Atualizando convênios, licitações e contratos (TransfereGov)'
& $py (Join-Path $repo 'baixar_transferegov.py')
if ($LASTEXITCODE -ne 0) {
  Write-Host '  → Algum arquivo do TransfereGov não veio; segui com a versão anterior dele.' -ForegroundColor Yellow
}

# --- 3. pipeline principal ------------------------------------------
Rodar (Join-Path $repo 'processar_dados.py') '3/5 · Processando dados (gera o site/data)'

# --- 4. recortes por favorecido -------------------------------------
Rodar (Join-Path $repo 'gerar_brutos_favorecido.py') '4/5 · Gerando recortes por favorecido (CSV)'
Rodar (Join-Path $repo 'gerar_rankings.py') '4/5 · Gerando rankings (cidades, empresas, linha do tempo + IPCA)'

# --- 5. sanity check ------------------------------------------------
Titulo '5/5 · Conferência antes de publicar'
if (-not (Test-Path $idxPath)) { Abortar "index.json não foi gerado ($idxPath)." }
$nums = & $py -c "import json,sys; d=json.load(open(sys.argv[1],encoding='utf-8')); print(d.get('total_bruto_geral', d.get('total_geral',0))); print(sum(1 for a in d['autores'] if a.get('tipo')=='parlamentar'))" $idxPath
$totalNovo = [double]$nums[0]
$autNovo   = [int]$nums[1]
$fmt = '{0:N0}' -f $totalNovo
Write-Host "  Total empenhado (bruto): R$ $fmt"
Write-Host "  Parlamentares:           $autNovo"

if (Test-Path $estadoPath) {
  $prev = Get-Content $estadoPath -Raw | ConvertFrom-Json
  $quedaTotal = ($prev.total -gt 0) -and ($totalNovo -lt $prev.total * 0.9)
  $quedaAut   = ($prev.autores -gt 0) -and ($autNovo   -lt $prev.autores * 0.9)
  Write-Host ("  (rodada anterior: R$ {0:N0} e {1} parlamentares)" -f [double]$prev.total, [int]$prev.autores) -ForegroundColor DarkGray
  if ($quedaTotal -or $quedaAut) {
    Write-Host ''
    Write-Host '  ⚠  Os números caíram mais de 10% em relação à última rodada.' -ForegroundColor Yellow
    Write-Host '     Isso costuma ser sinal de base baixada incompleta.' -ForegroundColor Yellow
    if (-not (SimNao '  Publicar assim mesmo?' $false)) {
      Abortar 'Publicação cancelada por você (números suspeitos).'
    }
  } else {
    Write-Host '  ✓ Números coerentes com a rodada anterior.' -ForegroundColor Green
  }
} else {
  Write-Host '  (primeira rodada com o programinha; sem histórico para comparar)' -ForegroundColor DarkGray
}

# --- sobe o ?v= (cache-busting) -------------------------------------
Titulo 'Quebrando o cache (subindo o ?v=)'
$enc  = New-Object System.Text.UTF8Encoding($false)   # UTF-8 sem BOM (preserva acentos)
$html = Get-ChildItem (Join-Path $site '*.html')
$atual = [int]([regex]::Match((Get-Content $html[0].FullName -Raw), '\?v=(\d+)').Groups[1].Value)
$novo  = $atual + 1
foreach ($f in $html) {
  $t = [System.IO.File]::ReadAllText($f.FullName)
  $t = [regex]::Replace($t, '\?v=\d+', "?v=$novo")
  [System.IO.File]::WriteAllText($f.FullName, $t, $enc)
}
Write-Host "  Versão dos dados: v=$atual -> v=$novo"

# --- publica (Cloudflare Pages via Wrangler) ------------------------
Titulo 'Publicando no Cloudflare Pages'
if (-not (Get-Command npx -ErrorAction SilentlyContinue)) {
  $nodedir = 'C:\Program Files\nodejs'
  if (Test-Path $nodedir) { $env:Path = "$nodedir;$env:Path" }
}
Push-Location $repo
$deployArgs = @('-y','wrangler','pages','deploy','site','--project-name','emendometro','--branch','main','--commit-dirty=true')
& npx @deployArgs
if ($LASTEXITCODE -ne 0) {
  Write-Host '  Deploy falhou (pode ser rede). Tentando mais uma vez...' -ForegroundColor Yellow
  & npx @deployArgs
}
$deployOk = ($LASTEXITCODE -eq 0)
Pop-Location
if (-not $deployOk) { Abortar 'O deploy falhou duas vezes. Tente rodar de novo mais tarde.' }

# --- salva o estado para a próxima conferência ----------------------
@{ total = $totalNovo; autores = $autNovo; versao = $novo; quando = (Get-Date -Format 'yyyy-MM-dd HH:mm') } |
  ConvertTo-Json | Set-Content -Path $estadoPath -Encoding UTF8

# --- confere no ar --------------------------------------------------
Titulo 'Conferindo no ar'
try {
  $resp = Invoke-WebRequest "$URL_SITE/data/index.json?v=$novo" -UseBasicParsing -TimeoutSec 30
  $liveTotal = ([regex]::Match($resp.Content, '"total_bruto_geral"\s*:\s*([0-9.]+)')).Groups[1].Value
  if ($liveTotal) {
    Write-Host "  ✓ Site respondendo. Total no ar: R$ $('{0:N0}' -f [double]$liveTotal)" -ForegroundColor Green
  } else {
    Write-Host '  ✓ Site respondendo (200).' -ForegroundColor Green
  }
} catch {
  Write-Host '  ⚠ Não consegui conferir agora (pode levar 1-2 min para propagar). Abra o site no navegador.' -ForegroundColor Yellow
}

Titulo 'PRONTO! Atualização publicada. ✅'
Write-Host "  Acesse (aba anônima p/ não pegar cache seu): $URL_SITE"
Write-Host ''
Read-Host 'Pressione Enter para fechar'
