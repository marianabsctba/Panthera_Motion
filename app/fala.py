"""Boca sincronizada: o personagem fala o texto, com o MuseTalk 1.5.

O MuseTalk roda no proprio ambiente Python (PyTorch 2.0 + mmcv), separado do
app e do ComfyUI, e e chamado como processo pelo boca_musetalk.py, a versao
propria da inferencia (mantem os quadros sem rosto). Os caminhos passados a ele
sao todos gerados pelo app (ids hex), nunca vindos do usuario.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from pathlib import Path

from . import montagem
from .config import CONFIG
from .presets import FPS

PASTA = CONFIG.base / "MuseTalk"
PYTHON = CONFIG.base / "venv-musetalk" / "Scripts" / "python.exe"
PASTA_FFMPEG = CONFIG.base / "ffmpeg"
UNET = PASTA / "models" / "musetalkV15" / "unet.pth"
TEMPO_MAX = 30 * 60
_PROGRAMA = Path(__file__).with_name("boca_musetalk.py")
_SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_trava = threading.Lock()  # uma sincronizacao por vez, pra nao disputar a placa


class ErroDeFala(RuntimeError):
    pass


def disponivel() -> bool:
    return PYTHON.is_file() and UNET.is_file() and (PASTA_FFMPEG / "ffmpeg.exe").is_file()


def preparar_audio(fala: Path, atraso: float, duracao_video: float, destino: Path) -> float:
    """Coloca a fala no tempo certo e completa com silencio ate o fim do video.

    Assim o video falado tem o mesmo tamanho do original e a boca fica fechada
    antes e depois da fala. Devolve a duracao da fala.
    """
    segundos = montagem.duracao(fala)
    atraso = max(0.0, min(atraso, 10.0))
    if atraso + segundos > duracao_video + 0.1:
        raise ErroDeFala(
            f"A fala tem {segundos:.1f} s e começa em {atraso:.1f} s, mas a cena tem {duracao_video:.1f} s. "
            "Encurte o texto, aumente a velocidade da voz ou use uma cena mais longa."
        )
    ms = int(atraso * 1000)
    destino.parent.mkdir(parents=True, exist_ok=True)
    montagem._rodar(["-y", "-i", str(fala), "-af",
                     f"aformat=sample_rates=16000:channel_layouts=mono,adelay={ms},apad,atrim=0:{duracao_video:.3f}",
                     "-c:a", "pcm_s16le", str(destino)])
    return segundos


def sincronizar(video: Path, audio: Path, destino: Path, pasta_temp: Path) -> None:
    """Gera `destino`: o video com a boca seguindo o audio, e o audio junto."""
    if not disponivel():
        raise ErroDeFala("A boca sincronizada não está instalada. Rode o install.ps1.")
    pasta_temp.mkdir(parents=True, exist_ok=True)
    try:
        mudo = pasta_temp / "mudo.mp4"
        pedido = {
            "musetalk": str(PASTA), "ffmpeg": str(PASTA_FFMPEG / "ffmpeg.exe"), "temp": str(pasta_temp),
            "video": str(video), "audio": str(audio), "saida": str(mudo), "fps": FPS,
            "unet": str(UNET), "unet_config": str(UNET.with_name("musetalk.json")),
        }
        ambiente = {**os.environ, "PYTHONIOENCODING": "utf-8", "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}
        with _trava:
            try:
                # -I: isolado; o proprio programa poe a pasta do MuseTalk no caminho
                r = subprocess.run([str(PYTHON), "-I", str(_PROGRAMA)], input=json.dumps(pedido), env=ambiente,
                                   capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=TEMPO_MAX, creationflags=_SEM_JANELA)
            except subprocess.TimeoutExpired as e:
                raise ErroDeFala("A boca sincronizada demorou demais.") from e
        if r.returncode != 0 or not mudo.is_file():
            texto = (r.stderr or "") + (r.stdout or "")
            if '"sem_rosto"' in texto:
                raise ErroDeFala("Não achei um rosto de frente nesse vídeo.")
            if "out of memory" in texto.lower():
                raise ErroDeFala("Faltou memória na placa de vídeo. Espere as gerações terminarem e tente de novo.")
            # a ultima linha do erro (fim do traceback) explica melhor que o log normal
            ultima = [l for l in (r.stderr or "").strip().splitlines() if l.strip() and "%|" not in l][-1:] or ["erro desconhecido"]
            raise ErroDeFala(f"A boca sincronizada falhou: {ultima[0][:300]}")
        # junta a fala, com AAC 48 kHz e faststart, igual aos outros videos do app
        destino.parent.mkdir(parents=True, exist_ok=True)
        tmp = destino.with_name(destino.stem + ".parcial.mp4")
        try:
            montagem._rodar(["-y", "-i", str(mudo), "-i", str(audio), "-map", "0:v", "-map", "1:a",
                             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                             "-shortest", "-movflags", "+faststart", str(tmp)])
            tmp.replace(destino)
        finally:
            tmp.unlink(missing_ok=True)
    finally:
        shutil.rmtree(pasta_temp, ignore_errors=True)
