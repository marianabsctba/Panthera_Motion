# Remove o motor e os modelos. Pergunta antes de apagar os seus vídeos.
. "$PSScriptRoot\scripts\comum.ps1"
& (Join-Path $Raiz "stop.ps1")

$r = Read-Host "Apagar o motor e os modelos em $Base (uns 15 GB)? [s/N]"
if ($r -match '^[sS]') { Remove-Item -Recurse -Force $Base; Write-Host "Motor removido." }

$r = Read-Host "Apagar também os seus vídeos e fotos em $(Join-Path $Raiz 'dados')? [s/N]"
if ($r -match '^[sS]') { Remove-Item -Recurse -Force (Join-Path $Raiz "dados"); Write-Host "Vídeos removidos." }

Remove-Item -Recurse -Force (Join-Path $Raiz ".venv") -ErrorAction SilentlyContinue
Write-Host "Pronto. A pasta do código continua aqui; pode apagar à mão se quiser."
