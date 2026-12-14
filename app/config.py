"""Configuracao lida do ambiente (.env opcional), com padroes seguros."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _carregar_env(arquivo: Path) -> None:
    """Le um .env simples (CHAVE=valor) sem sobrescrever o ambiente."""
    if not arquivo.is_file():
        return
    for linha in arquivo.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, valor = linha.split("=", 1)
        os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))


_carregar_env(RAIZ / ".env")


@dataclass(frozen=True)
class Config:
    host: str = os.environ.get("PM_HOST", "127.0.0.1")
    porta: int = int(os.environ.get("PM_PORTA", "8420"))
    comfy_url: str = os.environ.get("PM_COMFY_URL", "http://127.0.0.1:8188").rstrip("/")
    dados: Path = Path(os.environ.get("PM_DADOS", str(RAIZ / "dados"))).resolve()
    max_upload_mb: int = int(os.environ.get("PM_MAX_UPLOAD_MB", "25"))
    max_armazenamento_gb: float = float(os.environ.get("PM_MAX_ARMAZENAMENTO_GB", "20"))
    modelo_unet: str = os.environ.get("PM_MODELO", "Wan2.2-TI2V-5B-Q5_K_M.gguf")
    modelo_texto: str = os.environ.get("PM_TEXTO", "umt5_xxl_fp8_e4m3fn_scaled.safetensors")
    modelo_vae: str = os.environ.get("PM_VAE", "wan2.2_vae.safetensors")
    base: Path = Path(os.environ.get("PM_BASE", r"D:\PantheraMotion"))

    @property
    def pasta_voz(self) -> Path:
        return self.base / "voz"

    @property
    def pasta_entradas(self) -> Path:
        return self.dados / "entradas"

    @property
    def pasta_videos(self) -> Path:
        return self.dados / "videos"

    @property
    def banco(self) -> Path:
        return self.dados / "panthera_motion.db"


CONFIG = Config()
