# Instala o Panthera Motion: app, motor ComfyUI, modelo Wan 2.2 5B, voz e boca sincronizada.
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
if ($disco -lt 40) { throw ("Pouco espaço em {0}: {1:N0} GB livres, precisa de uns 40 GB." -f $Base, $disco) }
# sem cache do pip: os instaladores do PyTorch ocupam uns 8 GB e nao servem depois
$env:PIP_NO_CACHE_DIR = "1"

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

Passo "Voz natural (Chatterbox Multilingual, uns 8 GB com o ambiente)"
# Ambiente proprio (PyTorch 2.6): o app chama como processo, na placa ou no processador.
$vozPy = Join-Path $Base "venv-voz\Scripts\python.exe"
if (-not (Test-Path $vozPy)) { & py -3.12 -m venv (Join-Path $Base "venv-voz") }
& $vozPy -m pip install -q --upgrade pip
& $vozPy -m pip install -q torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
& $vozPy -m pip install -q chatterbox-tts==0.1.7 --extra-index-url https://download.pytorch.org/whl/cu124
& $vozPy -c "import torch; from chatterbox.mtl_tts import SUPPORTED_LANGUAGES; assert 'pt' in SUPPORTED_LANGUAGES"
if ($LASTEXITCODE -ne 0) { throw "O ambiente da voz natural não ficou certo." }
$pastaCb = Join-Path $pastaVoz "chatterbox"
New-Item -ItemType Directory -Force $pastaCb | Out-Null
$pesosCb = @(
    @("ve.pt", 5698626), @("t3_mtl23ls_v2.safetensors", 2143989752), @("s3gen.pt", 1057165844),
    @("grapheme_mtl_merged_expanded_v1.json", 69989), @("conds.pt", 107374), @("Cangjie5_TC.json", 1920163),
    @("mtl_tokenizer.json", 68125), @("tokenizer.json", 25470)
)
foreach ($a in $pesosCb) {
    $destino = Join-Path $pastaCb $a[0]
    if ((Test-Path $destino) -and (Get-Item $destino).Length -eq $a[1]) { Write-Host "  já existe: $($a[0])"; continue }
    Write-Host "  baixando: $($a[0])"
    curl.exe -L --fail --retry 5 -C - -o $destino "$hf/ResembleAI/chatterbox/resolve/main/$($a[0])"
    if ($LASTEXITCODE -ne 0) { throw "Falha ao baixar $($a[0])" }
}

Passo "Boca sincronizada (MuseTalk 1.5, uns 9 GB com o ambiente)"
# O MuseTalk precisa de PyTorch 2.0 e da familia mmcv, por isso tem ambiente proprio (Python 3.10).
& py -3.10 -c "import sys" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Pulei: precisa do Python 3.10 (py -3.10). O resto do app funciona sem a boca." -ForegroundColor Yellow
} else {
    $muse = Join-Path $Base "MuseTalk"
    if (-not (Test-Path $muse)) {
        git clone https://github.com/TMElyralab/MuseTalk.git $muse
        git -C $muse checkout -q c7513c27150a86d8c11222a5058940269fd06196
    }
    $musePy = Join-Path $Base "venv-musetalk\Scripts\python.exe"
    if (-not (Test-Path $musePy)) { & py -3.10 -m venv (Join-Path $Base "venv-musetalk") }
    # trava as versoes: sem isso alguma dependencia puxa um PyTorch novo e quebra o mmcv
    $trava = Join-Path $Base "musetalk-trava.txt"
    Set-Content $trava "torch==2.0.1+cu118`ntorchvision==0.15.2+cu118`ntorchaudio==2.0.2+cu118`nnumpy==1.23.5`nsetuptools<70" -Encoding ascii
    $cu118 = "https://download.pytorch.org/whl/cu118"
    & $musePy -m pip install -q --upgrade "pip<25" "setuptools<70" wheel
    & $musePy -m pip install -q torch==2.0.1+cu118 torchvision==0.15.2+cu118 torchaudio==2.0.2+cu118 --index-url $cu118
    & $musePy -m pip install -q -c $trava --extra-index-url $cu118 diffusers==0.30.2 accelerate==0.28.0 numpy==1.23.5 `
        opencv-python==4.9.0.80 soundfile==0.12.1 transformers==4.39.2 huggingface_hub==0.30.2 librosa==0.11.0 `
        einops==0.8.1 "imageio[ffmpeg]" omegaconf ffmpeg-python moviepy requests mmengine
    & $musePy -m pip install -q -c $trava --extra-index-url $cu118 "mmcv==2.0.1" -f https://download.openmmlab.com/mmcv/dist/cu118/torch2.0.0/index.html
    & $musePy -m pip install -q -c $trava --extra-index-url $cu118 "mmdet==3.1.0" "mmpose==1.1.0"
    # GFPGAN: devolve a nitidez da boca (o MuseTalk trabalha em 256 px)
    & $musePy -m pip install -q -c $trava --extra-index-url $cu118 gfpgan==1.3.8
    & $musePy -c "import torch, mmcv, mmpose; from mmcv.ops import nms; assert torch.cuda.is_available(), 'CUDA não disponível'"
    if ($LASTEXITCODE -ne 0) { throw "O ambiente do MuseTalk não ficou certo." }

    $pesos = @(
        @("TMElyralab/MuseTalk", "musetalkV15/unet.pth", 3400074924),
        @("TMElyralab/MuseTalk", "musetalkV15/musetalk.json", 0),
        @("stabilityai/sd-vae-ft-mse", "config.json", 0, "sd-vae"),
        @("stabilityai/sd-vae-ft-mse", "diffusion_pytorch_model.bin", 334707217, "sd-vae"),
        @("openai/whisper-tiny", "config.json", 0, "whisper"),
        @("openai/whisper-tiny", "pytorch_model.bin", 151095027, "whisper"),
        @("openai/whisper-tiny", "preprocessor_config.json", 0, "whisper"),
        @("yzd-v/DWPose", "dw-ll_ucoco_384.pth", 406878486, "dwpose"),
        @("ManyOtherFunctions/face-parse-bisent", "79999_iter.pth", 53289463, "face-parse-bisent"),
        @("ManyOtherFunctions/face-parse-bisent", "resnet18-5c106cde.pth", 46827520, "face-parse-bisent")
    )
    foreach ($a in $pesos) {
        $rel = if ($a.Count -gt 3) { "$($a[3])\$($a[1])" } else { $a[1] -replace "/", "\" }
        $destino = Join-Path $muse "models\$rel"
        New-Item -ItemType Directory -Force (Split-Path $destino) | Out-Null
        if ((Test-Path $destino) -and ($a[2] -eq 0 -or (Get-Item $destino).Length -eq $a[2])) { Write-Host "  já existe: $rel"; continue }
        Write-Host "  baixando: $rel"
        curl.exe -L --fail --retry 5 -C - -o $destino "$hf/$($a[0])/resolve/main/$($a[1])"
        if ($LASTEXITCODE -ne 0) { throw "Falha ao baixar $rel" }
    }
    $pastaGf = Join-Path $muse "gfpgan\weights"
    New-Item -ItemType Directory -Force $pastaGf | Out-Null
    $pesosGf = @(
        @("https://github.com/TencentARC/GFPGAN/releases/download/v1.3.0/GFPGANv1.4.pth", 348632874),
        @("https://github.com/xinntao/facexlib/releases/download/v0.1.0/detection_Resnet50_Final.pth", 109497761),
        @("https://github.com/xinntao/facexlib/releases/download/v0.2.2/parsing_parsenet.pth", 85331193)
    )
    foreach ($a in $pesosGf) {
        $destino = Join-Path $pastaGf (Split-Path $a[0] -Leaf)
        if ((Test-Path $destino) -and (Get-Item $destino).Length -eq $a[1]) { Write-Host "  já existe: $(Split-Path $destino -Leaf)"; continue }
        Write-Host "  baixando: $(Split-Path $destino -Leaf)"
        curl.exe -L --fail --retry 5 -C - -o $destino $a[0]
        if ($LASTEXITCODE -ne 0) { throw "Falha ao baixar $(Split-Path $destino -Leaf)" }
    }
    # o MuseTalk chama "ffmpeg" pelo nome: usa o mesmo FFmpeg do app
    $pastaFf = Join-Path $Base "ffmpeg"
    New-Item -ItemType Directory -Force $pastaFf | Out-Null
    $ff = & $AppPy -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
    Copy-Item $ff (Join-Path $pastaFf "ffmpeg.exe") -Force
}

New-Item -ItemType Directory -Force (Join-Path $Raiz "dados") | Out-Null
Passo "Pronto. Rode .\start.ps1"
