"""Voz em portugues gerada por texto, local.

Dois motores:
- Chatterbox Multilingual (MIT): natural, roda no ambiente proprio (venv-voz)
  como processo, na placa de video quando ela esta livre ou no processador.
- Kokoro (Apache 2.0, ONNX): rapido, roda no processador dentro do app.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import wave
from pathlib import Path

from .config import CONFIG

VOZES = [
    {"id": "panthera_dramatica", "rotulo": "Panthera dramática (natural)", "motor": "chatterbox", "exagero": 0.8, "cfg": 0.3},
    {"id": "panthera_calma", "rotulo": "Panthera calma (natural)", "motor": "chatterbox", "exagero": 0.5, "cfg": 0.5},
    {"id": "pf_dora", "rotulo": "Dora (rápida)", "motor": "kokoro"},
    {"id": "pm_alex", "rotulo": "Alex (rápida, masculina)", "motor": "kokoro"},
    {"id": "pm_santa", "rotulo": "Santa (rápida, masculina, grave)", "motor": "kokoro"},
]
_POR_ID = {v["id"]: v for v in VOZES}
MAX_TEXTO = 1500
MAX_PARTE = 220  # o Chatterbox degrada em trechos longos: fala frase a frase
TEMPO_MAX = 20 * 60
TEXTO_REFERENCIA = "Oi, eu sou a Dora. Estou testando minha voz para o Panthera Motion."

PYTHON_CHATTERBOX = CONFIG.base / "venv-voz" / "Scripts" / "python.exe"
_PROGRAMA = Path(__file__).with_name("voz_chatterbox.py")
_SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_modelo = None
_trava = threading.Lock()  # uma fala por vez: segura o uso de memoria


class ErroDeVoz(RuntimeError):
    pass


def arquivos() -> tuple[Path, Path]:
    return CONFIG.pasta_voz / "kokoro-v1.0.onnx", CONFIG.pasta_voz / "voices-v1.0.bin"


def pesos_chatterbox() -> Path:
    return CONFIG.pasta_voz / "chatterbox"


def disponivel() -> bool:
    """Kokoro instalado (a base: a referencia do Chatterbox tambem sai dele)."""
    modelo, vozes = arquivos()
    if not (modelo.is_file() and vozes.is_file()):
        return False
    try:
        import kokoro_onnx  # noqa: F401
    except ImportError:
        return False
    return True


def chatterbox_disponivel() -> bool:
    p = pesos_chatterbox()
    return (disponivel() and PYTHON_CHATTERBOX.is_file()
            and all((p / n).is_file() for n in ("ve.pt", "t3_mtl23ls_v2.safetensors", "s3gen.pt",
                                                 "grapheme_mtl_merged_expanded_v1.json")))


def vozes_disponiveis() -> list[dict]:
    natural = chatterbox_disponivel()
    return [{"id": v["id"], "rotulo": v["rotulo"]} for v in VOZES if v["motor"] == "kokoro" or natural]


def padrao() -> str:
    lista = vozes_disponiveis()
    return lista[0]["id"] if lista else "pf_dora"


def dividir(texto: str, limite: int = MAX_PARTE) -> list[str]:
    """Quebra em frases e junta frases curtas, sem passar do limite."""
    frases = [f.strip() for f in re.split(r"(?<=[.!?…;])\s+|\n+", texto) if f.strip()]
    partes: list[str] = []
    for frase in frases:
        while len(frase) > limite:  # frase enorme: corta na ultima virgula ou espaco
            corte = max(frase.rfind(",", 0, limite), frase.rfind(" ", 0, limite))
            corte = corte if corte > limite // 3 else limite
            partes.append(frase[:corte + 1].strip())
            frase = frase[corte + 1:].strip()
        if partes and len(partes[-1]) + 1 + len(frase) <= limite and not partes[-1].endswith(("!", "?")):
            partes[-1] = f"{partes[-1]} {frase}"
        elif frase:
            partes.append(frase)
    return partes


def _carregar():
    global _modelo
    if _modelo is None:
        if not disponivel():
            raise ErroDeVoz("O modelo de voz não está instalado. Rode o install.ps1.")
        from kokoro_onnx import Kokoro

        modelo, vozes = arquivos()
        _modelo = Kokoro(str(modelo), str(vozes))
    return _modelo


def _gravar_wav(amostras, taxa: int, destino: Path) -> float:
    import numpy as np

    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".parcial.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes((np.clip(amostras, -1.0, 1.0) * 32767).astype(np.int16).tobytes())
    tmp.replace(destino)
    return round(len(amostras) / taxa, 2)


def _kokoro(texto: str, voz: str, velocidade: float, destino: Path) -> float:
    with _trava:
        amostras, taxa = _carregar().create(texto, voice=voz, speed=velocidade, lang="pt-br")
    return _gravar_wav(amostras, taxa, destino)


def referencia() -> Path:
    """Amostra curta que da o timbre das vozes naturais (feita com a Dora, uma vez)."""
    arq = CONFIG.pasta_voz / "referencia_dora.wav"
    if not arq.is_file():
        _kokoro(TEXTO_REFERENCIA, "pf_dora", 1.0, arq)
    return arq


def _chatterbox(texto: str, cfg: dict, velocidade: float, destino: Path, dispositivo: str) -> float:
    from . import montagem

    ref = referencia()
    destino.parent.mkdir(parents=True, exist_ok=True)
    bruto = destino.with_suffix(".bruto.wav")
    pedido = {
        "pesos": str(pesos_chatterbox()), "dispositivo": "cuda" if dispositivo == "cuda" else "cpu",
        "referencia": str(ref), "exagero": cfg["exagero"], "cfg": cfg["cfg"],
        "partes": dividir(texto), "destino": str(bruto),
    }
    ambiente = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        with _trava:
            try:
                # -I: isolado, nao carrega nada da pasta atual nem do usuario
                r = subprocess.run([str(PYTHON_CHATTERBOX), "-I", str(_PROGRAMA)], input=json.dumps(pedido),
                                   env=ambiente, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=TEMPO_MAX, creationflags=_SEM_JANELA)
            except subprocess.TimeoutExpired as e:
                raise ErroDeVoz("A voz demorou demais.") from e
        if r.returncode != 0 or not bruto.is_file():
            texto_erro = (r.stderr or "").lower()
            if "out of memory" in texto_erro:
                raise ErroDeVoz("Faltou memória na placa de vídeo para a voz. Tente de novo em instantes.")
            ultima = [l for l in (r.stderr or "").strip().splitlines() if l.strip()][-1:] or ["erro desconhecido"]
            raise ErroDeVoz(f"A voz natural falhou: {ultima[0][:300]}")
        if abs(velocidade - 1.0) > 0.01:
            montagem._rodar(["-y", "-i", str(bruto), "-af", f"atempo={velocidade:.2f}", "-ac", "1",
                             "-c:a", "pcm_s16le", str(destino)])
        else:
            bruto.replace(destino)
        return round(montagem.duracao(destino), 2)
    finally:
        bruto.unlink(missing_ok=True)


def falar(texto: str, voz: str, velocidade: float, destino: Path, dispositivo: str = "cpu") -> float:
    """Gera a fala num WAV mono 16 bits. Devolve a duracao em segundos.

    `dispositivo` ("cuda" ou "cpu") vale so para as vozes naturais.
    """
    cfg = _POR_ID.get(voz)
    if not cfg:
        raise ErroDeVoz("Voz inválida.")
    texto = (texto or "").strip()
    if not texto:
        raise ErroDeVoz("Escreva o texto da fala.")
    if len(texto) > MAX_TEXTO:
        raise ErroDeVoz(f"O texto passa de {MAX_TEXTO} caracteres.")
    velocidade = max(0.6, min(float(velocidade), 1.5))
    if cfg["motor"] == "kokoro":
        return _kokoro(texto, voz, velocidade, destino)
    if not chatterbox_disponivel():
        raise ErroDeVoz("A voz natural não está instalada. Rode o install.ps1 ou escolha uma voz rápida.")
    return _chatterbox(texto, cfg, velocidade, destino, dispositivo)
