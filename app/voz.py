"""Voz em portugues gerada por texto, local, com o Kokoro (ONNX, roda no processador)."""

from __future__ import annotations

import threading
import wave
from pathlib import Path

from .config import CONFIG

VOZES = [
    {"id": "pf_dora", "rotulo": "Dora (feminina)"},
    {"id": "pm_alex", "rotulo": "Alex (masculina)"},
    {"id": "pm_santa", "rotulo": "Santa (masculina, grave)"},
]
_IDS = {v["id"] for v in VOZES}
MAX_TEXTO = 1500

_modelo = None
_trava = threading.Lock()


class ErroDeVoz(RuntimeError):
    pass


def arquivos() -> tuple[Path, Path]:
    return CONFIG.pasta_voz / "kokoro-v1.0.onnx", CONFIG.pasta_voz / "voices-v1.0.bin"


def disponivel() -> bool:
    modelo, vozes = arquivos()
    if not (modelo.is_file() and vozes.is_file()):
        return False
    try:
        import kokoro_onnx  # noqa: F401
    except ImportError:
        return False
    return True


def _carregar():
    global _modelo
    if _modelo is None:
        if not disponivel():
            raise ErroDeVoz("O modelo de voz não está instalado. Rode o install.ps1.")
        from kokoro_onnx import Kokoro

        modelo, vozes = arquivos()
        _modelo = Kokoro(str(modelo), str(vozes))
    return _modelo


def falar(texto: str, voz: str, velocidade: float, destino: Path) -> float:
    """Gera a fala num WAV mono 16 bits. Devolve a duracao em segundos."""
    if voz not in _IDS:
        raise ErroDeVoz("Voz inválida.")
    texto = (texto or "").strip()
    if not texto:
        raise ErroDeVoz("Escreva o texto da fala.")
    if len(texto) > MAX_TEXTO:
        raise ErroDeVoz(f"O texto passa de {MAX_TEXTO} caracteres.")
    velocidade = max(0.6, min(float(velocidade), 1.5))

    import numpy as np

    with _trava:  # um modelo so, uma fala por vez: segura o uso de memoria
        amostras, taxa = _carregar().create(texto, voice=voz, speed=velocidade, lang="pt-br")
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".parcial.wav")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(taxa)
        w.writeframes((np.clip(amostras, -1.0, 1.0) * 32767).astype(np.int16).tobytes())
    tmp.replace(destino)
    return round(len(amostras) / taxa, 2)
