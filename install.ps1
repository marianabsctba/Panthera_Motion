# Instala o Panthera Motion: app, motor ComfyUI e o modelo Wan 2.2 5B.
# Uso: .\install.ps1            (instala em D:\PantheraMotion)
#      .\install.ps1 -Base E:\PM
param([string]$Base = "")

. "$PSScriptRoot\scripts\comum.ps1"
if ($Base) {
    $Base = [IO.Path]::GetFullPath($Base)
    Set-Content (Join-Path $Raiz ".env") "PM_BASE=$Base" -Encoding utf8
    . "$PSScriptRoot\scripts\comum.ps1"
}

function Passo($texto) { Write-Host "`n== $texto" -ForegroundColor Magenta }
function Exigir($cmd, $dica) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "Falta $cmd. $dica" }
}

Passo "Conferindo o que o computador tem"
Exigir git "Instale o Git: https://git-scm.com"
Exigir py "Instale o Python 3.12: https://www.python.org"
& py -3.12 -c "import sys" 2>$null
if ($LASTEXITCODE -ne 0) { throw "Precisa do Python 3.12 (py -3.12)." }
if (-not (Get-Command nvidia-smi -ErrorAction SilentlyContinue)) { throw "Não achei placa NVIDIA (nvidia-smi). O motor local precisa dela." }
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
$disco = (Get-PSDrive ([IO.Path]::GetPathRoot($Base).TrimEnd(':\'))).Free / 1GB
if ($disco -lt 20) { throw ("Pouco espaço em {0}: {1:N0} GB livres, precisa de uns 20 GB." -f $Base, $disco) }

Passo "App (ambiente Python leve)"
if (-not (Test-Path $AppPy)) { & py -3.12 -m venv (Join-Path $Raiz ".venv") }
& $AppPy -m pip install -q --upgrade pip
& $AppPy -m pip install -q -r (Join-Path $Raiz "requirements.txt")

Passo "Motor ComfyUI em $Base"
New-Item -ItemType Directory -Force $Base | Out-Null
if (-not (Test-Path $Comfy)) { git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git $Comfy }
$gguf = Join-Path $Comfy "custom_nodes\ComfyUI-GGUF"
if (-not (Test-Path $gguf)) { git clone --depth 1 https://github.com/city96/ComfyUI-GGUF.git $gguf }
if (-not (Test-Path $ComfyPy)) { & py -3.12 -m venv (Join-Path $Base "venv") }
$env:PIP_CACHE_DIR = Join-Path $Base "pip-cache"
& $ComfyPy -m pip install -q --upgrade pip
& $ComfyPy -m pip install -q torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu130
& $ComfyPy -m pip install -q -r (Join-Path $Comfy "requirements.txt")
& $ComfyPy -m pip install -q -r (Join-Path $gguf "requirements.txt")
& $ComfyPy -c "import torch; assert torch.cuda.is_available(), 'CUDA não disponível'; print('GPU:', torch.cuda.get_device_name(0))"

Passo "Modelos do Wan 2.2 5B (uns 11 GB)"
$hf = "https://huggingface.co"
$arquivos = @(
    @("$hf/QuantStack/Wan2.2-TI2V-5B-GGUF/resolve/main/Wan2.2-TI2V-5B-Q5_K_M.gguf", "unet\Wan2.2-TI2V-5B-Q5_K_M.gguf", 3810603360),
    @("$hf/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", "text_encoders\umt5_xxl_fp8_e4m3fn_scaled.safetensors", 0),
    @("$hf/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/vae/wan2.2_vae.safetensors", "vae\wan2.2_vae.safetensors", 0)
)
foreach ($a in $arquivos) {
    $destino = Join-Path $Modelos $a[1]
    New-Item -ItemType Directory -Force (Split-Path $destino) | Out-Null
    if ((Test-Path $destino) -and ($a[2] -eq 0 -or (Get-Item $destino).Length -eq $a[2])) {
        Write-Host "  já existe: $($a[1])"; continue
    }
    Write-Host "  baixando: $($a[1])"
    curl.exe -L --fail --retry 5 -C - -o $destino $a[0]
    if ($LASTEXITCODE -ne 0) { throw "Falha ao baixar $($a[1])" }
}

Passo "Voz em português (Kokoro, uns 350 MB)"
$pastaVoz = Join-Path $Base "voz"
New-Item -ItemType Directory -Force $pastaVoz | Out-Null
$k = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
foreach ($nome in @("kokoro-v1.0.onnx", "voices-v1.0.bin")) {
    $destino = Join-Path $pastaVoz $nome
    if (Test-Path $destino) { Write-Host "  já existe: $nome"; continue }
    curl.exe -L --fail --retry 5 -o $destino "$k/$nome"
    if ($LASTEXITCODE -ne 0) { throw "Falha ao baixar $nome" }
}

New-Item -ItemType Directory -Force (Join-Path $Raiz "dados") | Out-Null
Passo "Pronto. Rode .\start.ps1"
