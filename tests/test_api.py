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
    dados = {"prompt": "a person casts a spell", "formato": "9:16", "qualidade": "rascunho", "duracao": "2", **extra}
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
    assert t["parametros"]["largura"] == 352 and t["parametros"]["altura"] == 640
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
