"""Historico de geracoes em SQLite."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

ESTADOS_FINAIS = {"pronto", "erro", "cancelado"}

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS trabalhos (
    id TEXT PRIMARY KEY,
    criado REAL NOT NULL,
    atualizado REAL NOT NULL,
    estado TEXT NOT NULL,
    etapa TEXT,
    progresso REAL,
    prompt_id TEXT,
    parametros TEXT NOT NULL,
    erro TEXT,
    video TEXT,
    inicio_geracao REAL,
    fim_geracao REAL,
    pai TEXT
);
CREATE TABLE IF NOT EXISTS montagens (
    id TEXT PRIMARY KEY,
    criado REAL NOT NULL,
    estado TEXT NOT NULL,
    cenas TEXT NOT NULL,
    musica TEXT,
    duracao REAL,
    erro TEXT
);
"""


class Banco:
    def __init__(self, caminho: Path):
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(caminho), check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._trava = threading.Lock()
        with self._trava:
            self._con.execute("PRAGMA journal_mode=WAL")
            self._con.executescript(_ESQUEMA)
            colunas = {l[1] for l in self._con.execute("PRAGMA table_info(trabalhos)")}
            if "pai" not in colunas:  # banco criado antes das cenas encadeadas
                self._con.execute("ALTER TABLE trabalhos ADD COLUMN pai TEXT")
            self._con.commit()

    def criar(self, id_: str, parametros: dict, pai: str | None = None) -> None:
        agora = time.time()
        with self._trava:
            self._con.execute(
                "INSERT INTO trabalhos (id, criado, atualizado, estado, etapa, parametros, pai) "
                "VALUES (?, ?, ?, 'fila', 'Na fila', ?, ?)",
                (id_, agora, agora, json.dumps(parametros, ensure_ascii=False), pai),
            )
            self._con.commit()

    _CAMPOS = {"estado", "etapa", "progresso", "prompt_id", "erro", "video", "inicio_geracao", "fim_geracao"}

    def atualizar(self, id_: str, **campos) -> None:
        desconhecidos = set(campos) - self._CAMPOS
        if desconhecidos:
            raise ValueError(f"campos inválidos: {desconhecidos}")
        if not campos:
            return
        campos["atualizado"] = time.time()
        sets = ", ".join(f"{k} = ?" for k in campos)
        with self._trava:
            self._con.execute(f"UPDATE trabalhos SET {sets} WHERE id = ?", (*campos.values(), id_))
            self._con.commit()

    def obter(self, id_: str) -> dict | None:
        with self._trava:
            linha = self._con.execute("SELECT * FROM trabalhos WHERE id = ?", (id_,)).fetchone()
        return _dict(linha) if linha else None

    def listar(self, limite: int = 100) -> list[dict]:
        with self._trava:
            linhas = self._con.execute(
                "SELECT * FROM trabalhos ORDER BY criado DESC LIMIT ?", (limite,)
            ).fetchall()
        return [_dict(l) for l in linhas]

    def pendentes(self) -> list[dict]:
        with self._trava:
            linhas = self._con.execute(
                "SELECT * FROM trabalhos WHERE estado NOT IN ('pronto', 'erro', 'cancelado') ORDER BY criado"
            ).fetchall()
        return [_dict(l) for l in linhas]

    def por_prompt(self, prompt_id: str) -> dict | None:
        with self._trava:
            linha = self._con.execute("SELECT * FROM trabalhos WHERE prompt_id = ?", (prompt_id,)).fetchone()
        return _dict(linha) if linha else None

    def apagar(self, id_: str) -> None:
        with self._trava:
            self._con.execute("DELETE FROM trabalhos WHERE id = ?", (id_,))
            self._con.commit()

    # ---- montagens (cenas juntadas) ----
    def criar_montagem(self, id_: str, cenas: list[str], musica: str | None) -> None:
        with self._trava:
            self._con.execute(
                "INSERT INTO montagens (id, criado, estado, cenas, musica) VALUES (?, ?, 'montando', ?, ?)",
                (id_, time.time(), json.dumps(cenas), musica),
            )
            self._con.commit()

    def atualizar_montagem(self, id_: str, estado: str, duracao: float | None = None, erro: str | None = None) -> None:
        with self._trava:
            self._con.execute("UPDATE montagens SET estado = ?, duracao = ?, erro = ? WHERE id = ?", (estado, duracao, erro, id_))
            self._con.commit()

    def obter_montagem(self, id_: str) -> dict | None:
        with self._trava:
            l = self._con.execute("SELECT * FROM montagens WHERE id = ?", (id_,)).fetchone()
        return _dict_montagem(l) if l else None

    def listar_montagens(self, limite: int = 50) -> list[dict]:
        with self._trava:
            ls = self._con.execute("SELECT * FROM montagens ORDER BY criado DESC LIMIT ?", (limite,)).fetchall()
        return [_dict_montagem(l) for l in ls]

    def apagar_montagem(self, id_: str) -> None:
        with self._trava:
            self._con.execute("DELETE FROM montagens WHERE id = ?", (id_,))
            self._con.commit()


def _dict_montagem(linha: sqlite3.Row) -> dict:
    d = dict(linha)
    d["cenas"] = json.loads(d["cenas"])
    return d


def _dict(linha: sqlite3.Row) -> dict:
    d = dict(linha)
    d["parametros"] = json.loads(d["parametros"])
    return d
