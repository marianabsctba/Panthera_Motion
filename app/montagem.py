"""Operacoes de video com FFmpeg local: ultimo quadro, juntar cenas, musica.

Os comandos sao sempre listas de argumentos (nunca shell) e todos os caminhos
sao gerados pelo app, nunca vindos do usuario.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg

from .presets import FPS

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
THREADS = "4"
_SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ErroDeVideo(RuntimeError):
    pass


def _rodar(args: list[str], tempo_max: int = 900) -> str:
    try:
        r = subprocess.run(
            [FFMPEG, "-hide_banner", "-nostdin", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=tempo_max, creationflags=_SEM_JANELA,
        )
    except subprocess.TimeoutExpired as e:
        raise ErroDeVideo("O FFmpeg demorou demais.") from e
    if r.returncode != 0:
        ultima = [l for l in r.stderr.strip().splitlines() if l.strip()][-1:] or ["erro desconhecido"]
        raise ErroDeVideo(f"FFmpeg falhou: {ultima[0][:300]}")
    return r.stderr


def ultimo_quadro(video: Path, destino: Path) -> None:
    """Salva o ultimo quadro do video como PNG."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    _rodar(["-y", "-sseof", "-0.5", "-i", str(video), "-update", "1", "-frames:v", "1000",
            "-threads", THREADS, str(destino)])
    if not destino.is_file():
        raise ErroDeVideo("Não consegui tirar o último quadro do vídeo.")


def duracao(arquivo: Path) -> float:
    """Duracao em segundos, lida do proprio FFmpeg."""
    saida = subprocess.run(
        [FFMPEG, "-hide_banner", "-nostdin", "-i", str(arquivo)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=_SEM_JANELA,
    ).stderr
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", saida)
    if not m:
        raise ErroDeVideo("Não consegui ler a duração do arquivo.")
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def tem_audio(arquivo: Path) -> bool:
    saida = subprocess.run(
        [FFMPEG, "-hide_banner", "-nostdin", "-i", str(arquivo)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, creationflags=_SEM_JANELA,
    ).stderr
    return bool(re.search(r"Stream #\d+:\d+.*: Audio:", saida))


@dataclass
class Cena:
    video: Path
    quadros: int
    pular_primeiro: bool  # a cena continua a anterior: o 1o quadro repete o ultimo dela
    audio: bool = False  # cena falada: o audio dela entra no video montado


def juntar(cenas: list[Cena], largura: int, altura: int, destino: Path,
           musica: Path | None = None, volume: float = 0.8, fade: float = 2.0,
           narracao: Path | None = None, atraso: float = 0.5, volume_narracao: float = 1.0) -> float:
    """Junta as cenas num MP4 so, com musica e narracao opcionais. Devolve a duracao em segundos.

    A fala das cenas faladas entra junto. Com musica e voz (narracao ou cena
    falada), a musica abaixa sozinha enquanto a voz fala (sidechain).
    """
    if not cenas:
        raise ErroDeVideo("Escolha pelo menos uma cena.")
    args: list[str] = ["-y"]
    for c in cenas:
        args += ["-i", str(c.video)]
    filtros = []
    total_quadros = 0
    for i, c in enumerate(cenas):
        inicio = 1 if c.pular_primeiro else 0
        total_quadros += max(c.quadros - inicio, 1)
        filtros.append(
            f"[{i}:v]trim=start_frame={inicio},setpts=PTS-STARTPTS,fps={FPS},"
            f"scale={largura}:{altura}:force_original_aspect_ratio=decrease,"
            f"pad={largura}:{altura}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=yuv420p[v{i}]"
        )
    filtros.append("".join(f"[v{i}]" for i in range(len(cenas))) + f"concat=n={len(cenas)}:v=1:a=0[v]")
    total = total_quadros / FPS
    vozes: list[str] = []
    if any(c.audio for c in cenas):
        # cada cena vira um trecho de audio do tamanho exato dela (silencio se nao fala)
        for i, c in enumerate(cenas):
            inicio = 1 if c.pular_primeiro else 0
            d = max(c.quadros - inicio, 1) / FPS
            if c.audio:
                filtros.append(f"[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                               f"atrim=start={inicio / FPS:.4f},asetpts=PTS-STARTPTS,apad,atrim=0:{d:.4f}[a{i}]")
            else:
                filtros.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{d:.4f}[a{i}]")
        filtros.append("".join(f"[a{i}]" for i in range(len(cenas))) + f"concat=n={len(cenas)}:v=0:a=1[falas]")
        vozes.append("[falas]")

    mapa = ["-map", "[v]"]
    proxima = len(cenas)
    rotulo_musica = rotulo_voz = None
    if musica is not None:
        args += ["-i", str(musica)]
        fade = max(0.0, min(fade, total / 2))
        volume = max(0.0, min(volume, 2.0))
        filtro_audio = (f"[{proxima}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                        f"atrim=0:{total:.3f},asetpts=PTS-STARTPTS,volume={volume:.2f}")
        if fade > 0:
            filtro_audio += f",afade=t=out:st={total - fade:.3f}:d={fade:.3f}"
        filtros.append(filtro_audio + "[mus]")
        rotulo_musica = "[mus]"
        proxima += 1
    if narracao is not None:
        atraso = max(0.0, min(atraso, 10.0))
        fala = duracao(narracao)
        if atraso + fala > total + 0.25:
            raise ErroDeVideo(
                f"A narração tem {fala:.1f} s e começa em {atraso:.1f} s, mas o vídeo tem {total:.1f} s. "
                "Encurte o texto, aumente a velocidade da voz ou junte mais cenas."
            )
        args += ["-i", str(narracao)]
        ms = int(atraso * 1000)
        filtros.append(
            f"[{proxima}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={ms}|{ms},"
            f"volume={max(0.0, min(volume_narracao, 2.0)):.2f},apad,atrim=0:{total:.3f}[narr]"
        )
        vozes.append("[narr]")
    if len(vozes) > 1:
        filtros.append("".join(vozes) + f"amix=inputs={len(vozes)}:duration=first:normalize=0[voz]")
        rotulo_voz = "[voz]"
    elif vozes:
        filtros.append(f"{vozes[0]}anull[voz]")
        rotulo_voz = "[voz]"
    if rotulo_musica and rotulo_voz:
        filtros.append("[voz]asplit=2[voz1][voz2]")
        filtros.append("[mus][voz1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[musb]")
        filtros.append("[musb][voz2]amix=inputs=2:duration=first:normalize=0[a]")
    elif rotulo_musica or rotulo_voz:
        filtros.append(f"{rotulo_musica or rotulo_voz}anull[a]")
    if rotulo_musica or rotulo_voz:
        mapa += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]

    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_name(destino.stem + ".parcial.mp4")
    try:
        _rodar([*args, "-filter_complex", ";".join(filtros), *mapa,
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-movflags", "+faststart", "-threads", THREADS, "-filter_complex_threads", THREADS,
                "-t", f"{total:.3f}", str(tmp)])
        tmp.replace(destino)
    finally:
        tmp.unlink(missing_ok=True)
    return round(total, 2)


_ASSINATURAS_AUDIO = (
    (b"ID3", 0), (b"\xff\xfb", 0), (b"\xff\xf3", 0), (b"\xff\xf2", 0),  # mp3
    (b"RIFF", 0),  # wav (confere WAVE abaixo)
    (b"OggS", 0),  # ogg/opus
    (b"fLaC", 0),  # flac
    (b"ftyp", 4),  # m4a/aac
)


def audio_parece_valido(dados: bytes, nome: str) -> bool:
    ext = Path(nome or "").suffix.lower()
    if ext not in {".mp3", ".wav", ".ogg", ".opus", ".flac", ".m4a", ".aac"}:
        return False
    for assinatura, pos in _ASSINATURAS_AUDIO:
        if dados[pos:pos + len(assinatura)] == assinatura:
            if assinatura == b"RIFF" and dados[8:12] != b"WAVE":
                return False
            return True
    return False
