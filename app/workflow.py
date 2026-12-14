"""Monta o fluxo do ComfyUI (formato de API) para o Wan 2.2 TI2V 5B em GGUF."""

from __future__ import annotations

from .config import CONFIG
from .presets import FPS


def montar(
    *,
    imagem: str,
    positivo: str,
    negativo: str,
    largura: int,
    altura: int,
    quadros: int,
    passos: int,
    semente: int,
    prefixo: str,
    cfg: float = 5.0,
    shift: float = 8.0,
) -> dict:
    """Devolve o grafo pronto para POST /prompt.

    Os ids dos nos sao fixos para o app saber em qual etapa a geracao esta.
    """
    if largura % 32 or altura % 32:
        raise ValueError("largura e altura precisam ser múltiplos de 32")
    if (quadros - 1) % 4:
        raise ValueError("o número de quadros precisa ser 4k + 1")

    return {
        "1": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": CONFIG.modelo_unet}},
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": CONFIG.modelo_texto, "type": "wan", "device": "default"},
        },
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": CONFIG.modelo_vae}},
        "4": {"class_type": "LoadImage", "inputs": {"image": imagem}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"text": positivo, "clip": ["2", 0]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": negativo, "clip": ["2", 0]}},
        "7": {
            "class_type": "Wan22ImageToVideoLatent",
            "inputs": {
                "vae": ["3", 0],
                "width": largura,
                "height": altura,
                "length": quadros,
                "batch_size": 1,
                "start_image": ["4", 0],
            },
        },
        "8": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": shift}},
        "9": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["8", 0],
                "seed": semente,
                "steps": passos,
                "cfg": cfg,
                "sampler_name": "uni_pc",
                "scheduler": "simple",
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["7", 0],
                "denoise": 1.0,
            },
        },
        "10": {
            "class_type": "VAEDecodeTiled",
            "inputs": {
                "samples": ["9", 0],
                "vae": ["3", 0],
                "tile_size": 512,
                "overlap": 64,
                "temporal_size": 64,
                "temporal_overlap": 8,
            },
        },
        "11": {"class_type": "CreateVideo", "inputs": {"images": ["10", 0], "fps": float(FPS)}},
        "12": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["11", 0],
                "filename_prefix": prefixo,
                "format": "mp4",
                "format.codec": "h264",
            },
        },
    }


# no do grafo -> etapa mostrada na tela
ETAPAS = {
    "1": "Carregando o modelo",
    "2": "Carregando o modelo",
    "3": "Carregando o modelo",
    "4": "Preparando a foto",
    "5": "Lendo o roteiro",
    "6": "Lendo o roteiro",
    "7": "Preparando a foto",
    "8": "Carregando o modelo",
    "9": "Gerando o movimento",
    "10": "Revelando os quadros",
    "11": "Montando o vídeo",
    "12": "Salvando o vídeo",
}
