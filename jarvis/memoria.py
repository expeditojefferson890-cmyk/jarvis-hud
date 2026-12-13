"""Historico da conversa em SQLite e cache de respostas."""
import json
import os
import shutil
import sqlite3
import threading
import uuid
from datetime import datetime

from .config import (
    CAMINHO_CACHE,
    CAMINHO_MEMORIA,
    LOG,
    PASTA_AUDIO,
    PASTA_CACHE_AUDIO,
)


def _abrir_memoria():
    conexao = sqlite3.connect(CAMINHO_MEMORIA, timeout=5)
    conexao.execute(
        "CREATE TABLE IF NOT EXISTS historico ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "papel TEXT NOT NULL, conteudo TEXT NOT NULL, criado TEXT NOT NULL)"
    )
    conexao.commit()
    return conexao


def carregar_historico(limite=4):
    """Recupera as ultimas falas gravadas, para a conversa sobreviver ao reinicio."""
    try:
        conexao = _abrir_memoria()
        try:
            linhas = conexao.execute(
                "SELECT papel, conteudo FROM historico ORDER BY id DESC LIMIT ?",
                (limite,),
            ).fetchall()
        finally:
            conexao.close()
        return [{"role": papel, "content": conteudo} for papel, conteudo in reversed(linhas)]
    except Exception:
        LOG.warning("Nao consegui carregar o historico persistido.")
        return []


historico = carregar_historico()


trava_historico = threading.Lock()


cache_respostas = {}


def carregar_cache():
    global cache_respostas
    try:
        with open(CAMINHO_CACHE, encoding="utf-8") as origem:
            cache_respostas = json.load(origem)
    except Exception:
        cache_respostas = {}


def salvar_cache():
    try:
        with open(CAMINHO_CACHE, "w", encoding="utf-8") as destino:
            json.dump(cache_respostas, destino, ensure_ascii=False, indent=2)
    except OSError:
        pass


def guardar_cache(chave, resposta, audio):
    """Guarda resposta e MP3 para repetir na hora da próxima vez."""
    try:
        os.makedirs(PASTA_CACHE_AUDIO, exist_ok=True)
        nome = f"cache_{uuid.uuid4().hex}.mp3"
        origem = os.path.join(PASTA_AUDIO, audio.rsplit("/", 1)[-1])
        destino = os.path.join(PASTA_CACHE_AUDIO, nome)
        if not os.path.exists(origem):
            return
        shutil.copyfile(origem, destino)
        cache_respostas[chave] = {"resposta": resposta, "audio": f"/audio/cache/{nome}"}
        while len(cache_respostas) > 100:
            antiga = next(iter(cache_respostas))
            item = cache_respostas.pop(antiga)
            try:
                os.remove(os.path.join(PASTA_AUDIO, item["audio"].split("/audio/", 1)[-1]))
            except OSError:
                pass
        salvar_cache()
    except Exception as erro:
        print(f"[cache] {erro}")


def registrar_historico(pergunta, resposta):
    with trava_historico:
        historico.append({"role": "user", "content": pergunta})
        historico.append({"role": "assistant", "content": resposta})
        while len(historico) > 4:
            historico.pop(0)
        try:
            conexao = _abrir_memoria()
            try:
                agora = datetime.now().isoformat(timespec="seconds")
                conexao.executemany(
                    "INSERT INTO historico (papel, conteudo, criado) VALUES (?, ?, ?)",
                    [("user", pergunta, agora), ("assistant", resposta, agora)],
                )
                # Mantem apenas as 20 falas mais recentes no disco.
                conexao.execute(
                    "DELETE FROM historico WHERE id NOT IN "
                    "(SELECT id FROM historico ORDER BY id DESC LIMIT 20)"
                )
                conexao.commit()
            finally:
                conexao.close()
        except Exception:
            LOG.warning("Falha ao gravar o historico no SQLite.")


carregar_cache()
