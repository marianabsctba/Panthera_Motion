# Caminhos usados pelos scripts. Mude no .env (PM_BASE) se instalou em outro lugar.
$ErrorActionPreference = "Stop"
$Raiz = Split-Path -Parent $PSScriptRoot

$Base = "D:\PantheraMotion"
$envArq = Join-Path $Raiz ".env"
if (Test-Path $envArq) {
    foreach ($linha in Get-Content $envArq) {
        if ($linha -match '^\s*PM_BASE\s*=\s*(.+?)\s*$') { $Base = $Matches[1].Trim('"', "'") }
    }
}

$Comfy = Join-Path $Base "ComfyUI"
$ComfyPy = Join-Path $Base "venv\Scripts\python.exe"
$AppPy = Join-Path $Raiz ".venv\Scripts\python.exe"
$Modelos = Join-Path $Comfy "models"
$ArqPids = Join-Path $Raiz "dados\processos.txt"
