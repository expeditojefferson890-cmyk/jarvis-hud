"""Diagnostico resumido do J.A.R.V.I.S. para a HUD e para `/api/saude`."""

import os
import platform
import shutil
import time

from . import demo as demo_mod
from .audio import encontrar_ffmpeg_hud, mic_diagnostico
from .config import (
    CHAVE_GEMINI,
    CHAVE_GROQ,
    CHAVE_OPENROUTER,
    MODELO_GEMINI,
    PASTA_BASE,
    VERSAO,
)

_INTERVALO = 30.0
_CACHE = {"em": 0.0, "dados": None}


def _ffmpeg():
    return shutil.which("ffmpeg") or encontrar_ffmpeg_hud()


def _token_gmail():
    return os.path.exists(os.path.join(PASTA_BASE, "meu_projeto_ia 02", "token.json"))


def _credenciais_gmail():
    return os.path.exists(os.path.join(PASTA_BASE, "meu_projeto_ia 02", "credentials.json"))


def resumo(forcar=False):
    """Retorna o estado dos sistemas sem expor valores de credenciais."""
    agora = time.time()
    if demo_mod.ativo:
        return {
            "ok": True,
            "demo": True,
            "versao": VERSAO,
            "python": platform.python_version(),
            "ffmpeg": "",
            "gmail_token": False,
            "gmail_credenciais": False,
            "chaves": {"gemini": False, "groq": False, "openrouter": False},
            "modelo_gemini": MODELO_GEMINI,
            "microfone": {"dispositivo": "demonstração", "ativo": False, "nivel": 0.0},
            "falhas": [],
            "aviso": "Modo demonstração: dados simulados e nenhuma credencial usada.",
            "atualizado": agora,
        }
    if not forcar and _CACHE["dados"] and agora - _CACHE["em"] < _INTERVALO:
        return _CACHE["dados"]

    ffmpeg = _ffmpeg()
    token = _token_gmail()
    credenciais = _credenciais_gmail()
    chaves = {
        "gemini": bool(CHAVE_GEMINI),
        "groq": bool(CHAVE_GROQ),
        "openrouter": bool(CHAVE_OPENROUTER),
    }
    falhas = []
    if not ffmpeg:
        falhas.append("FFmpeg ausente")
    if not token:
        falhas.append("Gmail sem autorizacao")
    if not any(chaves.values()):
        falhas.append("Nenhuma chave de modelo")

    dados = {
        "ok": not falhas,
        "versao": VERSAO,
        "python": platform.python_version(),
        "ffmpeg": ffmpeg or "",
        "gmail_token": token,
        "gmail_credenciais": credenciais,
        "chaves": chaves,
        "modelo_gemini": MODELO_GEMINI,
        "microfone": {
            "dispositivo": mic_diagnostico.get("dispositivo"),
            "ativo": bool(mic_diagnostico.get("ativo")),
            "nivel": round(float(mic_diagnostico.get("nivel") or 0), 1),
        },
        "falhas": falhas,
        "atualizado": agora,
    }
    _CACHE.update(em=agora, dados=dados)
    return dados
