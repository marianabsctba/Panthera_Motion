"""Testes com FFmpeg de verdade, sobre videos sinteticos."""

import subprocess

import pytest
from PIL import Image

from app import montagem


def _video(caminho, cor="red", quadros=49, w=352, h=640):
    subprocess.run(
        [montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", f"color=c={cor}:s={w}x{h}:r=24", "-frames:v", str(quadros),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", str(caminho)],
        check=True,
    )
    return caminho


def _musica(caminho, segundos=10):
    subprocess.run(
        [montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", f"sine=frequency=440:duration={segundos}", str(caminho)],
        check=True,
    )
    return caminho


def test_ultimo_quadro(tmp_path):
    v = _video(tmp_path / "a.mp4", cor="blue")
    destino = tmp_path / "ultimo.png"
    montagem.ultimo_quadro(v, destino)
    with Image.open(destino) as img:
        assert img.size == (352, 640)
        r, g, b = img.convert("RGB").getpixel((10, 10))
        assert b > 200 and r < 40


def test_juntar_pula_quadro_repetido_e_poe_musica(tmp_path):
    a = _video(tmp_path / "a.mp4", "red")
    b = _video(tmp_path / "b.mp4", "green")
    m = _musica(tmp_path / "m.wav")
    destino = tmp_path / "final.mp4"
    total = montagem.juntar(
        [montagem.Cena(a, 49, False), montagem.Cena(b, 49, True)], 352, 640, destino, musica=m, volume=0.5, fade=1
    )
    assert total == pytest.approx(97 / 24, abs=0.01)
    assert montagem.duracao(destino) == pytest.approx(total, abs=0.15)
    assert montagem.tem_audio(destino)


def test_juntar_sem_musica_e_tamanhos_diferentes(tmp_path):
    a = _video(tmp_path / "a.mp4", "red", w=352, h=640)
    b = _video(tmp_path / "b.mp4", "green", w=640, h=352)
    destino = tmp_path / "final.mp4"
    montagem.juntar([montagem.Cena(a, 49, False), montagem.Cena(b, 49, False)], 352, 640, destino)
    assert not montagem.tem_audio(destino)
    assert montagem.duracao(destino) == pytest.approx(98 / 24, abs=0.15)


def test_juntar_vazio():
    with pytest.raises(montagem.ErroDeVideo):
        montagem.juntar([], 352, 640, None)


@pytest.mark.parametrize("dados,nome,ok", [
    (b"ID3\x04" + b"\x00" * 20, "a.mp3", True),
    (b"RIFF\x00\x00\x00\x00WAVEfmt ", "a.wav", True),
    (b"RIFF\x00\x00\x00\x00AVI ", "a.wav", False),
    (b"\x00\x00\x00\x20ftypM4A ", "a.m4a", True),
    (b"MZ\x90\x00", "a.mp3", False),
    (b"ID3\x04", "a.exe", False),
])
def test_assinatura_de_audio(dados, nome, ok):
    assert montagem.audio_parece_valido(dados, nome) is ok


def _video_com_som(caminho, quadros=49):
    subprocess.run(
        [montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "color=c=blue:s=352x640:r=24", "-f", "lavfi", "-i", "sine=frequency=300:duration=5",
         "-frames:v", str(quadros), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(caminho)],
        check=True,
    )
    return caminho


def test_juntar_mantem_a_fala_da_cena_falada(tmp_path):
    a = _video(tmp_path / "a.mp4", "red")
    b = _video_com_som(tmp_path / "b.mp4")
    m = _musica(tmp_path / "m.wav")
    destino = tmp_path / "final.mp4"
    total = montagem.juntar(
        [montagem.Cena(a, 49, False), montagem.Cena(b, 49, True, audio=True)], 352, 640, destino, musica=m,
    )
    assert montagem.tem_audio(destino)
    assert montagem.duracao(destino) == pytest.approx(total, abs=0.15)


def test_juntar_so_com_cena_falada_e_narracao(tmp_path):
    b = _video_com_som(tmp_path / "b.mp4")
    voz = _musica(tmp_path / "voz.wav", segundos=1)
    destino = tmp_path / "final.mp4"
    total = montagem.juntar([montagem.Cena(b, 49, False, audio=True)], 352, 640, destino, narracao=voz, atraso=0.2)
    assert montagem.tem_audio(destino)
    assert montagem.duracao(destino) == pytest.approx(total, abs=0.15)