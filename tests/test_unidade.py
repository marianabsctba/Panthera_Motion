import io

import pytest
from PIL import Image

from app import imagem, presets, workflow
from app.comfy import erro_do_historico, video_da_saida
from app.main import limpar_texto


def _png(w=640, h=480, fmt="PNG"):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 120)).save(b, format=fmt)
    return b.getvalue()


def test_resolucoes_sao_multiplas_de_32():
    for q in presets.RESOLUCOES.values():
        for w, h in q.values():
            assert w % 32 == 0 and h % 32 == 0


def test_duracoes_sao_4k_mais_1():
    for s, quadros in presets.DURACOES.items():
        assert (quadros - 1) % 4 == 0
        assert abs(quadros / presets.FPS - s) < 0.1


def test_workflow_completo():
    g = workflow.montar(imagem="a.png", positivo="p", negativo="n", largura=640, altura=352,
                        quadros=49, passos=20, semente=1, prefixo="x/y")
    assert g["7"]["inputs"]["start_image"] == ["4", 0]
    assert g["9"]["inputs"]["seed"] == 1
    assert g["12"]["inputs"]["format"] == "mp4"
    # toda ligacao aponta para um no que existe
    for no in g.values():
        for v in no["inputs"].values():
            if isinstance(v, list):
                assert v[0] in g


@pytest.mark.parametrize("w,h,q", [(650, 352, 49), (640, 352, 50)])
def test_workflow_recusa_tamanhos_invalidos(w, h, q):
    with pytest.raises(ValueError):
        workflow.montar(imagem="a", positivo="p", negativo="n", largura=w, altura=h,
                        quadros=q, passos=1, semente=0, prefixo="x")


def test_imagem_valida():
    img = imagem.validar(_png(), "foto.png", 10_000_000)
    assert img.size == (640, 480)


def test_imagem_jpeg_valida():
    img = imagem.validar(_png(fmt="JPEG"), "foto.JPG", 10_000_000)
    assert img.format == "JPEG"


@pytest.mark.parametrize("dados,nome,trecho", [
    (b"", "a.png", "vazio"),
    (b"MZ\x90\x00" + b"\x00" * 100, "a.png", "conteúdo"),
    (_png(), "a.exe", "JPG, PNG"),
    (_png(fmt="JPEG"), "a.png", None),  # extensao png com conteudo jpeg passa? nao: formato precisa bater
    (_png(100, 100), "a.png", "pequena"),
    (b"\x89PNG\r\n\x1a\n" + b"lixo" * 50, "a.png", "ler"),
])
def test_imagem_invalida(dados, nome, trecho):
    if trecho is None:
        # o conteudo manda: JPEG com nome .png e aceito porque a assinatura e verificada
        assert imagem.validar(dados, nome, 10_000_000).format == "JPEG"
        return
    with pytest.raises(imagem.ImagemInvalida) as e:
        imagem.validar(dados, nome, 10_000_000)
    assert trecho in str(e.value)


def test_imagem_grande_demais():
    with pytest.raises(imagem.ImagemInvalida):
        imagem.validar(_png(), "a.png", 100)


def test_preparar_recorta_no_formato(tmp_path):
    img = imagem.validar(_png(1000, 1000), "a.png", 10_000_000)
    destino = tmp_path / "x.png"
    imagem.preparar(img, 640, 352, destino)
    with Image.open(destino) as r:
        assert r.size == (640, 352)
        assert not r.info.get("exif")


def test_limpar_texto():
    assert limpar_texto("  oi\x00\x1b[31m  ") == "oi[31m"
    assert len(limpar_texto("a" * 5000)) == 2000
    assert limpar_texto("linha 1\nlinha 2") == "linha 1\nlinha 2"


def test_video_da_saida():
    hist = {"outputs": {"12": {"images": [{"filename": "a_00001_.mp4", "subfolder": "pm", "type": "output"}], "animated": [True]}}}
    assert video_da_saida(hist)["filename"] == "a_00001_.mp4"
    assert video_da_saida({"outputs": {}}) is None


def test_erro_de_memoria_vira_mensagem_clara():
    hist = {"status": {"status_str": "error", "messages": [
        ["execution_error", {"exception_message": "CUDA out of memory. Tried to allocate", "exception_type": "torch.OutOfMemoryError"}]]}}
    assert "Rascunho" in erro_do_historico(hist)
    assert erro_do_historico({"status": {"status_str": "success"}}) is None
