"""Preparo do audio da boca sincronizada, com FFmpeg de verdade."""

import subprocess

import pytest

from app import fala, montagem


def _som(caminho, segundos):
    subprocess.run([montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"sine=frequency=220:duration={segundos}", str(caminho)], check=True)
    return caminho


def test_audio_fica_do_tamanho_da_cena(tmp_path):
    s = _som(tmp_path / "f.wav", 1)
    destino = tmp_path / "pronto.wav"
    assert fala.preparar_audio(s, 0.5, 49 / 24, destino) == pytest.approx(1.0, abs=0.05)
    assert montagem.duracao(destino) == pytest.approx(49 / 24, abs=0.03)


def test_fala_que_nao_cabe_na_cena(tmp_path):
    s = _som(tmp_path / "f.wav", 3)
    with pytest.raises(fala.ErroDeFala, match="Encurte"):
        fala.preparar_audio(s, 0.0, 49 / 24, tmp_path / "x.wav")


def test_sem_musetalk_instalado(tmp_path, monkeypatch):
    monkeypatch.setattr(fala, "disponivel", lambda: False)
    with pytest.raises(fala.ErroDeFala, match="install"):
        fala.sincronizar(tmp_path / "a.mp4", tmp_path / "a.wav", tmp_path / "b.mp4", tmp_path / "t")
