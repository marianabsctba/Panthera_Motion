# Liga o motor (ComfyUI) e o app, e abre o navegador.
param([switch]$SemNavegador)

. "$PSScriptRoot\scripts\comum.ps1"
if (-not (Test-Path $ComfyPy) -or -not (Test-Path $AppPy)) { throw "Rode .\install.ps1 primeiro." }

$porta = 8420
if (Test-Path (Join-Path $Raiz ".env")) {
    foreach ($l in Get-Content (Join-Path $Raiz ".env")) { if ($l -match '^\s*PM_PORTA\s*=\s*(\d+)') { $porta = [int]$Matches[1] } }
}

function EmUso($p) { [bool](Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue) }

$logs = Join-Path $Raiz "dados\logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$pids = @()

if (EmUso 8188) {
    Write-Host "O motor já está ligado na porta 8188."
} else {
    Write-Host "Ligando o motor de vídeo (ComfyUI)..."
    # --offline: o motor não acessa a internet. --listen 127.0.0.1: só este computador.
    $p = Start-Process -FilePath $ComfyPy -WorkingDirectory $Comfy -WindowStyle Hidden -PassThru `
        -ArgumentList @("main.py", "--listen", "127.0.0.1", "--port", "8188", "--disable-auto-launch", "--offline", "--preview-method", "none") `
        -RedirectStandardOutput (Join-Path $logs "motor.log") -RedirectStandardError (Join-Path $logs "motor-erros.log")
    $pids += $p.Id
}

if (EmUso $porta) {
    Write-Host "O app já está ligado na porta $porta."
} else {
    Write-Host "Ligando o app..."
    $p = Start-Process -FilePath $AppPy -WorkingDirectory $Raiz -WindowStyle Hidden -PassThru `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$porta", "--no-server-header") `
        -RedirectStandardOutput (Join-Path $logs "app.log") -RedirectStandardError (Join-Path $logs "app-erros.log")
    $pids += $p.Id
}
if ($pids) { Add-Content $ArqPids ($pids -join "`n") }

$url = "http://127.0.0.1:$porta"
for ($i = 0; $i -lt 40; $i++) {
    try { Invoke-WebRequest "$url/api/estado" -UseBasicParsing -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep -Milliseconds 500 }
}
Write-Host "Panthera Motion em $url (o motor leva uns segundos pra ficar pronto)."
if (-not $SemNavegador) { Start-Process $url }
