"""Servidor local do Panthera Motion."""

from __future__ import annotations

import asyncio
import logging
import random
import re
import shutil
import time
import unicodedata
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, fala, imagem, montagem, presets, voz, workflow
from .comfy import Comfy, ComfyErro, ComfyIndisponivel, erro_do_historico, video_da_saida
from .config import CONFIG, RAIZ
from .db import ESTADOS_FINAIS, Banco

log = logging.getLogger("panthera_motion")

_ID = re.compile(r"^[0-9a-f]{32}$")
MAX_PROMPT = 2000


def limpar_texto(texto: str, limite: int = MAX_PROMPT) -> str:
    """Remove caracteres de controle e corta no limite."""
    texto = unicodedata.normalize("NFC", texto or "")
    texto = "".join(c for c in texto if c in "\n\t" or unicodedata.category(c)[0] != "C")
    return texto.strip()[:limite]


def tamanho_pasta(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0


class Gerenciador:
    """Acompanha os trabalhos no ComfyUI, mesmo com o navegador fechado."""

    def __init__(self, banco: Banco, comfy: Comfy):
        self.banco = banco
        self.comfy = comfy
        self._tarefas: list[asyncio.Task] = []
        self.comfy_online = False

    def iniciar(self) -> None:
        self._tarefas = [
            asyncio.create_task(self._laco_monitor()),
            asyncio.create_task(self._laco_eventos()),
        ]

    async def parar(self) -> None:
        for t in self._tarefas:
            t.cancel()
        await asyncio.gather(*self._tarefas, return_exceptions=True)

    async def _laco_monitor(self) -> None:
        espera = 2.0
        while True:
            try:
                await self.verificar_pendentes()
                self.comfy_online = True
                espera = 2.0
            except ComfyIndisponivel:
                self.comfy_online = False
                espera = min(espera * 2, 30.0)  # backoff enquanto o motor esta fora
            except Exception:  # noqa: BLE001
                log.exception("falha no monitor")
            await asyncio.sleep(espera)

    async def _laco_eventos(self) -> None:
        espera = 2.0
        while True:
            try:
                async for ev in self.comfy.eventos():
                    espera = 2.0
                    self._tratar_evento(ev)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(espera)
            espera = min(espera * 2, 30.0)

    def _tratar_evento(self, ev: dict) -> None:
        tipo, dados = ev.get("type"), ev.get("data") or {}
        pid = dados.get("prompt_id")
        if not pid:
            return
        t = self.banco.por_prompt(pid)
        if not t or t["estado"] in ESTADOS_FINAIS:
            return
        if tipo == "execution_start":
            self.banco.atualizar(t["id"], estado="gerando", etapa="Carregando o modelo", inicio_geracao=time.time())
        elif tipo == "executing" and dados.get("node"):
            etapa = workflow.ETAPAS.get(str(dados["node"]))
            if etapa:
                campos = {"estado": "gerando", "etapa": etapa}
                if str(dados["node"]) != "9":
                    campos["progresso"] = None
                if not t.get("inicio_geracao"):
                    campos["inicio_geracao"] = time.time()
                self.banco.atualizar(t["id"], **campos)
        elif tipo == "progress" and str(dados.get("node")) == "9":
            mx = dados.get("max") or 0
            if mx:
                self.banco.atualizar(t["id"], progresso=round(dados.get("value", 0) / mx, 4))

    async def verificar_pendentes(self) -> None:
        pendentes = [t for t in self.banco.pendentes() if t.get("prompt_id")]
        if not pendentes:
            await self.comfy.estado()  # so para saber se o motor esta de pe
            return
        rodando, aguardando = await self.comfy.fila()
        for t in pendentes:
            await self._verificar(t, rodando, aguardando)

    async def _verificar(self, t: dict, rodando: set[str], aguardando: set[str]) -> None:
        pid = t["prompt_id"]
        if pid in aguardando:
            if t["estado"] != "fila":
                self.banco.atualizar(t["id"], estado="fila", etapa="Na fila")
            return
        if pid in rodando:
            if t["estado"] == "fila":
                self.banco.atualizar(t["id"], estado="gerando", inicio_geracao=t.get("inicio_geracao") or time.time())
            return
        hist = await self.comfy.historico(pid)
        if hist is None:
            self.banco.atualizar(
                t["id"], estado="erro", etapa=None,
                erro="O motor foi reiniciado e perdeu esta geração. Use “Gerar de novo”.",
            )
            return
        erro = erro_do_historico(hist)
        if erro:
            estado = "cancelado" if t["estado"] == "cancelado" or "interrompida" in erro else "erro"
            self.banco.atualizar(t["id"], estado=estado, etapa=None, erro=erro, fim_geracao=time.time())
            return
        arquivo = video_da_saida(hist)
        if not arquivo:
            self.banco.atualizar(t["id"], estado="erro", etapa=None, erro="O motor terminou sem gerar vídeo.")
            return
        self.banco.atualizar(t["id"], estado="baixando", etapa="Copiando o vídeo")
        destino = CONFIG.pasta_videos / f"{t['id']}.mp4"
        CONFIG.pasta_videos.mkdir(parents=True, exist_ok=True)
        await self.comfy.baixar(arquivo, destino)
        self.banco.atualizar(
            t["id"], estado="pronto", etapa=None, progresso=1.0, video=destino.name,
            fim_geracao=t.get("fim_geracao") or time.time(),
        )

    async def enviar(self, id_: str, foto: Path, p: dict) -> None:
        """Manda a foto e o grafo ao ComfyUI. Erros viram estado do trabalho."""
        try:
            nome_remoto = await self.comfy.enviar_imagem(foto, f"{id_}.png")
            largura, altura = p["largura"], p["altura"]
            grafo = workflow.montar(
                imagem=nome_remoto,
                positivo=p["prompt_final"],
                negativo=p["negativo"],
                largura=largura,
                altura=altura,
                quadros=p["quadros"],
                passos=p["passos"],
                semente=p["semente"],
                prefixo=f"panthera_motion/{id_}",
            )
            pid = await self.comfy.enfileirar(grafo)
            self.banco.atualizar(id_, prompt_id=pid, estado="fila", etapa="Na fila")
        except (ComfyIndisponivel, ComfyErro) as e:
            self.banco.atualizar(id_, estado="erro", etapa=None, erro=str(e))


banco = Banco(CONFIG.banco)
comfy = Comfy(CONFIG.comfy_url)
gerenciador = Gerenciador(banco, comfy)


@asynccontextmanager
async def ciclo(app: FastAPI):
    CONFIG.pasta_entradas.mkdir(parents=True, exist_ok=True)
    CONFIG.pasta_videos.mkdir(parents=True, exist_ok=True)
    # trabalhos que nunca chegaram ao motor (app fechado no meio) viram erro
    for t in banco.pendentes():
        if not t.get("prompt_id"):
            erro = ("O app foi fechado enquanto fazia a fala. Faça falar de novo." if t["parametros"].get("fala")
                    else "O app foi fechado antes de enviar ao motor.")
            banco.atualizar(t["id"], estado="erro", etapa=None, erro=erro)
    for m in banco.listar_montagens(500):
        if m["estado"] == "montando":
            banco.atualizar_montagem(m["id"], "erro", erro="O app foi fechado enquanto juntava. Junte de novo.")
    gerenciador.iniciar()
    yield
    await gerenciador.parar()
    await comfy.fechar()


app = FastAPI(title="Panthera Motion", version=__version__, lifespan=ciclo, docs_url=None, redoc_url=None, openapi_url=None)

_HOSTS_OK = {f"127.0.0.1:{CONFIG.porta}", f"localhost:{CONFIG.porta}", "testserver"}
_CSP = (
    "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; "
    "style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)


@app.middleware("http")
async def protecoes(request: Request, chamar):
    # Bloqueia DNS rebinding: so aceita o proprio endereco local.
    if request.headers.get("host", "") not in _HOSTS_OK:
        return JSONResponse({"detail": "Host não permitido."}, status_code=403)
    # Bloqueia pedidos de outros sites (CSRF) em metodos que mudam estado.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origem = request.headers.get("origin")
        if origem and origem.split("://", 1)[-1] not in _HOSTS_OK:
            return JSONResponse({"detail": "Origem não permitida."}, status_code=403)
    resp: Response = await chamar(request)
    resp.headers["Content-Security-Policy"] = _CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


def _trabalho_ou_404(id_: str) -> dict:
    if not _ID.match(id_):
        raise HTTPException(404, "Geração não encontrada.")
    t = banco.obter(id_)
    if not t:
        raise HTTPException(404, "Geração não encontrada.")
    return t


def _sequencia(id_: str) -> list[str]:
    """Ids da primeira cena ate esta, seguindo o encadeamento."""
    ids: list[str] = []
    atual = banco.obter(id_)
    while atual and atual["id"] not in ids and len(ids) < 100:
        ids.append(atual["id"])
        atual = banco.obter(atual["pai"]) if atual.get("pai") else None
    return ids[::-1]


def _publico(t: dict) -> dict:
    p = t["parametros"]
    agora = time.time()
    fim = t.get("fim_geracao") or (agora if t["estado"] not in ESTADOS_FINAIS else None)
    duracao = round(fim - t["inicio_geracao"]) if t.get("inicio_geracao") and fim else None
    return {
        "id": t["id"],
        "pai": t.get("pai"),
        "cena": len(_sequencia(t["id"])),
        "criado": t["criado"],
        "estado": t["estado"],
        "etapa": t.get("etapa"),
        "progresso": t.get("progresso"),
        "erro": t.get("erro"),
        "tempo_geracao": duracao,
        "video": f"/api/trabalhos/{t['id']}/video" if t.get("video") else None,
        "foto": f"/api/trabalhos/{t['id']}/foto",
        "fala": {k: p["fala"][k] for k in ("texto", "voz") if k in p["fala"]} if p.get("fala") else None,
        "parametros": {k: p[k] for k in ("prompt", "negativo", "formato", "qualidade", "duracao", "semente", "largura", "altura", "passos", "tema", "camera", "estilo") if k in p},
    }


@app.get("/api/estado")
async def estado():
    info: dict = {"versao": __version__, "motor_online": False, "local": True}
    try:
        st = await comfy.estado()
        dev = (st.get("devices") or [{}])[0]
        info.update(
            motor_online=True,
            gpu=dev.get("name"),
            vram_total_gb=round((dev.get("vram_total") or 0) / 2**30, 1),
            vram_livre_gb=round((dev.get("vram_free") or 0) / 2**30, 1),
            ram_livre_gb=round((st.get("system", {}).get("ram_free") or 0) / 2**30, 1),
            modelos=await comfy.modelos_ok(CONFIG.modelo_unet, CONFIG.modelo_texto, CONFIG.modelo_vae),
        )
    except ComfyIndisponivel:
        pass
    usado = tamanho_pasta(CONFIG.dados)
    info["armazenamento"] = {"usado_gb": round(usado / 2**30, 2), "limite_gb": CONFIG.max_armazenamento_gb}
    info["fila"] = sum(1 for t in banco.pendentes())
    return info


@app.get("/api/catalogo")
async def catalogo():
    return presets.catalogo()


def _montar_parametros(prompt: str, negativo: str, formato: str, qualidade: str, duracao: int,
                       semente: str, tema: str, camera: str, estilo: str) -> dict:
    if formato not in presets.RESOLUCOES["rapida"]:
        raise HTTPException(422, "Formato inválido.")
    if qualidade not in presets.QUALIDADES:
        raise HTTPException(422, "Qualidade inválida.")
    if duracao not in presets.DURACOES:
        raise HTTPException(422, "Duração inválida.")
    prompt = limpar_texto(prompt)
    if not prompt:
        raise HTTPException(422, "Escreva o que deve acontecer no vídeo.")
    negativo = limpar_texto(negativo) or presets.NEGATIVO_PADRAO
    semente = (semente or "").strip()
    if semente:
        if not semente.isdigit() or int(semente) >= 2**63:
            raise HTTPException(422, "A semente precisa ser um número inteiro positivo.")
        valor_semente = int(semente)
    else:
        valor_semente = random.randrange(0, 2**48)
    largura, altura = presets.resolucao(qualidade, formato)

    def _parte(lista, chave):
        return next((i for i in lista if i["id"] == chave), None)

    extras = [x["prompt"] for x in (_parte(presets.CAMERAS, camera), _parte(presets.ESTILOS, estilo)) if x]
    prompt_final = ", ".join([prompt, *extras])
    return {
        "prompt": prompt,
        "prompt_final": prompt_final,
        "negativo": negativo,
        "formato": formato,
        "qualidade": qualidade,
        "duracao": duracao,
        "quadros": presets.DURACOES[duracao],
        "passos": presets.QUALIDADES[qualidade]["passos"],
        "semente": valor_semente,
        "largura": largura,
        "altura": altura,
        "tema": tema[:40],
        "camera": camera[:40],
        "estilo": estilo[:40],
    }


def _checar_espaco() -> None:
    if tamanho_pasta(CONFIG.dados) > CONFIG.max_armazenamento_gb * 2**30:
        raise HTTPException(507, "O limite de armazenamento foi atingido. Apague vídeos antigos.")


@app.post("/api/gerar")
async def gerar(
    foto: UploadFile = File(...),
    prompt: str = Form(...),
    negativo: str = Form(""),
    formato: str = Form("16:9"),
    qualidade: str = Form("rapida"),
    duracao: int = Form(2),
    semente: str = Form(""),
    tema: str = Form(""),
    camera: str = Form(""),
    estilo: str = Form(""),
):
    _checar_espaco()
    p = _montar_parametros(prompt, negativo, formato, qualidade, duracao, semente, tema, camera, estilo)

    max_bytes = CONFIG.max_upload_mb * 1024 * 1024
    dados = await foto.read(max_bytes + 1)
    try:
        img = imagem.validar(dados, foto.filename or "", max_bytes)
    except imagem.ImagemInvalida as e:
        raise HTTPException(422, str(e)) from e

    id_ = uuid.uuid4().hex
    destino = CONFIG.pasta_entradas / f"{id_}.png"
    await asyncio.to_thread(imagem.preparar, img, p["largura"], p["altura"], destino)
    banco.criar(id_, p)
    await gerenciador.enviar(id_, destino, p)
    return _publico(banco.obter(id_))


@app.post("/api/trabalhos/{id_}/repetir")
async def repetir(id_: str, request: Request):
    t = _trabalho_ou_404(id_)
    _checar_espaco()
    corpo = {}
    if request.headers.get("content-type", "").startswith("application/json"):
        corpo = await request.json()
    if t["parametros"].get("fala"):
        raise HTTPException(409, "Este vídeo é uma fala. Para refazer, use “Fazer falar” no vídeo original.")
    origem = CONFIG.pasta_entradas / f"{t['id']}.png"
    if not origem.exists():
        raise HTTPException(410, "A foto original desta geração não existe mais.")
    p = dict(t["parametros"])
    if not corpo.get("mesma_semente"):
        p["semente"] = random.randrange(0, 2**48)
    novo = uuid.uuid4().hex
    destino = CONFIG.pasta_entradas / f"{novo}.png"
    await asyncio.to_thread(shutil.copyfile, origem, destino)
    banco.criar(novo, p)
    await gerenciador.enviar(novo, destino, p)
    return _publico(banco.obter(novo))


@app.get("/api/trabalhos")
async def listar():
    return [_publico(t) for t in banco.listar()]


@app.get("/api/trabalhos/{id_}")
async def obter(id_: str):
    return _publico(_trabalho_ou_404(id_))


@app.post("/api/trabalhos/{id_}/cancelar")
async def cancelar(id_: str):
    t = _trabalho_ou_404(id_)
    if t["estado"] in ESTADOS_FINAIS:
        return _publico(t)
    if t.get("prompt_id"):
        try:
            await comfy.cancelar(t["prompt_id"])
        except ComfyIndisponivel:
            pass
    banco.atualizar(id_, estado="cancelado", etapa=None, erro="Cancelado por você.", fim_geracao=time.time())
    return _publico(banco.obter(id_))


@app.delete("/api/trabalhos/{id_}")
async def apagar(id_: str):
    t = _trabalho_ou_404(id_)
    if t["estado"] not in ESTADOS_FINAIS:
        raise HTTPException(409, "Cancele a geração antes de apagar.")
    for arq in (CONFIG.pasta_entradas / f"{id_}.png", CONFIG.pasta_entradas / f"{id_}.jpg", CONFIG.pasta_videos / f"{id_}.mp4"):
        arq.unlink(missing_ok=True)
    banco.apagar(id_)
    return {"ok": True}


@app.get("/api/trabalhos/{id_}/video")
async def video(id_: str, baixar: int = 0):
    t = _trabalho_ou_404(id_)
    arq = CONFIG.pasta_videos / f"{t['id']}.mp4"
    if not t.get("video") or not arq.is_file():
        raise HTTPException(404, "Vídeo ainda não está pronto.")
    nome = f"panthera_motion_{t['id'][:8]}.mp4"
    return FileResponse(arq, media_type="video/mp4", filename=nome if baixar else None,
                        content_disposition_type="attachment" if baixar else "inline")


@app.get("/api/trabalhos/{id_}/foto")
async def foto(id_: str):
    t = _trabalho_ou_404(id_)
    origem = CONFIG.pasta_entradas / f"{t['id']}.png"
    mini = CONFIG.pasta_entradas / f"{t['id']}.jpg"
    if not origem.is_file():
        raise HTTPException(404, "Foto não encontrada.")
    if not mini.is_file():
        await asyncio.to_thread(imagem.miniatura, origem, mini)
    return FileResponse(mini, media_type="image/jpeg")


@app.get("/api/trabalhos/{id_}/sequencia")
async def sequencia(id_: str):
    _trabalho_ou_404(id_)
    return _sequencia(id_)


@app.post("/api/trabalhos/{id_}/continuar")
async def continuar(
    id_: str,
    prompt: str = Form(...),
    camera: str = Form(""),
    estilo: str = Form(""),
    tema: str = Form(""),
    duracao: int = Form(0),
    semente: str = Form(""),
):
    """Nova cena que comeca no ultimo quadro desta."""
    t = _trabalho_ou_404(id_)
    arq = CONFIG.pasta_videos / f"{t['id']}.mp4"
    if t["estado"] != "pronto" or not arq.is_file():
        raise HTTPException(409, "Só dá pra continuar uma cena que já está pronta.")
    _checar_espaco()
    ant = t["parametros"]
    p = _montar_parametros(prompt, ant.get("negativo", ""), ant["formato"], ant["qualidade"],
                           duracao or ant["duracao"], semente, tema, camera, estilo)
    novo = uuid.uuid4().hex
    destino = CONFIG.pasta_entradas / f"{novo}.png"
    try:
        await asyncio.to_thread(montagem.ultimo_quadro, arq, destino)
    except montagem.ErroDeVideo as e:
        raise HTTPException(500, str(e)) from e
    banco.criar(novo, p, pai=t["id"])
    await gerenciador.enviar(novo, destino, p)
    return _publico(banco.obter(novo))


# ---------------------------------------------------------------- placa de video

async def _dispositivo_voz() -> str:
    """Placa de video se ela estiver livre; senao o processador (mais lento, sem disputa)."""
    if fala._trava.locked():
        return "cpu"
    try:
        rodando, aguardando = await comfy.fila()
    except ComfyIndisponivel:
        return "cuda"
    return "cpu" if rodando or aguardando else "cuda"


def _voz_valida(voz_id: str) -> str:
    voz_id = voz_id or voz.padrao()
    if voz_id not in {v["id"] for v in voz.vozes_disponiveis()}:
        raise HTTPException(422, "Voz inválida.")
    return voz_id


# ---------------------------------------------------------------- fala (boca sincronizada)

_tarefas_fala: set[asyncio.Task] = set()


async def _executar_fala(id_: str, video: Path, duracao_video: float, cfg: dict) -> None:
    temp = CONFIG.dados / "temp" / id_
    try:
        banco.atualizar(id_, estado="gerando", etapa="Gerando a voz", inicio_geracao=time.time())
        bruto = temp / "voz.wav"
        await asyncio.to_thread(voz.falar, cfg["texto"], cfg["voz"], cfg["velocidade"], bruto, await _dispositivo_voz())
        audio = temp / "fala.wav"
        await asyncio.to_thread(fala.preparar_audio, bruto, cfg["atraso"], duracao_video, audio)
        # a boca usa a placa de video: espera a fila do motor esvaziar
        while True:
            try:
                rodando, aguardando = await comfy.fila()
            except ComfyIndisponivel:
                break  # motor desligado: a placa esta livre
            if not rodando and not aguardando:
                break
            banco.atualizar(id_, etapa="Esperando a placa de vídeo")
            await asyncio.sleep(3)
        banco.atualizar(id_, etapa="Mexendo a boca")
        destino = CONFIG.pasta_videos / f"{id_}.mp4"
        # a pasta de trabalho do MuseTalk fica separada da do audio
        await asyncio.to_thread(fala.sincronizar, video, audio, destino, temp / "musetalk")
        banco.atualizar(id_, estado="pronto", etapa=None, progresso=1.0, video=destino.name, fim_geracao=time.time())
    except (fala.ErroDeFala, voz.ErroDeVoz, montagem.ErroDeVideo) as e:
        banco.atualizar(id_, estado="erro", etapa=None, erro=str(e), fim_geracao=time.time())
    except Exception:  # noqa: BLE001
        log.exception("falha na fala")
        banco.atualizar(id_, estado="erro", etapa=None, erro="Falha inesperada ao fazer falar.", fim_geracao=time.time())
    finally:
        shutil.rmtree(temp, ignore_errors=True)


@app.post("/api/trabalhos/{id_}/falar")
async def falar(
    id_: str,
    texto: str = Form(...),
    voz_id: str = Form(""),
    velocidade: float = Form(1.0),
    atraso: float = Form(0.3),
):
    """Novo video igual a este, com o personagem falando o texto."""
    t = _trabalho_ou_404(id_)
    arq = CONFIG.pasta_videos / f"{t['id']}.mp4"
    if t["estado"] != "pronto" or not arq.is_file():
        raise HTTPException(409, "Só dá pra fazer falar um vídeo que já está pronto.")
    if t["parametros"].get("fala"):
        raise HTTPException(409, "Este vídeo já fala. Use “Fazer falar” no vídeo original.")
    if not fala.disponivel():
        raise HTTPException(503, "A boca sincronizada não está instalada. Rode o install.ps1.")
    if not voz.disponivel():
        raise HTTPException(503, "O modelo de voz não está instalado. Rode o install.ps1.")
    texto = limpar_texto(texto, voz.MAX_TEXTO)
    if not texto:
        raise HTTPException(422, "Escreva o que o personagem fala.")
    voz_id = _voz_valida(voz_id)
    _checar_espaco()
    cfg = {"texto": texto, "voz": voz_id, "velocidade": max(0.6, min(velocidade, 1.5)),
           "atraso": max(0.0, min(atraso, 10.0))}
    p = {**t["parametros"], "fala": cfg, "origem": t["id"]}
    novo = uuid.uuid4().hex
    origem_foto = CONFIG.pasta_entradas / f"{t['id']}.png"
    if origem_foto.is_file():
        await asyncio.to_thread(shutil.copyfile, origem_foto, CONFIG.pasta_entradas / f"{novo}.png")
    # mesma posicao na sequencia: a versao falada substitui a cena original ao juntar
    banco.criar(novo, p, pai=t.get("pai"))
    banco.atualizar(novo, estado="gerando", etapa="Na fila da fala")
    duracao_video = t["parametros"]["quadros"] / presets.FPS
    tarefa = asyncio.create_task(_executar_fala(novo, arq, duracao_video, cfg))
    _tarefas_fala.add(tarefa)
    tarefa.add_done_callback(_tarefas_fala.discard)
    return _publico(banco.obter(novo))


# ---------------------------------------------------------------- montagens

PASTA_MONTAGENS = CONFIG.dados / "montagens"
PASTA_MUSICAS = CONFIG.dados / "musicas"
PASTA_VOZES = CONFIG.dados / "vozes"
MAX_MUSICA_MB = 40
_EXT_MUSICA = {".mp3", ".wav", ".ogg", ".opus", ".flac", ".m4a", ".aac"}


def _montagem_publica(m: dict) -> dict:
    return {
        "id": m["id"],
        "criado": m["criado"],
        "estado": m["estado"],
        "cenas": m["cenas"],
        "musica": bool(m.get("musica")),
        "narracao": (PASTA_VOZES / f"{m['id']}.wav").is_file(),
        "duracao": m.get("duracao"),
        "erro": m.get("erro"),
        "video": f"/api/montagens/{m['id']}/video" if m["estado"] == "pronto" else None,
        "foto": f"/api/trabalhos/{m['cenas'][0]}/foto" if m["cenas"] else None,
    }


async def _executar_montagem(id_: str, cenas: list[montagem.Cena], largura: int, altura: int,
                             musica: Path | None, volume: float, fade: float, fala: dict | None = None) -> None:
    arq_fala = None
    try:
        if fala:
            arq_fala = PASTA_VOZES / f"{id_}.wav"
            await asyncio.to_thread(voz.falar, fala["texto"], fala["voz"], fala["velocidade"], arq_fala,
                                    await _dispositivo_voz())
        total = await asyncio.to_thread(
            montagem.juntar, cenas, largura, altura, PASTA_MONTAGENS / f"{id_}.mp4", musica, volume, fade,
            arq_fala, fala["atraso"] if fala else 0.5, fala["volume"] if fala else 1.0,
        )
        banco.atualizar_montagem(id_, "pronto", duracao=total)
    except (montagem.ErroDeVideo, voz.ErroDeVoz) as e:
        banco.atualizar_montagem(id_, "erro", erro=str(e))
    except Exception:  # noqa: BLE001
        log.exception("falha ao juntar")
        banco.atualizar_montagem(id_, "erro", erro="Falha inesperada ao juntar as cenas.")


_tarefas_montagem: set[asyncio.Task] = set()


@app.post("/api/montagens")
async def criar_montagem(
    cenas: str = Form(...),
    musica: UploadFile | None = File(None),
    volume: float = Form(0.8),
    fade: float = Form(2.0),
    narracao: str = Form(""),
    narracao_voz: str = Form(""),
    narracao_velocidade: float = Form(1.0),
    narracao_atraso: float = Form(0.5),
    narracao_volume: float = Form(1.0),
):
    ids = [c.strip() for c in cenas.split(",") if c.strip()]
    texto_fala = limpar_texto(narracao, voz.MAX_TEXTO)
    fala = None
    if texto_fala:
        if not voz.disponivel():
            raise HTTPException(503, "O modelo de voz não está instalado. Rode o install.ps1.")
        fala = {"texto": texto_fala, "voz": _voz_valida(narracao_voz), "velocidade": max(0.6, min(narracao_velocidade, 1.5)),
                "atraso": max(0.0, min(narracao_atraso, 10.0)), "volume": max(0.0, min(narracao_volume, 2.0))}
    if not ids or len(ids) > 40:
        raise HTTPException(422, "Escolha de 1 a 40 cenas.")
    lista = [_trabalho_ou_404(i) for i in ids]
    for t in lista:
        if t["estado"] != "pronto" or not (CONFIG.pasta_videos / f"{t['id']}.mp4").is_file():
            raise HTTPException(409, "Todas as cenas precisam estar prontas.")
    _checar_espaco()

    id_ = uuid.uuid4().hex
    caminho_musica = None
    if musica is not None and musica.filename:
        dados = await musica.read(MAX_MUSICA_MB * 1024 * 1024 + 1)
        if len(dados) > MAX_MUSICA_MB * 1024 * 1024:
            raise HTTPException(422, f"A música passa de {MAX_MUSICA_MB} MB.")
        if not montagem.audio_parece_valido(dados, musica.filename):
            raise HTTPException(422, "Use uma música MP3, WAV, OGG, FLAC ou M4A.")
        ext = Path(musica.filename).suffix.lower()
        ext = ext if ext in _EXT_MUSICA else ".bin"
        PASTA_MUSICAS.mkdir(parents=True, exist_ok=True)
        caminho_musica = PASTA_MUSICAS / f"{id_}{ext}"
        caminho_musica.write_bytes(dados)
        if not await asyncio.to_thread(montagem.tem_audio, caminho_musica):
            caminho_musica.unlink(missing_ok=True)
            raise HTTPException(422, "Não achei áudio nesse arquivo.")

    primeira = lista[0]["parametros"]
    cenas_ffmpeg = []
    for i, t in enumerate(lista):
        # a versao falada de uma cena conta como a propria cena na emenda
        anterior = lista[i - 1] if i > 0 else None
        continua = bool(anterior and t.get("pai") and t["pai"] in (anterior["id"], anterior["parametros"].get("origem")))
        cenas_ffmpeg.append(montagem.Cena(CONFIG.pasta_videos / f"{t['id']}.mp4", t["parametros"]["quadros"], continua,
                                          audio=bool(t["parametros"].get("fala"))))

    banco.criar_montagem(id_, ids, caminho_musica.name if caminho_musica else None)
    tarefa = asyncio.create_task(_executar_montagem(
        id_, cenas_ffmpeg, primeira["largura"], primeira["altura"], caminho_musica,
        max(0.0, min(volume, 2.0)), max(0.0, min(fade, 10.0)), fala,
    ))
    _tarefas_montagem.add(tarefa)
    tarefa.add_done_callback(_tarefas_montagem.discard)
    return _montagem_publica(banco.obter_montagem(id_))


def _montagem_ou_404(id_: str) -> dict:
    m = banco.obter_montagem(id_) if _ID.match(id_) else None
    if not m:
        raise HTTPException(404, "Montagem não encontrada.")
    return m


@app.get("/api/montagens")
async def listar_montagens():
    return [_montagem_publica(m) for m in banco.listar_montagens()]


@app.get("/api/montagens/{id_}/video")
async def video_montagem(id_: str, baixar: int = 0):
    m = _montagem_ou_404(id_)
    arq = PASTA_MONTAGENS / f"{m['id']}.mp4"
    if m["estado"] != "pronto" or not arq.is_file():
        raise HTTPException(404, "Vídeo ainda não está pronto.")
    return FileResponse(arq, media_type="video/mp4",
                        filename=f"panthera_motion_montagem_{m['id'][:8]}.mp4" if baixar else None,
                        content_disposition_type="attachment" if baixar else "inline")


@app.delete("/api/montagens/{id_}")
async def apagar_montagem(id_: str):
    m = _montagem_ou_404(id_)
    if m["estado"] == "montando":
        raise HTTPException(409, "Espere terminar de juntar.")
    (PASTA_MONTAGENS / f"{m['id']}.mp4").unlink(missing_ok=True)
    (PASTA_VOZES / f"{m['id']}.wav").unlink(missing_ok=True)
    if m.get("musica"):
        (PASTA_MUSICAS / Path(m["musica"]).name).unlink(missing_ok=True)
    banco.apagar_montagem(m["id"])
    return {"ok": True}


# ---------------------------------------------------------------- voz

@app.get("/api/vozes")
async def vozes():
    return {"disponivel": voz.disponivel(), "boca": fala.disponivel(), "vozes": voz.vozes_disponiveis(),
            "padrao": voz.padrao(), "max_texto": voz.MAX_TEXTO}


@app.post("/api/vozes/previa")
async def previa_voz(texto: str = Form(...), voz_id: str = Form(""), velocidade: float = Form(1.0)):
    """Gera so a fala, pra ouvir antes de juntar."""
    texto = limpar_texto(texto, voz.MAX_TEXTO)
    voz_id = _voz_valida(voz_id)
    destino = PASTA_VOZES / "previa" / f"{uuid.uuid4().hex}.wav"
    try:
        segundos = await asyncio.to_thread(voz.falar, texto, voz_id, velocidade, destino, await _dispositivo_voz())
    except voz.ErroDeVoz as e:
        raise HTTPException(422, str(e)) from e
    # guarda so as 5 previas mais novas
    antigas = sorted((destino.parent).glob("*.wav"), key=lambda f: f.stat().st_mtime)[:-5]
    for f in antigas:
        f.unlink(missing_ok=True)
    return {"duracao": segundos, "audio": f"/api/vozes/previa/{destino.stem}"}


@app.get("/api/vozes/previa/{id_}")
async def ouvir_previa(id_: str):
    arq = PASTA_VOZES / "previa" / f"{id_}.wav"
    if not _ID.match(id_) or not arq.is_file():
        raise HTTPException(404, "Prévia não encontrada.")
    return FileResponse(arq, media_type="audio/wav")


app.mount("/", StaticFiles(directory=str(RAIZ / "web"), html=True), name="web")
