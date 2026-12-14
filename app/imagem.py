"""Validacao e preparo da foto enviada."""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 60_000_000  # protege contra bomba de descompressao

_ASSINATURAS = {
    b"\x89PNG\r\n\x1a\n": "PNG",
    b"\xff\xd8\xff": "JPEG",
}
_FORMATOS_OK = {"PNG", "JPEG", "WEBP"}
_EXTENSOES_OK = {".png", ".jpg", ".jpeg", ".webp"}


class ImagemInvalida(ValueError):
    pass


def _formato_pelo_conteudo(dados: bytes) -> str | None:
    for assinatura, fmt in _ASSINATURAS.items():
        if dados.startswith(assinatura):
            return fmt
    if dados[:4] == b"RIFF" and dados[8:12] == b"WEBP":
        return "WEBP"
    return None


def validar(dados: bytes, nome_original: str, max_bytes: int) -> Image.Image:
    """Confere tamanho, extensao, assinatura e se o Pillow consegue ler de fato."""
    if not dados:
        raise ImagemInvalida("Arquivo vazio.")
    if len(dados) > max_bytes:
        raise ImagemInvalida(f"A foto passa de {max_bytes // (1024 * 1024)} MB.")
    ext = Path(nome_original or "").suffix.lower()
    if ext not in _EXTENSOES_OK:
        raise ImagemInvalida("Use uma foto JPG, PNG ou WEBP.")
    fmt = _formato_pelo_conteudo(dados)
    if fmt is None:
        raise ImagemInvalida("O conteúdo do arquivo não é uma imagem JPG, PNG ou WEBP.")
    try:
        with Image.open(io.BytesIO(dados)) as teste:
            teste.verify()
        img = Image.open(io.BytesIO(dados))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError) as e:
        raise ImagemInvalida("Não consegui ler essa imagem.") from e
    if img.format not in _FORMATOS_OK or img.format != fmt:
        raise ImagemInvalida("O formato da imagem não bate com o conteúdo.")
    if min(img.size) < 256:
        raise ImagemInvalida("A foto é pequena demais (mínimo de 256 px no menor lado).")
    return img


def preparar(img: Image.Image, largura: int, altura: int, destino: Path) -> None:
    """Gira conforme o EXIF, recorta no formato pedido (sem distorcer) e salva PNG sem metadados."""
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    img = ImageOps.fit(img, (largura, altura), method=Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    destino.parent.mkdir(parents=True, exist_ok=True)
    img.save(destino, format="PNG", optimize=False)


def miniatura(origem: Path, destino: Path, lado: int = 320) -> None:
    with Image.open(origem) as img:
        img.thumbnail((lado, lado))
        img.save(destino, format="JPEG", quality=85)
