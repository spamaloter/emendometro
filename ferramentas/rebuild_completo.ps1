# Rebuild completo da base de empenhos de emendas (2015 -> hoje), retomando do checkpoint.
# - Se o Portal bloquear e o downloader abortar (codigo 3), espera 45 min e retoma sozinho.
# - Mantem o PC acordado enquanto roda (SetThreadExecutionState; nao altera configuracoes
#   de energia). Para parar: feche esta janela.
# Rodar com PowerShell 7:  pwsh -File rebuild_completo.ps1
$ErrorActionPreference = 'Continue'
$pasta = $PSScriptRoot
if (-not $env:EMENDOMETRO_DADOS) { $env:EMENDOMETRO_DADOS = Join-Path (Split-Path $pasta -Parent) '_dados_brutos' }
$env:PYTHONIOENCODING = 'utf-8'

Add-Type -Namespace W -Name P -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
[W.P]::SetThreadExecutionState([uint32]'0x80000001') | Out-Null   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED

$tentativa = 0
try {
  while ($true) {
    $tentativa++
    Write-Host "$(Get-Date -Format 'dd/MM HH:mm') rodada $tentativa do downloader"
    $p = Start-Process python -ArgumentList '-u', (Join-Path $pasta 'baixar_despesas_diarias.py') `
         -WorkingDirectory $pasta -NoNewWindow -Wait -PassThru
    $cod = $p.ExitCode
    Write-Host "$(Get-Date -Format 'dd/MM HH:mm') downloader saiu com codigo $cod"
    if ($cod -eq 3 -and $tentativa -lt 40) {
      Write-Host "bloqueio do Portal - esperando 45 min para retomar"
      Start-Sleep -Seconds 2700
      continue
    }
    break
  }
} finally {
  [W.P]::SetThreadExecutionState([uint32]'0x80000000') | Out-Null   # libera
  Write-Host "$(Get-Date -Format 'dd/MM HH:mm') fim (codigo $cod). Pode fechar a janela."
}
