"""Testes com o modelo de voz de verdade (pulados se ele nao estiver instalado)."""

import subprocess

import pytest

from app import montagem, voz

precisa_do_modelo = pytest.mark.skipif(not voz.disponivel(), reason="modelo de voz não instalado")


def _video(caminho, segundos=4):
    subprocess.run(
        [montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "color=c=black:s=352x640:r=24", "-frames:v", str(segundos * 24 + 1), "-pix_fmt", "yuv420p", str(caminho)],
        check=True,
    )
    return caminho


@precisa_do_modelo
def test_fala_em_portugues(tmp_path):
    destino = tmp_path / "fala.wav"
    segundos = voz.falar("Olá, eu sou a Panthera.", "pf_dora", 1.0, destino)
    assert 0.8 < segundos < 5
    assert montagem.duracao(destino) == pytest.approx(segundos, abs=0.1)


@precisa_do_modelo
def test_velocidade_muda_a_duracao(tmp_path):
    devagar = voz.falar("Ninguém atravessa este castelo sem a minha permissão.", "pm_alex", 0.7, tmp_path / "a.wav")
    rapido = voz.falar("Ninguém atravessa este castelo sem a minha permissão.", "pm_alex", 1.4, tmp_path / "b.wav")
    assert devagar > rapido * 1.5


def test_voz_invalida(tmp_path):
    with pytest.raises(voz.ErroDeVoz):
        voz.falar("oi", "en_bella", 1.0, tmp_path / "x.wav")
    with pytest.raises(voz.ErroDeVoz):
        voz.falar("   ", "pf_dora", 1.0, tmp_path / "x.wav")


@precisa_do_modelo
def test_juntar_com_narracao_e_musica(tmp_path):
    v = _video(tmp_path / "v.mp4", 4)
    fala = tmp_path / "fala.wav"
    voz.falar("Prepare-se.", "pf_dora", 1.0, fala)
    musica = tmp_path / "m.wav"
    subprocess.run([montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", "sine=frequency=220:duration=8", str(musica)], check=True)
    destino = tmp_path / "final.mp4"
    total = montagem.juntar([montagem.Cena(v, 97, False)], 352, 640, destino, musica=musica,
                            narracao=fala, atraso=0.5)
    assert montagem.tem_audio(destino)
    assert montagem.duracao(destino) == pytest.approx(total, abs=0.15)


@precisa_do_modelo
def test_narracao_maior_que_o_video(tmp_path):
    v = _video(tmp_path / "v.mp4", 1)
    fala = tmp_path / "fala.wav"
    voz.falar("Este texto é bem mais comprido do que um vídeo de um segundo consegue carregar.", "pf_dora", 1.0, fala)
    with pytest.raises(montagem.ErroDeVideo, match="narração"):
        montagem.juntar([montagem.Cena(v, 25, False)], 352, 640, tmp_path / "x.mp4", narracao=fala)
