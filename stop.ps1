# Desliga o app e o motor que o start.ps1 ligou.
. "$PSScriptRoot\scripts\comum.ps1"

if (-not (Test-Path $ArqPids)) { Write-Host "Nada pra desligar."; return }
foreach ($id in Get-Content $ArqPids) {
    if ($id -match '^\d+$') {
        $p = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
        if ($p) { Stop-Process -Id $p.Id -Force; Write-Host "Desligado: $($p.ProcessName) ($($p.Id))" }
    }
}
Remove-Item $ArqPids
