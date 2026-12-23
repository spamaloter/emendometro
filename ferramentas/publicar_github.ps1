# Copia o CÓDIGO do Emendômetro (sem dados) para a cópia pública do repositório
# (github.com/spamaloter/emendometro) e, se algo mudou, faz commit e push.
# A pasta de trabalho (_projetos\emendometro) não é tocada.
# Rodar:  pwsh -File publicar_github.ps1 ["mensagem do commit"]
param([string]$Mensagem = "Atualiza código e documentação ($(Get-Date -Format 'dd/MM/yyyy'))")
$ErrorActionPreference = 'Stop'
$raiz = Split-Path $PSScriptRoot -Parent
$src  = Join-Path $raiz '_projetos\emendometro'
$ferr = $PSScriptRoot
$dst  = Join-Path $raiz '_github\emendometro'

$arquivos = 'README.md','LICENSE','.gitignore','MANUAL.md','PROTOCOLO_ATUALIZACAO.md',
  'requirements.txt','processar_dados.py','limpeza.py','extrair_municipios_receita.py',
  'gerar_brutos_favorecido.py','gerar_rankings.py','baixar_transferegov.py',
  'atualizar.ps1','Atualizar-Emendometro.bat','Publicar-Emendometro.bat'
$ferramentas = 'baixar_despesas_diarias.py','rebuild_completo.ps1','publicar_github.ps1','corrigir_base_2026-12-23.py'

New-Item -ItemType Directory -Force (Join-Path $dst 'ferramentas') | Out-Null
foreach ($a in $arquivos) { Copy-Item (Join-Path $src $a) (Join-Path $dst $a) -Force }
foreach ($a in $ferramentas) { Copy-Item (Join-Path $ferr $a) (Join-Path $dst "ferramentas\$a") -Force }

# site/ sem a pasta data/ (gerada pelo pipeline)
$siteDst = Join-Path $dst 'site'
if (Test-Path $siteDst) {
  Get-ChildItem $siteDst -Force | Where-Object Name -ne 'data' | Remove-Item -Recurse -Force
}
New-Item -ItemType Directory -Force $siteDst | Out-Null
Get-ChildItem (Join-Path $src 'site') -Force | Where-Object Name -ne 'data' |
  ForEach-Object { Copy-Item $_.FullName $siteDst -Recurse -Force }

Set-Location $dst
if (-not (Test-Path '.git')) { git init -b main | Out-Null }
git add -A
if (-not (git status --porcelain)) { Write-Host 'Nada mudou desde o último envio.'; exit 0 }
git status --short
git commit -m $Mensagem | Out-Null
if (git remote) { git push -u origin main } else { Write-Host 'Sem remote configurado: commit feito só localmente.' }
