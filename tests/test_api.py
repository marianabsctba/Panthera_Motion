"""Testes da API com um motor falso (so aqui, nunca no app)."""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import main


class MotorFalso:
    def __init__(self):
        self.grafos = []
        self.cancelados = []

    async def enviar_imagem(self, arquivo, nome):
        assert arquivo.exists()
        return f"panthera_motion/{nome}"

    async def enfileirar(self, grafo):
        self.grafos.append(grafo)
        return f"pid-{len(self.grafos)}"

    async def cancelar(self, pid):
        self.cancelados.append(pid)

    async def estado(self):
        return {"devices": [{"name": "cuda:0 Teste", "vram_total": 6 * 2**30, "vram_free": 5 * 2**30}], "system": {"ram_free": 2**34}}

    async def modelos_ok(self, *a):
        return {"modelo": True, "texto": True, "vae": True}

    async def fila(self):
        return set(), set()

    async def eventos(self):
        if False:
            yield {}

    async def fechar(self):
        pass


@pytest.fixture()
def cliente(monkeypatch):
    falso = MotorFalso()
    monkeypatch.setattr(main, "comfy", falso)
    monkeypatch.setattr(main.gerenciador, "comfy", falso)
    monkeypatch.setattr(main.gerenciador, "iniciar", lambda: None)
    with TestClient(main.app) as c:
        c.motor = falso
        yield c


def _foto(w=800, h=600):
    b = io.BytesIO()
    Image.new("RGB", (w, h), (10, 10, 10)).save(b, format="JPEG")
    return ("foto.jpg", b.getvalue(), "image/jpeg")


def _gerar(c, **extra):
    dados = {"prompt": "a person casts a spell", "formato": "9:16", "qualidade": "rapida", "duracao": "2", **extra}
    return c.post("/api/gerar", files={"foto": _foto()}, data=dados)


def test_pagina_e_cabecalhos(cliente):
    r = cliente.get("/")
    assert r.status_code == 200
    assert "Panthera Motion" in r.text
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_gerar_cria_trabalho_e_manda_grafo(cliente):
    r = _gerar(cliente, semente="42")
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["estado"] == "fila"
    assert t["parametros"]["largura"] == 544 and t["parametros"]["altura"] == 960
    g = cliente.motor.grafos[-1]
    assert g["9"]["inputs"]["seed"] == 42
    assert g["7"]["inputs"]["length"] == 49
    assert g["4"]["inputs"]["image"].endswith(".png")
    assert cliente.get(f"/api/trabalhos/{t['id']}/foto").status_code == 200


def test_cancelar_e_apagar(cliente):
    t = _gerar(cliente).json()
    r = cliente.delete(f"/api/trabalhos/{t['id']}")
    assert r.status_code == 409
    r = cliente.post(f"/api/trabalhos/{t['id']}/cancelar")
    assert r.json()["estado"] == "cancelado"
    assert cliente.motor.cancelados
    assert cliente.delete(f"/api/trabalhos/{t['id']}").status_code == 200
    assert cliente.get(f"/api/trabalhos/{t['id']}").status_code == 404


def test_repetir_usa_a_mesma_foto(cliente):
    t = _gerar(cliente, semente="7").json()
    cliente.post(f"/api/trabalhos/{t['id']}/cancelar")
    r = cliente.post(f"/api/trabalhos/{t['id']}/repetir", json={"mesma_semente": True})
    assert r.status_code == 200
    assert r.json()["parametros"]["semente"] == 7
    assert r.json()["id"] != t["id"]


@pytest.mark.parametrize("campo,valor", [("formato", "4:3"), ("qualidade", "ultra"), ("duracao", "9"), ("semente", "-1"), ("prompt", "   ")])
def test_parametros_invalidos(cliente, campo, valor):
    assert _gerar(cliente, **{campo: valor}).status_code == 422


def test_upload_que_nao_e_imagem(cliente):
    r = cliente.post("/api/gerar", files={"foto": ("foto.png", b"<script>alert(1)</script>", "image/png")},
                     data={"prompt": "x"})
    assert r.status_code == 422


def test_host_estranho_bloqueado(cliente):
    r = cliente.get("/api/trabalhos", headers={"host": "atacante.com"})
    assert r.status_code == 403


def test_origem_estranha_bloqueada(cliente):
    r = cliente.post("/api/gerar", headers={"origin": "https://atacante.com"}, files={"foto": _foto()}, data={"prompt": "x"})
    assert r.status_code == 403


@pytest.mark.parametrize("id_", ["..%2F..%2Fwindows", "abc", "0" * 31 + "g"])
def test_ids_invalidos(cliente, id_):
    assert cliente.get(f"/api/trabalhos/{id_}/video").status_code == 404


def test_estado_mostra_gpu(cliente):
    s = cliente.get("/api/estado").json()
    assert s["motor_online"] and s["modelos"]["modelo"]


def _pronto(cliente, cor="red"):
    import subprocess
    from app import montagem
    t = _gerar(cliente).json()
    destino = main.CONFIG.pasta_videos / f"{t['id']}.mp4"
    subprocess.run([montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"color=c={cor}:s=352x640:r=24", "-frames:v", "49", "-pix_fmt", "yuv420p", str(destino)], check=True)
    main.banco.atualizar(t["id"], estado="pronto", video=destino.name)
    return t


def test_continuar_cena_usa_o_ultimo_quadro(cliente):
    t = _pronto(cliente)
    r = cliente.post(f"/api/trabalhos/{t['id']}/continuar", data={"prompt": "she casts the spell", "camera": "aproxima"})
    assert r.status_code == 200, r.text
    novo = r.json()
    assert novo["pai"] == t["id"] and novo["cena"] == 2
    assert novo["parametros"]["formato"] == "9:16"
    assert cliente.get(f"/api/trabalhos/{novo['id']}/sequencia").json() == [t["id"], novo["id"]]
    assert "push-in" in cliente.motor.grafos[-1]["5"]["inputs"]["text"]


def test_continuar_exige_cena_pronta(cliente):
    t = _gerar(cliente).json()
    assert cliente.post(f"/api/trabalhos/{t['id']}/continuar", data={"prompt": "x"}).status_code == 409


def test_juntar_cenas_com_musica(cliente):
    import time
    import subprocess
    from app import montagem
    a = _pronto(cliente, "red")
    b = _pronto(cliente, "green")
    musica = main.CONFIG.dados / "teste.wav"
    subprocess.run([montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=6", str(musica)], check=True)
    r = cliente.post("/api/montagens", data={"cenas": f"{a['id']},{b['id']}", "volume": "0.5"},
                     files={"musica": ("trilha.wav", musica.read_bytes(), "audio/wav")})
    assert r.status_code == 200, r.text
    m = r.json()
    for _ in range(100):
        m = next(x for x in cliente.get("/api/montagens").json() if x["id"] == m["id"])
        if m["estado"] != "montando":
            break
        time.sleep(0.2)
    assert m["estado"] == "pronto", m
    assert m["duracao"] == pytest.approx(98 / 24, abs=0.01)
    v = cliente.get(m["video"])
    assert v.status_code == 200 and v.headers["content-type"] == "video/mp4"
    assert cliente.delete(f"/api/montagens/{m['id']}").status_code == 200


def test_juntar_recusa_musica_falsa(cliente):
    a = _pronto(cliente)
    r = cliente.post("/api/montagens", data={"cenas": a["id"]},
                     files={"musica": ("trilha.mp3", b"MZ\x90\x00 nao sou musica", "audio/mpeg")})
    assert r.status_code == 422


def test_juntar_recusa_cena_que_nao_esta_pronta(cliente):
    t = _gerar(cliente).json()
    assert cliente.post("/api/montagens", data={"cenas": t["id"]}).status_code == 409

# ---------------------------------------------------------------- fazer falar

def _esperar(cliente, id_, limite=60):
    import time
    fim = time.time() + limite
    while time.time() < fim:
        t = cliente.get(f"/api/trabalhos/{id_}").json()
        if t["estado"] in ("pronto", "erro"):
            return t
        time.sleep(0.3)
    raise AssertionError("a fala não terminou")


@pytest.fixture()
def boca_falsa(monkeypatch):
    """Troca so o MuseTalk: copia o video e poe o audio, com FFmpeg de verdade."""
    import subprocess
    from app import montagem
    chamadas = []

    def sincronizar(video, audio, destino, pasta_temp):
        chamadas.append((video, montagem.duracao(audio)))
        subprocess.run([montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-i", str(audio),
                        "-c:v", "copy", "-c:a", "aac", "-shortest", str(destino)], check=True)

    monkeypatch.setattr(main.fala, "disponivel", lambda: True)
    monkeypatch.setattr(main.fala, "sincronizar", sincronizar)
    return chamadas


@pytest.mark.skipif(not main.voz.disponivel(), reason="modelo de voz não instalado")
def test_fazer_falar_cria_versao_falada(cliente, boca_falsa):
    from app import montagem
    t = _pronto(cliente)
    r = cliente.post(f"/api/trabalhos/{t['id']}/falar", data={"texto": "Oi.", "voz_id": "pf_dora", "atraso": "0.2"})
    assert r.status_code == 200, r.text
    novo = _esperar(cliente, r.json()["id"])
    assert novo["estado"] == "pronto", novo["erro"]
    assert novo["fala"] == {"texto": "Oi.", "voz": "pf_dora"}
    assert novo["pai"] == t["pai"] and novo["cena"] == t["cena"]
    video, segundos = boca_falsa[0]
    assert video.name == f"{t['id']}.mp4"
    # o audio vai do tamanho exato da cena, com silencio depois da fala
    assert segundos == pytest.approx(49 / 24, abs=0.05)
    assert not (main.CONFIG.dados / "temp" / novo["id"]).exists()
    arq = main.CONFIG.pasta_videos / f"{novo['id']}.mp4"
    assert montagem.tem_audio(arq)
    # a versao falada nao pode ser refeita pelo motor nem falar de novo
    assert cliente.post(f"/api/trabalhos/{novo['id']}/repetir").status_code == 409
    assert cliente.post(f"/api/trabalhos/{novo['id']}/falar", data={"texto": "x"}).status_code == 409


@pytest.mark.skipif(not main.voz.disponivel(), reason="modelo de voz não instalado")
def test_fala_maior_que_a_cena_vira_erro_claro(cliente, boca_falsa):
    t = _pronto(cliente)
    texto = "Esta fala é longa demais para caber numa cena de dois segundos, então precisa dar erro."
    r = cliente.post(f"/api/trabalhos/{t['id']}/falar", data={"texto": texto, "voz_id": "pf_dora"})
    novo = _esperar(cliente, r.json()["id"])
    assert novo["estado"] == "erro"
    assert "Encurte o texto" in novo["erro"]
    assert not boca_falsa


def test_falar_exige_boca_instalada_e_texto(cliente, monkeypatch):
    t = _pronto(cliente)
    monkeypatch.setattr(main.fala, "disponivel", lambda: False)
    assert cliente.post(f"/api/trabalhos/{t['id']}/falar", data={"texto": "Oi."}).status_code == 503
    monkeypatch.setattr(main.fala, "disponivel", lambda: True)
    monkeypatch.setattr(main.voz, "disponivel", lambda: True)
    assert cliente.post(f"/api/trabalhos/{t['id']}/falar", data={"texto": "  "}).status_code == 422
    assert cliente.post(f"/api/trabalhos/{t['id']}/falar", data={"texto": "Oi.", "voz_id": "x"}).status_code == 422
    pendente = _gerar(cliente).json()
    assert cliente.post(f"/api/trabalhos/{pendente['id']}/falar", data={"texto": "Oi."}).status_code == 409

@pytest.mark.skipif(not main.voz.disponivel(), reason="modelo de voz não instalado")
def test_juntar_versoes_faladas_emenda_sem_repetir_quadro(cliente, boca_falsa, monkeypatch):
    t1 = _pronto(cliente)
    t2 = cliente.post(f"/api/trabalhos/{t1['id']}/continuar", data={"prompt": "she casts the spell"}).json()
    import subprocess
    from app import montagem
    destino = main.CONFIG.pasta_videos / f"{t2['id']}.mp4"
    subprocess.run([montagem.FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", "color=c=green:s=352x640:r=24", "-frames:v", "49", "-pix_fmt", "yuv420p", str(destino)], check=True)
    main.banco.atualizar(t2["id"], estado="pronto", video=destino.name)
    f1 = _esperar(cliente, cliente.post(f"/api/trabalhos/{t1['id']}/falar", data={"texto": "Oi.", "voz_id": "pf_dora"}).json()["id"])
    f2 = _esperar(cliente, cliente.post(f"/api/trabalhos/{t2['id']}/falar", data={"texto": "Já.", "voz_id": "pf_dora"}).json()["id"])
    assert f1["estado"] == f2["estado"] == "pronto"
    capturado = {}

    def juntar_falso(cenas, *a, **k):
        capturado["cenas"] = cenas
        return 4.0

    monkeypatch.setattr(main.montagem, "juntar", juntar_falso)
    r = cliente.post("/api/montagens", data={"cenas": f"{f1['id']},{f2['id']}"})
    assert r.status_code == 200, r.text
    _esperar_montagem = lambda: [m for m in cliente.get("/api/montagens").json() if m["id"] == r.json()["id"]][0]
    import time
    for _ in range(50):
        if _esperar_montagem()["estado"] != "montando":
            break
        time.sleep(0.1)
    c1, c2 = capturado["cenas"]
    assert (c1.pular_primeiro, c1.audio) == (False, True)
    assert (c2.pular_primeiro, c2.audio) == (True, True)