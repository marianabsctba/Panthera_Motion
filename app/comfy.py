"""Cliente do ComfyUI local (HTTP + WebSocket)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import AsyncIterator

import httpx
import websockets


class ComfyIndisponivel(RuntimeError):
    pass


class ComfyErro(RuntimeError):
    pass


class Comfy:
    def __init__(self, url: str, client_id: str = "panthera-motion"):
        self.url = url
        self.client_id = client_id
        self._http = httpx.AsyncClient(base_url=url, timeout=httpx.Timeout(30.0, connect=3.0))

    async def fechar(self) -> None:
        await self._http.aclose()

    async def _req(self, metodo: str, caminho: str, **kw) -> httpx.Response:
        try:
            r = await self._http.request(metodo, caminho, **kw)
        except httpx.TransportError as e:
            raise ComfyIndisponivel("O motor de vídeo (ComfyUI) não está respondendo.") from e
        return r

    async def estado(self) -> dict:
        """Informacoes do sistema: GPU, VRAM, versao."""
        r = await self._req("GET", "/system_stats")
        r.raise_for_status()
        return r.json()

    async def modelos_ok(self, unet: str, texto: str, vae: str) -> dict[str, bool]:
        """Confere se os arquivos de modelo estao visiveis para o ComfyUI."""
        r = await self._req("GET", "/object_info/UnetLoaderGGUF")
        unets = r.json().get("UnetLoaderGGUF", {}).get("input", {}).get("required", {}).get("unet_name", [[]])[0] if r.status_code == 200 else []
        r2 = await self._req("GET", "/models/text_encoders")
        r3 = await self._req("GET", "/models/vae")
        textos = r2.json() if r2.status_code == 200 else []
        vaes = r3.json() if r3.status_code == 200 else []
        return {"modelo": unet in unets, "texto": texto in textos, "vae": vae in vaes}

    async def enviar_imagem(self, arquivo: Path, nome: str) -> str:
        with arquivo.open("rb") as f:
            r = await self._req(
                "POST",
                "/upload/image",
                files={"image": (nome, f, "image/png")},
                data={"type": "input", "overwrite": "true", "subfolder": "panthera_motion"},
            )
        if r.status_code != 200:
            raise ComfyErro(f"Falha ao enviar a foto ao motor ({r.status_code}).")
        dados = r.json()
        sub = dados.get("subfolder") or ""
        return f"{sub}/{dados['name']}" if sub else dados["name"]

    async def enfileirar(self, grafo: dict) -> str:
        r = await self._req("POST", "/prompt", json={"prompt": grafo, "client_id": self.client_id})
        if r.status_code != 200:
            try:
                det = r.json()
            except ValueError:
                det = r.text
            raise ComfyErro(f"O motor recusou o pedido: {_resumo_erro(det)}")
        return r.json()["prompt_id"]

    async def historico(self, prompt_id: str) -> dict | None:
        r = await self._req("GET", f"/history/{prompt_id}")
        r.raise_for_status()
        return r.json().get(prompt_id)

    async def fila(self) -> tuple[set[str], set[str]]:
        """Devolve (em execucao, aguardando)."""
        r = await self._req("GET", "/queue")
        r.raise_for_status()
        d = r.json()
        rodando = {item[1] for item in d.get("queue_running", [])}
        aguardando = {item[1] for item in d.get("queue_pending", [])}
        return rodando, aguardando

    async def cancelar(self, prompt_id: str) -> None:
        rodando, aguardando = await self.fila()
        if prompt_id in aguardando:
            await self._req("POST", "/queue", json={"delete": [prompt_id]})
        if prompt_id in rodando:
            await self._req("POST", "/interrupt", json={"prompt_id": prompt_id})

    async def baixar(self, arquivo: dict, destino: Path) -> None:
        """Baixa um arquivo de saida em streaming, sem carregar tudo na memoria."""
        params = {
            "filename": arquivo["filename"],
            "subfolder": arquivo.get("subfolder", ""),
            "type": arquivo.get("type", "output"),
        }
        tmp = destino.with_suffix(destino.suffix + ".parcial")
        try:
            async with self._http.stream("GET", "/view", params=params, timeout=None) as r:
                if r.status_code != 200:
                    raise ComfyErro(f"Falha ao buscar o vídeo pronto ({r.status_code}).")
                with tmp.open("wb") as f:
                    async for bloco in r.aiter_bytes(1 << 20):
                        f.write(bloco)
            tmp.replace(destino)
        except httpx.TransportError as e:
            raise ComfyIndisponivel("O motor caiu enquanto o vídeo era baixado.") from e
        finally:
            if tmp.exists():
                tmp.unlink()

    async def eventos(self) -> AsyncIterator[dict]:
        """Mensagens de progresso do ComfyUI (so JSON; previews binarios sao ignorados)."""
        ws_url = self.url.replace("http://", "ws://").replace("https://", "wss://")
        async with websockets.connect(f"{ws_url}/ws?clientId={self.client_id}", max_size=1 << 24) as ws:
            async for msg in ws:
                if isinstance(msg, str):
                    try:
                        yield json.loads(msg)
                    except ValueError:
                        continue


def video_da_saida(historico: dict) -> dict | None:
    """Acha o arquivo de video nas saidas de um prompt concluido."""
    for saida in historico.get("outputs", {}).values():
        for lista in saida.values():
            if not isinstance(lista, list):
                continue
            for item in lista:
                if isinstance(item, dict) and str(item.get("filename", "")).lower().endswith((".mp4", ".webm", ".mkv")):
                    return item
    return None


def erro_do_historico(historico: dict) -> str | None:
    st = historico.get("status", {})
    if st.get("status_str") != "error":
        return None
    for nome, dados in st.get("messages", []):
        if nome == "execution_error":
            msg = str(dados.get("exception_message", "")).strip()
            if "out of memory" in msg.lower() or "OutOfMemory" in str(dados.get("exception_type", "")):
                return "Faltou memória na placa de vídeo. Tente a qualidade Rascunho ou uma duração menor."
            return f"Erro no motor: {msg[:300]}"
        if nome == "execution_interrupted":
            return "Geração interrompida."
    return "O motor terminou com erro."


def _resumo_erro(det) -> str:
    if isinstance(det, dict):
        e = det.get("error")
        if isinstance(e, dict):
            texto = e.get("message", "")
            nos = det.get("node_errors") or {}
            for no in nos.values():
                for er in no.get("errors", []):
                    texto += f" | {er.get('message')}: {er.get('details')}"
            return texto[:400]
    return str(det)[:400]
