"""J.A.R.V.I.S. HUD — interface holografica nativa (pywebview + Flask).

Uso:
    python hud_jarvis.py

Modos de entrada (simultaneos):
    - Ouvido local (backend sempre ativo): FFmpeg (DirectShow) + openWakeWord
      ("hey_jarvis") + faster-whisper em portugues, mesmo pipeline do voz.py.
      Por padrao so transcreve depois da wake word; o botao MIC liga o modo
      continuo, que transcreve qualquer fala sem exigir "Jarvis".
      Barge-in: falar enquanto o Jarvis responde interrompe a voz na hora.
    - Texto: campo de digitação + botao ENVIAR na barra inferior.

Dependencias:
    pip install flask pywebview psutil edge-tts google-genai numpy
    pip install faster-whisper openwakeword
    FFmpeg no PATH (ou via WinGet)

Ajustes opcionais por variavel de ambiente:
    WHISPER_MODEL (padrao: tiny), WAKE_THRESHOLD (0.3),
    MIC_RMS (700), BARGEIN_RMS (6000)
"""

import asyncio
import atexit
import json
import logging
import logging.handlers
import os
import queue
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.request
import uuid
from collections import deque
from datetime import datetime

import edge_tts
import numpy as np
import psutil
import webview
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context

PASTA_BASE = os.path.dirname(os.path.abspath(__file__))
PASTA_AUDIO = os.path.join(PASTA_BASE, "hud_audio")
PASTA_LOGS = os.path.join(PASTA_BASE, "logs")
os.makedirs(PASTA_AUDIO, exist_ok=True)
os.makedirs(PASTA_LOGS, exist_ok=True)


def configurar_log():
    """Log rotativo em logs/hud.log, com copia no terminal."""
    logger = logging.getLogger("jarvis")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    formato = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    arquivo = logging.handlers.RotatingFileHandler(
        os.path.join(PASTA_LOGS, "hud.log"),
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    arquivo.setFormatter(formato)
    logger.addHandler(arquivo)
    console = logging.StreamHandler()
    console.setFormatter(formato)
    logger.addHandler(console)
    return logger


LOG = configurar_log()

VOZ = "pt-BR-AntonioNeural"
PITCH = "-2Hz"
RATE = "+18%"
CAMINHO_AGENTS = os.path.join(PASTA_BASE, "AGENTS.md")
CAMINHO_ENV = os.path.join(PASTA_BASE, "meu_projeto_ia 02", ".env")
MODELO_RESERVA = "openrouter/openrouter/free"
SESSAO_HUD = "ses_hud_chat"  # sessão própria: não carrega o histórico gigante da conversa principal
TEMPO_NUCLEO = 25
CAMINHO_CACHE = os.path.join(PASTA_BASE, "hud_cache.json")
PASTA_CACHE_AUDIO = os.path.join(PASTA_AUDIO, "cache")
VOZ_LOCAL = "Microsoft Maria Desktop"
DLL_SPEECH = (
    r"C:\Windows\Microsoft.NET\assembly\GAC_MSIL\System.Speech"
    r"\v4.0_4.0.0.0__31bf3856ad364e35\System.Speech.dll"
)
PROMPT_PT = "Jarvis, e-mails, arquivos, abrir, pesquisar, computador, Senhor."
TAXA_OUVIDO = 16000
BLOCO_OUVIDO = 1280  # 80 ms a 16 kHz
LIMIAR_WAKE = float(os.environ.get("WAKE_THRESHOLD", "0.3"))
MODELO_WHISPER = os.environ.get("WHISPER_MODEL", "tiny")
LIMIAR_FALA = float(os.environ.get("MIC_RMS", "700"))          # RMS de fala no modo MIC continuo
FRAMES_FALA = 6              # ~0,48 s de voz para ativar no modo continuo
LIMIAR_INTERRUPCAO = float(os.environ.get("BARGEIN_RMS", "6000"))  # RMS de barge-in (voz por cima)
FRAMES_INTERRUPCAO = 8       # ~0,64 s de fala para interromper o Jarvis
SILENCIO_FIM = 1.2           # pausa que encerra a frase
LIMITE_FRASE = 15.0          # teto de seguranca por frase
PRE_BUFFER = 13              # ~1,0 s antes da ativacao

ouvido_ativo = threading.Event()     # backend de captura ligado (sempre, na pratica)
ouvido_ocupado = threading.Event()  # True enquanto o Jarvis esta falando (barge-in)
modo_continuo = threading.Event()   # True = transcreve qualquer fala sem exigir a wake word
inicio_fala = [0.0]                  # momento em que a resposta do Jarvis comecou a tocar
janela_webview = None


def carregar_env():
    """Exporta o .env sem mostrar valores; variáveis reais têm prioridade."""
    arquivo = CAMINHO_ENV if os.path.exists(CAMINHO_ENV) else os.path.join(PASTA_BASE, ".env")
    if not os.path.exists(arquivo):
        return False
    with open(arquivo, encoding="utf-8") as origem:
        for linha in origem:
            linha = linha.strip()
            if not linha or linha.startswith("#") or "=" not in linha:
                continue
            chave, valor = linha.split("=", 1)
            os.environ.setdefault(chave.strip(), valor.strip().strip('"').strip("'"))
    return True


carregar_env()

CHAVE_OPENROUTER = os.environ.get("OPENROUTER_API_KEY", "")
MODELO_RAPIDO = os.environ.get("OPENROUTER_MODEL", "openrouter/free")
URL_OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
CHAVE_GEMINI = os.environ.get("GEMINI_API_KEY", "")
CHAVE_GROQ = os.environ.get("GROQ_API_KEY", "")
MODELO_GROQ = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant")
MODELO_GEMINI = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
_cliente_gemini = None
CAMINHO_MEMORIA = os.path.join(PASTA_BASE, "memoria.db")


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
_prompt_sistema = None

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


carregar_cache()


def normalizar(texto):
    sem_acento = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in sem_acento if unicodedata.category(c) != "Mn")


def chave_pergunta(texto):
    return normalizar(texto)[:120]


MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)


def resposta_local(texto):
    """Reply na hora no Python — sem modelo, sem rede, sem espera."""
    t = normalizar(texto).strip().strip("?!. ")
    if t.endswith(" jarvis"):
        t = t[:-7].strip()
    agora = datetime.now()
    if t in ("oi", "ola", "bom dia", "boa tarde", "boa noite", "e ai"):
        return "Olá, senhor. Pronto para ajudar."
    if t in ("como vai", "tudo bem", "como esta", "como vai tudo"):
        return "Estou bem, senhor. À sua disposição."
    if t in ("obrigado", "obrigada", "valeu", "obrigado mesmo"):
        return "À disposição, senhor."
    if t in ("quem e voce", "qual seu nome", "seu nome", "quem eh voce"):
        return "Sou o J.A.R.V.I.S., seu assistente pessoal, senhor."
    if t in ("voce esta online", "esta funcionando", "teste", "vc esta funcionando"):
        return "Estou online e funcional, senhor."
    if t in ("pare", "silencio", "calar", "cala boca", "pare de falar"):
        return "Silêncio, senhor."
    if re.search(r"\b(que horas|horas sao|hora atual|que hora|horas)\b", t):
        if agora.minute == 0:
            return f"São {agora.hour} horas em ponto, senhor."
        return f"São {agora.hour} horas e {agora.minute} minutos, senhor."
    if re.search(r"\b(que dia|data de hoje|data atual|hoje e dia|que data)\b", t):
        return f"Hoje é dia {agora.day} de {MESES[agora.month - 1]} de {agora.year}, senhor."
    conta = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([+\-*/x])\s*(\d+(?:[.,]\d+)?)", t)
    if conta:
        a = float(conta.group(1).replace(",", "."))
        b = float(conta.group(3).replace(",", "."))
        op = conta.group(2)
        if op == "+":
            valor = a + b
        elif op == "-":
            valor = a - b
        elif op in ("*", "x"):
            valor = a * b
        elif b != 0:
            valor = a / b
        else:
            return "Divisão por zero não dá, senhor."
        if valor == int(valor):
            valor = int(valor)
        return f"É {valor}, senhor."
    return None


def falar_local(texto, nome=None):
    """Síntese Windows offline (voz Maria) — praticamente imediata."""
    try:
        if not os.path.exists(DLL_SPEECH):
            return None
        import clr

        clr.AddReference(DLL_SPEECH)
        from System.Speech.Synthesis import SpeechSynthesizer

        nome = nome or f"local_{uuid.uuid4().hex}.wav"
        sintetizador = SpeechSynthesizer()
        sintetizador.SelectVoice(VOZ_LOCAL)
        sintetizador.Rate = 1
        sintetizador.SetOutputToWaveFile(os.path.join(PASTA_AUDIO, nome))
        sintetizador.Speak(texto)
        sintetizador.Dispose()
        wavs = sorted(
            (os.path.join(PASTA_AUDIO, f) for f in os.listdir(PASTA_AUDIO)
             if f.startswith("local_") and f.endswith(".wav")),
            key=os.path.getmtime, reverse=True,
        )
        for antigo in wavs[8:]:
            try:
                os.remove(antigo)
            except OSError:
                pass
        return nome
    except Exception as erro:
        print(f"[SAPI] {erro}")
        return None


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


estado = {"status": "STANDBY", "ultimo_usuario": "", "ultima_resposta": ""}
trava_estado = threading.Lock()
tempos_etapas = {}   # cronômetro: Gravação / Transcrição / IA / TTS

# Áudio em memória: uma única thread converte as frases em ordem (sem disputa de alto-falante).
fila_tts = queue.Queue()
tts_estados = {}
trava_tts = threading.Lock()
tts_encerrando = [False]


def gerar_mp3_memoria(texto):
    """Converte texto em bytes MP3 com edge-tts, fora do caminho do disco."""
    inicio = time.time()
    async def gerar():
        communicate = edge_tts.Communicate(texto, VOZ, pitch=PITCH, rate=RATE)
        partes = []
        async for parte in communicate.stream():
            if parte["type"] == "audio":
                partes.append(parte["data"])
        return b"".join(partes)

    loop = asyncio.new_event_loop()
    try:
        dados = loop.run_until_complete(gerar())
        tempos_etapas["TTS"] = round(time.time() - inicio, 2)
        print(f"[T4-TTS-VOZ] {time.time() - inicio:.2f}s ({len(texto)} chars)", flush=True)
        return dados
    finally:
        loop.close()


def worker_tts():
    """Thread única: frase 2 é gerada enquanto a frase 1 está tocando."""
    while True:
        item = fila_tts.get()
        if item is None:
            fila_tts.task_done()
            break
        chave, texto = item
        if tts_encerrando[0]:
            with trava_tts:
                registrado = tts_estados.get(chave)
                if registrado is not None:
                    registrado["dados"] = b""
                    registrado["pronto"].set()
            fila_tts.task_done()
            continue
        try:
            dados = gerar_mp3_memoria(texto)
        except Exception as erro:
            print(f"[TTS] falha: {erro}", flush=True)
            dados = b""
        with trava_tts:
            registrado = tts_estados.get(chave)
            if registrado is not None:
                registrado["dados"] = dados
        if registrado is not None:
            registrado["pronto"].set()
        fila_tts.task_done()


def agendar_tts(texto):
    """Enfileira a frase e devolve a URL do áudio já preparado em memória."""
    chave = uuid.uuid4().hex
    registrado = {"pronto": threading.Event(), "dados": None}
    with trava_tts:
        tts_estados[chave] = registrado
        while len(tts_estados) > 24:
            tts_estados.pop(next(iter(tts_estados)))
    fila_tts.put((chave, str(texto)[:400]))
    return f"/api/tts/{chave}"


def encerrar_worker_tts():
    """Envia o sinal de parada e espera a fila terminar antes do Python sair."""
    tts_encerrando[0] = True
    fila_tts.put(None)
    try:
        fila_tts.join()
    except Exception:
        pass


app = Flask(__name__)


def porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORTA = porta_livre()
TOKEN_HUD = uuid.uuid4().hex

mic_diagnostico = {
    "dispositivo": None,
    "nivel": 0.0,
    "ultimo_sinal": time.time(),
    "ativo": False,
}


@app.before_request
def verificar_token_local():
    """Exige o token da pagina em toda escrita: impede CSRF de outro site local."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        if request.headers.get("X-Jarvis-Token") != TOKEN_HUD:
            return jsonify(erro="Token local ausente ou inválido."), 403
    return None


@app.errorhandler(Exception)
def tratar_erro(erro):
    """Registra a falha no log rotativo em vez de derrubar a HUD."""
    from werkzeug.exceptions import HTTPException

    if isinstance(erro, HTTPException):
        return erro
    LOG.exception("Falha nao tratada: %s", erro)
    return jsonify(erro="Falha interna registrada no log."), 500


def definir_status(novo):
    with trava_estado:
        estado["status"] = novo


def limpar_resposta(texto):
    """Remove ANSI e markdown para a fala ficar limpa."""
    limpo = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", " ", texto)
    limpo = re.sub(r"[`*_#>]", " ", limpo)
    limpo = " ".join(limpo.split())
    if not limpo:
        return "Tarefa concluida, senhor."
    return limpo


def encontrar_opencode():
    """Localiza o executavel mesmo quando o PATH da janela e diferente."""
    caminho = shutil.which("opencode")
    if caminho:
        return caminho
    for candidato in (
        os.path.join(os.environ.get("APPDATA", ""), "npm", "opencode.cmd"),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "opencode", "opencode.cmd"),
    ):
        if candidato and os.path.isfile(candidato):
            return candidato
    return None


def carregar_instrucoes():
    """Usa o AGENTS.md como personalidade da resposta de reserva."""
    try:
        with open(CAMINHO_AGENTS, encoding="utf-8") as origem:
            return origem.read()[:12000]
    except OSError:
        return ("Voce e o J.A.R.V.I.S. Responda em portugues do Brasil, de forma "
                "curta e direta, tratando o usuario por Senhor.")


def chamar_reserva(texto, motivo):
    """Fala direto com o OpenRouter quando o nucleo local falha ou demora."""
    if not os.environ.get("OPENROUTER_API_KEY"):
        return ("O nucleo falhou e a reserva nao tem a variavel "
                "OPENROUTER_API_KEY configurada, senhor.")
    try:
        import litellm

        litellm.suppress_debug_info = True
        resposta = litellm.completion(
            model=MODELO_RESERVA,
            messages=[
                {"role": "system", "content": carregar_instrucoes()},
                {"role": "user", "content": texto},
            ],
            timeout=40,
        )
        return (resposta.choices[0].message.content or "").strip() or "Sem resposta da reserva, senhor."
    except Exception as erro:
        detalhe = limpar_resposta(str(erro)).lower()
        if any(palavra in detalhe for palavra in ("rate limit", "429", "quota", "limit")):
            return "Os núcleos estão em cota temporária, senhor. Tente em instantes."
        return f"Nucleo e reserva falharam, senhor: {limpar_resposta(str(erro))[:120]}"


def prompt_sistema():
    """Instrução curta de voz — não envia o AGENTS.md inteiro em cada pergunta."""
    global _prompt_sistema
    if _prompt_sistema is None:
        _prompt_sistema = (
            "Você é J.A.R.V.I.S., assistente sincero e eficiente. "
            "Responda de imediato em português do Brasil, tratando o usuário por Senhor. "
            "No máximo 2 frases curtas. Sem markdown, sem listas, sem explicações longas."
        )
    return _prompt_sistema


def iniciar_cliente_gemini():
    """Instancia o cliente genai uma única vez, na subida do programa."""
    global _cliente_gemini
    if _cliente_gemini is None and CHAVE_GEMINI:
        try:
            from google import genai

            _cliente_gemini = genai.Client(api_key=CHAVE_GEMINI)
            print("[HUD] Cliente Gemini inicializado.", flush=True)
        except Exception as erro:
            print(f"[HUD] Cliente Gemini indisponível: {erro}", flush=True)


def cliente_gemini():
    if _cliente_gemini is None:
        iniciar_cliente_gemini()
    return _cliente_gemini

def modelos_gemini():
    return ["gemini-3.5-flash-lite"]


def ferramentas_gemini():
    from google.genai import types

    def funcao(nome, descricao, parametros=None):
        return types.FunctionDeclaration(
            name=nome,
            description=descricao,
            parameters=types.Schema(
                type="OBJECT",
                properties=parametros or {},
                required=list(parametros or {}),
            ),
        )

    return [
        types.Tool(function_declarations=[
            funcao("noticias", "Busca as noticias mais recentes do Brasil, mundo, tecnologia e Ceara."),
            funcao("ler_emails", "Le os ultimos e-mails da caixa de entrada, somente leitura."),
            funcao("listar_emails", "Lista e-mails da caixa de entrada com remetente, assunto e data.",
                   {
                       "limite": types.Schema(type="INTEGER", description="Quantidade maxima de e-mails (padrao 10)"),
                       "filtro": types.Schema(type="STRING", description="Filtro opcional de busca"),
                   }),
            funcao("ler_conteudo_email", "Le o conteudo completo de um e-mail especifico.",
                   {"id_email": types.Schema(type="STRING", description="Id do e-mail")}),
            funcao("marcar_como_lido", "Marca um e-mail da caixa de entrada como lido.",
                   {"id_email": types.Schema(type="STRING", description="Id do e-mail")}),
            funcao("excluir_email", "Move um e-mail para a lixeira.",
                   {"id_email": types.Schema(type="STRING", description="Id do e-mail")}),
            funcao("enviar_email", "Envia um e-mail.",
                   {
                       "destinatario": types.Schema(type="STRING", description="Endereco de e-mail do destinatario"),
                       "assunto": types.Schema(type="STRING", description="Assunto do e-mail"),
                       "corpo": types.Schema(type="STRING", description="Corpo do e-mail"),
                   }),
            funcao("delegar_ao_opencode", "Delega codigo, sites, arquivos ou acoes reais ao OpenCode.",
                   {"pedido": types.Schema(type="STRING", description="Pedido completo do usuario")}),
        ])
    ]


_modulo_email = None


def _modulo_gerenciador():
    global _modulo_email
    if _modulo_email is not None:
        return _modulo_email
    import importlib.util

    caminho = os.path.join(PASTA_BASE, "meu_projeto_ia 02", "gerenciador_emails.py")
    spec = importlib.util.spec_from_file_location("gerenciador_emails", caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    _modulo_email = modulo
    return modulo


CONFIRMACOES_NECESSARIAS = 2
JANELA_CONFIRMACAO = 90.0
PALAVRAS_CONFIRMACAO = ("confirmar", "confirmo", "sim", "pode", "pode fazer", "autorizo", "deixo")
PALAVRAS_CANCELAMENTO = ("cancelar", "cancela", "nao", "deixa pra la", "desisto", "parar")
PALAVRAS_NEUTRAS = {
    "sim", "pode", "fazer", "confirmar", "confirmo", "autorizo", "deixo", "claro",
    "ok", "tudo", "bem", "ta", "esta", "tenho", "certeza", "com", "favor", "senhor",
    "e", "ja", "isso", "isto", "aquilo", "agora", "mesmo",
}

ACOES_CRITICAS = {"excluir_email", "enviar_email"}
acao_pendente = {
    "nome": None,
    "argumentos": None,
    "descricao": None,
    "expira": 0.0,
    "confirmacoes": 0,
}
trava_confirmacao = threading.Lock()

def precisa_confirmacao(texto):
    """Detecta qualquer intenção de alterar, apagar, mover ou enviar algo."""
    t = normalizar(texto)
    return bool(re.search(
        r"\b(apag\w*|delet\w*|exclu\w*|remov\w*|edit\w*|alter\w*|modific\w*|"
        r"reescrev\w*|substitu\w*|sobrescrev\w*|mov\w*|renome\w*|envi\w*|"
        r"format\w*|deslig\w*|reinici\w*|limp\w*|esvazi\w*|zer\w*|destru\w*|elimin\w*)\b",
        t,
    ))


def descricao_acao(nome, argumentos):
    if nome == "excluir_email":
        return f"excluir o e-mail ID {argumentos.get('id_email')}"
    if nome == "enviar_email":
        return f"enviar e-mail para {argumentos.get('destinatario')}"
    return f"executar o pedido: '{argumentos.get('pedido', '')}'"


def registrar_pendencia(nome, argumentos, descricao):
    """Arma a ação, mas não executa: o Senhor precisa confirmar duas vezes."""
    with trava_confirmacao:
        acao_pendente.update(
            nome=nome,
            argumentos=argumentos,
            descricao=descricao,
            expira=time.time() + JANELA_CONFIRMACAO,
            confirmacoes=0,
        )
    return (
        f"CONFIRMACAO_NECESSARIA (1 de {CONFIRMACOES_NECESSARIAS}): Pergunte ao Senhor "
        f"se ele autoriza {descricao}. Não execute nada ainda: ele precisa confirmar duas vezes."
    )


def _executar_pendente(nome, argumentos):
    if nome == "excluir_email":
        modulo = _modulo_gerenciador()
        return modulo.excluir_email(str(argumentos.get("id_email") or ""))
    if nome == "enviar_email":
        modulo = _modulo_gerenciador()
        return modulo.enviar_email(
            argumentos.get("destinatario", ""),
            argumentos.get("assunto", ""),
            argumentos.get("corpo", ""),
        )
    return chamar_opencode(str(argumentos.get("pedido", "")))


def classificar_confirmacao(texto):
    """Entende 'confirmar', 'sim', 'sim, pode fazer', 'não, cancela' e afins."""
    t = re.sub(r"[.,;:!?]", " ", normalizar(texto))
    t = " ".join(t.split())
    if not t:
        return ""
    if t in PALAVRAS_CANCELAMENTO:
        return "cancelar"
    if t in PALAVRAS_CONFIRMACAO:
        return "confirmar"
    palavras = t.split()
    if len(palavras) > 6:
        return ""
    # Negação só vale quando a frase inteira é negação: "não sei" não cancela.
    negativas = {"nao", "nunca", "cancela", "cancelar", "desisto", "para", "pare", "deixa", "pra", "la"}
    if palavras[0] in negativas:
        if all(p in PALAVRAS_NEUTRAS or p in negativas for p in palavras):
            return "cancelar"
    if any(p in ("cancela", "cancelar", "desisto") for p in palavras):
        return "cancelar"
    # Só aceita como confirmação se a frase inteira for de confirmação.
    if not all(p in PALAVRAS_NEUTRAS for p in palavras):
        return ""
    if "confirmar" in palavras or "confirmo" in palavras or "certeza" in palavras:
        return "confirmar"
    if palavras[0] in ("sim", "pode", "autorizo", "deixo", "claro", "ok"):
        return "confirmar"
    return ""


def avancar_confirmacao(texto):
    """Dupla confirmação: a primeira arma de novo, a segunda executa de fato."""
    with trava_confirmacao:
        if not acao_pendente["nome"]:
            return False, ""
        if time.time() > acao_pendente["expira"]:
            acao_pendente.update(
                nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
            )
            return False, ""
        classificacao = classificar_confirmacao(texto)
        if classificacao == "cancelar":
            acao_pendente.update(
                nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
            )
            return True, "Ação cancelada, senhor. Nada foi alterado."
        if classificacao != "confirmar":
            return False, ""
        acao_pendente["confirmacoes"] += 1
        if acao_pendente["confirmacoes"] < CONFIRMACOES_NECESSARIAS:
            acao_pendente["expira"] = time.time() + JANELA_CONFIRMACAO
            descricao = acao_pendente["descricao"]
            return True, (
                "Primeira confirmação registrada, senhor. Confirme mais uma vez — esta é a "
                f"segunda e última checagem — para {descricao}."
            )
        nome = acao_pendente["nome"]
        argumentos = acao_pendente["argumentos"]
        acao_pendente.update(
            nome=None, argumentos=None, descricao=None, expira=0.0, confirmacoes=0
        )
    try:
        return True, limpar_resposta(str(_executar_pendente(nome, argumentos)))
    except Exception as erro:
        return True, f"A ação falhou, senhor: {limpar_resposta(str(erro))[:160]}"

def executar_ferramenta(nome, argumentos):
    if nome in ACOES_CRITICAS:
        return registrar_pendencia(nome, argumentos, descricao_acao(nome, argumentos))

    if nome == "delegar_ao_opencode":
        pedido = str(argumentos.get("pedido", ""))
        if precisa_confirmacao(pedido):
            return registrar_pendencia(nome, argumentos, descricao_acao(nome, argumentos))
        pedido_leitura = (
            f"[REGRA: Você pode ler e navegar livremente em qualquer pasta, mas NÃO edite, sobrescreva "
            f"ou apague arquivos existentes.]\n{pedido}"
        )
        return chamar_opencode(pedido_leitura)

    if nome == "noticias":
        return executar_acao("noticias")
    if nome == "ler_emails":
        return ler_emails()
    if nome == "listar_emails":
        modulo = _modulo_gerenciador()
        return modulo.listar_emails(int(argumentos.get("limite") or 10), argumentos.get("filtro") or None)
    if nome == "ler_conteudo_email":
        modulo = _modulo_gerenciador()
        return modulo.ler_conteudo_email(str(argumentos.get("id_email") or ""))
    if nome == "marcar_como_lido":
        modulo = _modulo_gerenciador()
        return modulo.marcar_como_lido(str(argumentos.get("id_email") or ""))
    return "Ação não reconhecida, senhor."


def ferramentas_openai():
    """As mesmas ferramentas da HUD no formato aceito pelo litellm/Groq."""
    def func(nome, descricao, parametros=None):
        return {
            "type": "function",
            "function": {
                "name": nome,
                "description": descricao,
                "parameters": {
                    "type": "object",
                    "properties": parametros or {},
                    "required": list(parametros or {}),
                },
            },
        }

    return [
        func("noticias", "Busca as noticias mais recentes do Brasil, mundo, tecnologia e Ceara."),
        func("ler_emails", "Le os ultimos e-mails da caixa de entrada, somente leitura."),
        func("listar_emails", "Lista e-mails da caixa de entrada com remetente, assunto e data.",
             {"limite": {"type": "integer", "description": "Quantidade maxima de e-mails (padrao 10)"},
              "filtro": {"type": "string", "description": "Filtro opcional de busca"}}),
        func("ler_conteudo_email", "Le o conteudo completo de um e-mail especifico.",
             {"id_email": {"type": "string", "description": "Id do e-mail"}}),
        func("marcar_como_lido", "Marca um e-mail da caixa de entrada como lido.",
             {"id_email": {"type": "string", "description": "Id do e-mail"}}),
        func("excluir_email", "Move um e-mail para a lixeira.",
             {"id_email": {"type": "string", "description": "Id do e-mail"}}),
        func("enviar_email", "Envia um e-mail.",
             {"destinatario": {"type": "string", "description": "Endereco de e-mail do destinatario"},
              "assunto": {"type": "string", "description": "Assunto do e-mail"},
              "corpo": {"type": "string", "description": "Corpo do e-mail"}}),
        func("delegar_ao_opencode", "Delega codigo, sites, arquivos ou acoes reais ao OpenCode.",
             {"pedido": {"type": "string", "description": "Pedido completo do usuario"}}),
    ]


def evento_frase_json(frase):
    definir_status("FALANDO")
    return json.dumps(
        {"tipo": "frase", "texto": frase, "audio": agendar_tts(frase)}, ensure_ascii=False
    ) + "\n"


def evento_fim_json(resposta):
    if "Gravacao" in tempos_etapas:
        inicio = tempos_etapas.get("_ia_inicio")
        if inicio:
            tempos_etapas["IA"] = round(time.time() - inicio, 2)
        print(
            f"[TIMER] Gravacao: {tempos_etapas.get('Gravacao', 0)}s | "
            f"Transcricao: {tempos_etapas.get('Transcricao', 0)}s | "
            f"IA: {tempos_etapas.get('IA', 0)}s | "
            f"TTS: {tempos_etapas.get('TTS', 0)}s",
            flush=True,
        )
    return json.dumps({"tipo": "fim", "resposta": resposta}, ensure_ascii=False) + "\n"


def _dict_chamada(chamada):
    """Converte um tool_call do litellm para dicionário de mensagem assistente."""
    try:
        return chamada.model_dump()
    except Exception:
        return {
            "id": getattr(chamada, "id", "") or "call_0",
            "type": "function",
            "function": {
                "name": chamada.function.name,
                "arguments": chamada.function.arguments,
            },
        }


def gerar_groq(mensagens, texto):
    """Nucleo principal: SDK oficial da Groq, chamada direta com timeout de 6 s."""
    if not CHAVE_GROQ:
        raise RuntimeError("GROQ_API_KEY ausente")
    from groq import Groq

    cliente = Groq(api_key=os.getenv("GROQ_API_KEY"))
    conversa = list(mensagens)

    def chamar():
        return cliente.chat.completions.create(
            model=MODELO_GROQ,
            messages=conversa,
            tools=ferramentas_openai(),
            tool_choice="auto",
            temperature=0.5,
            max_tokens=300,
            timeout=6.0,
        )

    for _ in range(3):
        resposta = chamar()
        mensagem = resposta.choices[0].message
        chamadas = getattr(mensagem, "tool_calls", None) or []
        if chamadas:
            conversa.append({
                "role": "assistant",
                "content": getattr(mensagem, "content", None) or "",
                "tool_calls": [_dict_chamada(c) for c in chamadas],
            })
            for chamada in chamadas:
                try:
                    argumentos = json.loads(chamada.function.arguments or "{}")
                except Exception:
                    argumentos = {}
                resultado = executar_ferramenta(chamada.function.name, argumentos)
                conversa.append({
                    "role": "tool",
                    "tool_call_id": getattr(chamada, "id", "") or "call_0",
                    "content": str(resultado)[:4000],
                })
            continue

        final = limpar_resposta((getattr(mensagem, "content", None) or "").strip())
        if not final:
            final = "Não consegui responder agora, senhor."
        frases, _ = dividir_frases(final)
        for frase in (frases or [final]):
            yield evento_frase_json(frase)
        registrar_historico(texto, final)
        with trava_estado:
            estado["ultima_resposta"] = final
        yield evento_fim_json(final)
        return

    raise RuntimeError("Groq não concluiu a resposta após as ferramentas")


def dividir_frases(texto):
    """Separa frases reais (ignora siglas como J.A.R.V.I.S. ou Sr.) para não picotar o TTS."""
    # Protege siglas com pontos (ex: J.A.R.V.I.S. -> JARVIS)
    limpo = re.sub(r"\b([A-Za-z])\.(?=[A-Za-z]\b|\s|$)", r"\1", texto)
    # Se a resposta toda tiver menos de 220 caracteres, gera 1 único áudio (muito mais rápido)
    if len(limpo.strip()) <= 220:
        return ([limpo.strip()], "") if limpo.strip() else ([], "")
    partes = re.split(r"(?<=[.!?])\s+", limpo.strip())
    return [p.strip() for p in partes if p.strip()], ""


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


def eh_acao(texto):
    t = normalizar(texto)
    if re.search(r"\b(noticias|novidades|manchetes|resumo do dia)\b", t):
        return True
    if re.search(r"\b(ler|leia|lea|listar|mostrar|verificar|checar|veja)\b.{0,40}\b(e-?mails?|caixa de entrada|inbox)\b", t):
        return True
    if re.search(
        r"\b(abra|abre|abrir|crie|criar|edite|editar|apague|apagar|mova|mover|"
        r"organize|organizar|salve|salvar|rode|execute|executar|envie|enviar|delete|deletar)\b",
        t,
    ):
        return True
    return False


def ler_emails():
    """Executa ler_emails.py na pasta do script, onde está o .env com as credenciais."""
    caminho = os.path.join(PASTA_BASE, "meu_projeto_ia 02", "ler_emails.py")
    if not os.path.exists(caminho):
        caminho = os.path.join(PASTA_BASE, "ler_emails.py")
    if not os.path.exists(caminho):
        return "Não encontrei o script de e-mails, senhor."
    try:
        resultado = subprocess.run(
            [sys.executable, caminho],
            cwd=os.path.dirname(caminho),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception as erro:
        return f"Falha ao ler e-mails, senhor: {erro}"

    linhas = [
        l.strip() for l in (resultado.stdout or "").splitlines()
        if l.strip().startswith("De:")
    ][:3]
    if not linhas:
        detalhe = (resultado.stderr or "").strip()[:120]
        return "Não consegui ler seus e-mails, senhor." + (f" {detalhe}" if detalhe else "")
    return "Últimos e-mails, senhor: " + " | ".join(linhas)


def executar_acao(texto):
    """Ações reais: scripts específicos ou OpenCode apenas quando necessário."""
    t = normalizar(texto)

    def rodar(caminho):
        return subprocess.run(
            [sys.executable, caminho],
            cwd=os.path.dirname(caminho) or PASTA_BASE,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

    if re.search(r"\b(noticias|novidades|manchetes|resumo do dia)\b", t):
        resultado = rodar(os.path.join(PASTA_BASE, "noticias.py"))
        linhas = [l.strip() for l in (resultado.stdout or "").splitlines() if re.match(r"^\d+\.", l.strip())]
        if not linhas:
            return "Não consegui buscar notícias agora, senhor."
        return "Cinco destaques, senhor: " + " ".join(linhas[:5])[:420]

    if re.search(r"\be-?mails?\b|\bcaixa de entrada\b|\binbox\b", t):
        return ler_emails()

    return chamar_opencode(texto)


def chamar_rapido(texto):
    """Via ultra-rápida com rodízio automático entre modelos rápidos (nunca trava por limite)."""
    chave_groq = os.getenv("GROQ_API_KEY", "").strip()
    if not chave_groq:
        return chamar_reserva(texto, "sem GROQ_API_KEY")

    with trava_historico:
        ultimas = list(historico)[-6:]
        mensagens = (
            [{"role": "system", "content": prompt_sistema() + "\nResponda em no máximo 2 frases curtas, diretas e naturais para fala."}]
            + ultimas
            + [{"role": "user", "content": texto}]
        )

    # Lista de modelos rápidos da Groq com cotas independentes entre si
    modelos_groq = [
        "llama-3.3-70b-versatile",
        "llama-3.1-8b-instant",
        "qwen/qwen3-32b",
    ]

    ultimo_erro = ""
    for modelo in modelos_groq:
        try:
            pedido = urllib.request.Request(
                "https://groq.com",
                data=json.dumps({
                    "model": modelo,
                    "messages": mensagens,
                    "temperature": 0.6,
                    "max_tokens": 180,
                }).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {chave_groq}",
                    "Content-Type": "application/json",
                    "User-Agent": "JARVIS-HUD/1.0",
                },
            )
            with urllib.request.urlopen(pedido, timeout=6) as resp:
                dados = json.loads(resp.read().decode("utf-8"))
            resposta = limpar_resposta(dados["choices"][0]["message"]["content"])
            registrar_historico(texto, resposta)
            return resposta
        except Exception as erro:
            ultimo_erro = f"{modelo}: {erro}"
            print(f"[Groq] {modelo} indisponível, pulando para o próximo...", flush=True)
            continue

    print(f"[Groq] Todos ocupados ({ultimo_erro}), acionando reserva...", flush=True)
    return chamar_reserva(texto, ultimo_erro)


    def consultar(payload):
        pedido = urllib.request.Request(
            URL_OPENROUTER,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + CHAVE_OPENROUTER,
                "Content-Type": "application/json",
                "HTTP-Referer": f"http://127.0.0.1:{PORTA}",
                "X-Title": "JARVIS HUD",
            },
            method="POST",
        )
        with urllib.request.urlopen(pedido, timeout=20) as resposta_http:
            dados = json.loads(resposta_http.read().decode("utf-8"))
        return (dados.get("choices") or [{}])[0].get("message", {}).get("content") or ""

    payload = {
        "model": MODELO_RAPIDO,
        "messages": mensagens,
        "max_tokens": 600,
        "temperature": 0.6,
    }
    try:
        conteudo = consultar(payload)
        if not conteudo:
            payload["reasoning"] = {"effort": "none"}
            payload["max_tokens"] = 300
            conteudo = consultar(payload)
        if not conteudo:
            raise RuntimeError("resposta sem conteúdo")
        resposta = limpar_resposta(conteudo)
    except Exception as erro:
        return chamar_reserva(texto, f"API direta falhou: {erro}")
    registrar_historico(texto, resposta)
    return resposta


def chamar_opencode(texto):
    """Nucleo local com -c; se falhar ou demorar, cai no OpenRouter."""
    executavel = encontrar_opencode()
    if not executavel:
        return chamar_reserva(texto, "opencode nao encontrado")

    argumentos = [executavel, "run", "-s", SESSAO_HUD, texto]
    opcoes = dict(
        cwd=PASTA_BASE,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=TEMPO_NUCLEO,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        resultado = subprocess.run(argumentos, **opcoes)
    except subprocess.TimeoutExpired:
        return chamar_reserva(texto, "nucleo demorou")
    except OSError:
        opcoes.pop("creationflags", None)
        opcoes["shell"] = True
        try:
            resultado = subprocess.run(subprocess.list2cmdline(argumentos), **opcoes)
        except Exception as erro:
            return chamar_reserva(texto, f"nucleo indisponivel: {erro}")
    except Exception as erro:
        return chamar_reserva(texto, f"nucleo falhou: {erro}")

    if resultado.returncode != 0:
        erro = limpar_resposta(resultado.stderr or "")[:120]
        return chamar_reserva(texto, erro or "falha do nucleo")
    return (resultado.stdout or "").strip() or "Tarefa concluida, senhor."


def gerar_audio(texto):
    """Gera o MP3 com edge-tts limpo e devolve o nome do arquivo."""
    nome = f"resposta_{uuid.uuid4().hex}.mp3"
    caminho = os.path.join(PASTA_AUDIO, nome)

    async def gerar():
        communicate = edge_tts.Communicate(texto, VOZ, pitch=PITCH, rate=RATE)
        await communicate.save(caminho)

    asyncio.run(gerar())

    antigos = sorted(
        (os.path.join(PASTA_AUDIO, f) for f in os.listdir(PASTA_AUDIO) if f.endswith(".mp3")),
        key=os.path.getmtime,
        reverse=True,
    )
    for arquivo in antigos[8:]:
        try:
            os.remove(arquivo)
        except OSError:
            pass
    return nome


@app.route("/")
def index():
    return HTML.replace("__TOKEN__", TOKEN_HUD)


@app.route("/api/telemetria")
def telemetria():
    memoria = psutil.virtual_memory()
    bateria = psutil.sensors_battery()
    with trava_estado:
        status = estado["status"]
    agora = datetime.now()
    return jsonify(
        status=status,
        cpu=round(psutil.cpu_percent(interval=None), 1),
        ram=round(memoria.percent, 1),
        ram_usada=round(memoria.used / (1024 ** 3), 1),
        ram_total=round(memoria.total / (1024 ** 3), 1),
        disco=round(psutil.disk_usage(PASTA_BASE).percent, 1),
        bateria=round(bateria.percent, 1) if bateria else None,
        hora=agora.strftime("%H:%M:%S"),
        data=agora.strftime("%d/%m/%Y"),
        mic_nivel=round(float(mic_diagnostico["nivel"]), 1),
        mic_ativo=bool(mic_diagnostico["ativo"]),
        mic_dispositivo=mic_diagnostico["dispositivo"],
        mic_sem_sinal_seg=round(time.time() - float(mic_diagnostico["ultimo_sinal"]), 1),
    )


_clima_cache = {"dados": None, "atualizado": 0.0}


@app.route("/api/clima")
def clima():
    """Clima de Araripe via wttr.in, com cache de 10 minutos."""
    if time.time() - _clima_cache["atualizado"] < 600 and _clima_cache["dados"]:
        return jsonify(_clima_cache["dados"])
    dados_clima = _clima_cache["dados"] or {}
    try:
        pedido = urllib.request.Request(
            "https://wttr.in/Araripe?format=j1",
            headers={"User-Agent": "JARVIS-HUD/1.0"},
        )
        with urllib.request.urlopen(pedido, timeout=8) as resposta:
            dados = json.loads(resposta.read().decode("utf-8"))
        atual = dados["current_condition"][0]
        descricoes = atual.get("weatherDesc") or []
        dados_clima = {
            "temperatura": atual.get("temp_C"),
            "condicao": descricoes[0].get("value", "") if descricoes else "",
            "vento": atual.get("windspeedKmph"),
            "umidade": atual.get("humidity"),
        }
        _clima_cache.update(dados=dados_clima, atualizado=time.time())
    except Exception:
        pass
    return jsonify(dados_clima)


@app.route("/api/ouvido_ocupado", methods=["POST"])
def api_ouvido_ocupado():
    ouvido_ocupado.set()
    inicio_fala[0] = time.time()
    return jsonify(ok=True)


@app.route("/api/ouvido_livre", methods=["POST"])
def api_ouvido_livre():
    ouvido_ocupado.clear()
    return jsonify(ok=True)


@app.route("/api/escuta", methods=["POST"])
def api_escuta():
    """Controla o ouvido: ligado/desligado e modo wake word x MIC contínuo."""
    dados = request.get_json(silent=True) or {}
    ativo = bool(dados.get("ativo", True))
    modo = bool(dados.get("continuo", False))
    if ativo:
        ouvido_ativo.set()
    else:
        ouvido_ativo.clear()
    if modo:
        modo_continuo.set()
    else:
        modo_continuo.clear()
    modo_atual = "MIC contínuo" if modo else "wake word hey_jarvis"
    print(f"[HUD] Escuta -> {'ligada' if ativo else 'desligada'}, modo {modo_atual}", flush=True)
    return jsonify(ok=True, ativo=ativo, continuo=modo)


@app.route("/api/proximo_comando")
def api_proximo_comando():
    """Entrega ao frontend o comando transcrito pelo ouvido local."""
    try:
        texto = fila_comandos_ui.get_nowait()
        return jsonify(texto=texto)
    except queue.Empty:
        return jsonify(texto=None)


@app.route("/api/status", methods=["POST"])
def api_status():
    dados = request.get_json(silent=True) or {}
    definir_status(str(dados.get("status", "STANDBY"))[:20].upper())
    return jsonify(ok=True)


@app.route("/audio/<path:nome>")
def audio(nome):
    return send_from_directory(PASTA_AUDIO, nome)


@app.route("/api/tts/<chave>")
def tts_stream(chave):
    """Entrega o MP3 gerado pela fila sequencial, sem disk I/O nem concorrência."""
    with trava_tts:
        registrado = tts_estados.get(chave)
    if registrado is None:
        return jsonify(erro="Áudio não encontrado."), 404
    registrado["pronto"].wait(timeout=30)
    if not registrado["dados"]:
        return jsonify(erro="Falha ao gerar áudio."), 500
    return Response(registrado["dados"], mimetype="audio/mpeg")


@app.route("/api/comando", methods=["POST"])
def api_comando():
    dados = request.get_json(silent=True) or {}
    texto = str(dados.get("texto", "")).strip()
    if not texto:
        return jsonify(erro="Comando vazio."), 400

    with trava_estado:
        estado["ultimo_usuario"] = texto
        estado["status"] = "PROCESSANDO"

    tratado, resposta_confirmacao = avancar_confirmacao(texto)
    if tratado:
        registrar_historico(texto, resposta_confirmacao)
        with trava_estado:
            estado["ultima_resposta"] = resposta_confirmacao
            estado["status"] = "FALANDO"
        try:
            nome_audio = gerar_audio(resposta_confirmacao)
            audio_url = f"/audio/{nome_audio}"
        except Exception:
            audio_url = None
        return jsonify(resposta=resposta_confirmacao, audio=audio_url, fonte="confirmacao")

    chave = chave_pergunta(texto)
    if chave in cache_respostas:
        item = cache_respostas[chave]
        with trava_estado:
            estado["ultima_resposta"] = item["resposta"]
            estado["status"] = "FALANDO"
        return jsonify(resposta=item["resposta"], audio=item["audio"], fonte="cache")

    imediata = resposta_local(texto)
    if imediata:
        registrar_historico(texto, imediata)
        nome = falar_local(imediata)
        audio_url = f"/audio/{nome}" if nome else None
        with trava_estado:
            estado["ultima_resposta"] = imediata
            estado["status"] = "FALANDO"
        return jsonify(resposta=imediata, audio=audio_url, fonte="local")

    if eh_acao(texto):
        if precisa_confirmacao(texto):
            mensagem = registrar_pendencia(
                "delegar_ao_opencode", {"pedido": texto}, descricao_acao("delegar_ao_opencode", {"pedido": texto})
            )
            registrar_historico(texto, mensagem)
            with trava_estado:
                estado["ultima_resposta"] = mensagem
                estado["status"] = "FALANDO"
            try:
                nome_audio = gerar_audio(mensagem)
                audio_url = f"/audio/{nome_audio}"
            except Exception:
                audio_url = None
            return jsonify(resposta=mensagem, audio=audio_url, fonte="confirmacao")
        origem = "acao"
        resposta = limpar_resposta(executar_acao(texto))
        registrar_historico(texto, resposta)
    else:
        origem = "rapido"
        resposta = chamar_rapido(texto)
    with trava_estado:
        estado["ultima_resposta"] = resposta

    try:
        nome = gerar_audio(resposta)
    except Exception as exc:
        definir_status("STANDBY")
        return jsonify(resposta=resposta, audio=None, erro=f"Audio falhou: {exc}")

    guardar_cache(chave, resposta, f"/audio/{nome}")
    definir_status("FALANDO")
    return jsonify(resposta=resposta, audio=f"/audio/{nome}", fonte=origem)


@app.route("/api/chat", methods=["POST"])
def api_chat():
    """Bate-papo em streaming: cada frase pronta já vira áudio para a HUD."""
    dados = request.get_json(silent=True) or {}
    texto = str(dados.get("texto", "")).strip()
    if not texto:
        return jsonify(erro="Comando vazio."), 400
    
    tratado, resposta_confirmacao = avancar_confirmacao(texto)
    if tratado:
        with trava_estado:
            estado["ultimo_usuario"] = texto
            estado["ultima_resposta"] = resposta_confirmacao
        registrar_historico(texto, resposta_confirmacao)
        return Response(
            evento_frase_json(resposta_confirmacao) + evento_fim_json(resposta_confirmacao),
            mimetype="application/x-ndjson",
        )
    with trava_estado:
        estado["ultimo_usuario"] = texto
        estado["status"] = "PROCESSANDO"
    tempos_etapas.clear()
    tempos_etapas["_ia_inicio"] = time.time()

    @stream_with_context
    def gerar():
        # Respostas locais e cache saem na hora, sem ir à internet.
        imediata = resposta_local(texto)
        if not imediata:
            chave_cache = chave_pergunta(texto)
            if chave_cache in cache_respostas:
                imediata = cache_respostas[chave_cache]["resposta"]
        if imediata:
            registrar_historico(texto, imediata)
            with trava_estado:
                estado["ultima_resposta"] = imediata
            yield json.dumps(
                {"tipo": "frase", "texto": imediata, "audio": agendar_tts(imediata)},
                ensure_ascii=False,
            ) + "\n"
            yield evento_fim_json(imediata)
            return

        if False and CHAVE_GROQ:
            mensagens = [{"role": "system", "content": prompt_sistema()}]
            with trava_historico:
                for item in historico:
                    papel = "assistant" if item["role"] == "assistant" else "user"
                    mensagens.append({"role": papel, "content": item["content"]})
            mensagens.append({"role": "user", "content": texto})
            emitiu = [False]
            try:
                for linha in gerar_groq(mensagens, texto):
                    emitiu[0] = True
                    yield linha
                return
            except Exception as erro:
                print(f"[Groq] falhou: {erro}", flush=True)
                if emitiu[0]:
                    final = limpar_resposta(chamar_rapido(texto))
                    registrar_historico(texto, final)
                    yield evento_frase_json(final)
                    yield evento_fim_json(final)
                    return
                # Nada foi dito ainda: segue para o Gemini na cascata.

        from google.genai import types

        conteudos = []
        with trava_historico:
            for item in historico:
                papel = "model" if item["role"] == "assistant" else "user"
                conteudos.append(types.Content(role=papel, parts=[types.Part(text=item["content"])]))
        conteudos.append(types.Content(role="user", parts=[types.Part(text=texto)]))

        configuracao = types.GenerateContentConfig(
            system_instruction=prompt_sistema(),
            tools=ferramentas_gemini() if eh_acao(texto) else None,
            max_output_tokens=120,
            temperature=0.4,
            thinking_config=types.ThinkingConfig(thinking_level="minimal"),
        )
        resposta_completa = ""
        resto = ""
        chamadas = []

        def evento_frase(frase):
            definir_status("FALANDO")
            audio_url = agendar_tts(frase)
            return {"tipo": "frase", "texto": frase, "audio": audio_url}

        cliente = cliente_gemini()
        fluxo = None
        for modelo in modelos_gemini():
            if cliente is None:
                break
            try:
                fluxo = cliente.models.generate_content_stream(
                    model=modelo, contents=conteudos, config=configuracao
                )
                break
            except Exception as erro:
                print(f"[Gemini] modelo {modelo} indisponível: {erro}", flush=True)
        try:
            if fluxo is None:
                raise RuntimeError("nenhum modelo Gemini disponível")
            for pedaco in fluxo:
                if not pedaco.candidates:
                    continue
                for parte in pedaco.candidates[0].content.parts:
                    chamada = getattr(parte, "function_call", None)
                    if chamada:
                        chamadas.append((chamada.name, dict(chamada.args or {})))
                    if parte.text:
                        resposta_completa += parte.text
                        prontas, resto = dividir_frases(resto + parte.text)
                        for frase in prontas:
                            yield json.dumps(evento_frase(frase), ensure_ascii=False) + "\n"

            if chamadas:
                for nome, argumentos in chamadas:
                    resultado = executar_ferramenta(nome, argumentos)
                    conteudos.append(types.Content(
                        role="user",
                        parts=[types.Part(text=f"Resultado da ferramenta {nome}: {resultado}")],
                    ))
                final = None
                for modelo in modelos_gemini():
                    try:
                        final = cliente_gemini().models.generate_content(
                            model=modelo, contents=conteudos, config=configuracao
                        )
                        break
                    except Exception as erro:
                        print(f"[Gemini] modelo {modelo} falhou na continuação: {erro}", flush=True)
                if final is None:
                    raise RuntimeError("nenhum modelo Gemini disponível na continuação")
                texto_final = final.text or ""
                resposta_completa += " " + texto_final
                prontas, resto = dividir_frases(resto + texto_final)
                for frase in prontas:
                    yield json.dumps(evento_frase(frase), ensure_ascii=False) + "\n"

            if resto.strip():
                yield json.dumps(evento_frase(resto.strip()), ensure_ascii=False) + "\n"

            if not resposta_completa.strip():
                resposta_completa = "Não consegui responder agora, senhor."
                yield json.dumps(evento_frase(resposta_completa), ensure_ascii=False) + "\n"

            resposta_final = limpar_resposta(resposta_completa)
            registrar_historico(texto, resposta_final)
            with trava_estado:
                estado["ultima_resposta"] = resposta_final
                print(f"[T3-GEMINI] {time.time() - tempos_etapas['_ia_inicio']:.2f}s", flush=True)
            yield json.dumps({"tipo": "fim", "resposta": resposta_final}, ensure_ascii=False) + "\n"
        except Exception as erro:
            print(f"[Gemini] {erro}", flush=True)
            resposta_final = limpar_resposta(chamar_rapido(texto))
            registrar_historico(texto, resposta_final)
            yield json.dumps(evento_frase(resposta_final), ensure_ascii=False) + "\n"
            yield json.dumps({"tipo": "fim", "resposta": resposta_final}, ensure_ascii=False) + "\n"

    return Response(gerar(), mimetype="application/x-ndjson")


HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="jarvis-token" content="__TOKEN__">
<title>J.A.R.V.I.S. // HUD</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700&family=Share+Tech+Mono&display=swap');
:root{
  --bg:#030811; --cyan:#00f0ff; --accent:#00f0ff; --dim:#0a1a2f; --txt:#9fd8e8;
  --font:'Share Tech Mono','Consolas',monospace; --display:'Orbitron','Consolas',monospace;
  --glow-cyan:#00f0ff; --glow-gold:#ffd700; --glow-intensity:0.8;
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100vh;max-height:100vh;overflow:hidden;color:var(--txt);font-family:var(--font);
  background-color:var(--bg);
  background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='56' height='48' viewBox='0 0 56 48'%3E%3Cpath d='M14 0h28l14 24-14 24H14L0 24z' fill='none' stroke='%2300f0ff' stroke-opacity='.06' stroke-width='1'/%3E%3C/svg%3E"),
                    radial-gradient(ellipse at 50% 42%,rgba(0,80,120,.20),transparent 62%);
  background-size:56px 48px,100% 100%}
body[data-status="OUVINDO"]{--accent:#00ff88}
body[data-status="PROCESSANDO"]{--accent:#ffb700}
body[data-status="TRANSCREVENDO"]{--accent:#b98cff}
body[data-status="TRANSCREVENDO"] .status,body[data-status="TRANSCREVENDO"] .state{
  color:#c9a3ff;border-color:#00f0ff;animation:transcrevendo .5s ease-in-out infinite alternate}
@keyframes transcrevendo{
  from{color:#c9a3ff;box-shadow:0 0 8px rgba(0,240,255,.3) inset,0 0 10px rgba(185,140,255,.4)}
  to{color:#00f0ff;box-shadow:0 0 18px rgba(0,240,255,.6) inset,0 0 26px rgba(0,240,255,.7)}
}
body::before{content:'';position:fixed;inset:0;pointer-events:none;z-index:9;
  background:repeating-linear-gradient(0deg,rgba(0,240,255,.025) 0 1px,transparent 1px 4px);
  opacity:.55}
body::after{content:'';position:fixed;inset:0;pointer-events:none;z-index:8;
  background:radial-gradient(ellipse at 50% 45%,transparent 30%,rgba(0,0,0,.75) 100%)}
.hud{height:100vh;max-height:100vh;min-height:0;display:grid;grid-template-rows:auto minmax(0,1fr) auto;gap:8px;padding:10px 16px 28px}
header{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid rgba(0,240,255,.22);
  padding-bottom:8px;letter-spacing:2px}
.brand{font-family:var(--display);font-size:19px;color:var(--cyan);text-shadow:0 0 14px rgba(0,240,255,.55)}
.brand span{font-family:var(--font);font-size:11px;color:#4f8798;letter-spacing:3px}
.status{font-family:var(--display);font-size:12px;padding:6px 16px;border:1px solid var(--cyan);
  color:var(--cyan);letter-spacing:3px;box-shadow:0 0 18px rgba(0,240,255,.3) inset,0 0 25px rgba(0,240,255,.2);
  position:relative;}
.status::after{
  content:'';position:absolute;inset:0;border:1px solid var(--cyan);border-radius:3px;
  pointer-events:none;opacity:.6;animation:neonPulse 2s ease-in-out infinite alternate;}
@keyframes neonPulse{from{box-shadow:0 0 10px rgba(0,240,255,.2);}to{box-shadow:0 0 25px rgba(0,240,255,.5);}}
main{display:grid;grid-template-columns:230px 1fr 230px;gap:12px;min-height:0}
.panel{border:1px solid rgba(0,240,255,.25);background:linear-gradient(160deg,rgba(0,240,255,.06),transparent 55%);
  padding:16px;display:flex;flex-direction:column;gap:18px;clip-path:polygon(0 0,100% 0,100% 96%,94% 100%,0 100%);
  box-shadow:0 0 25px rgba(0,240,255,.18),0 0 10px rgba(255,215,0,.1);position:relative;}
.panel::before{
  content:'';position:absolute;top:0;left:0;right:0;height:1px;background:linear-gradient(90deg,var(--cyan),transparent);
  pointer-events:none;opacity:.8;}
.label{font-size:10px;letter-spacing:3px;color:#4f8798;border-bottom:1px solid rgba(0,240,255,.18);padding-bottom:7px}
.clock{font-family:var(--display);font-size:29px;color:var(--cyan);text-shadow:0 0 22px rgba(0,240,255,.5),0 0 35px rgba(0,240,255,.3)}
.date{font-size:12px;color:#6aa9bb;letter-spacing:2px;margin-top:-13px}
.metric{font-size:11px;letter-spacing:2px}
.metric b{float:right;color:var(--cyan);font-weight:normal}
.bar{height:6px;background:rgba(0,240,255,.12);margin-top:7px;overflow:hidden;box-shadow:0 0 8px rgba(0,240,255,.2) inset}
.bar i{display:block;height:100%;width:0;background:var(--cyan);box-shadow:0 0 12px var(--cyan),0 0 6px var(--cyan);transition:width .4s}
.sys{margin-top:auto;font-size:10px;color:#3d6f80;letter-spacing:2px;line-height:1.9}
.state{font-family:var(--display);font-size:17px;color:var(--cyan);letter-spacing:3px;text-shadow:0 0 18px rgba(0,240,255,.6),0 0 28px rgba(0,240,255,.4)}
.log{font-size:11px;line-height:1.9;color:#5b93a5;word-break:break-word;max-height:190px;overflow:hidden}
.log span{color:var(--cyan)}
.core{position:relative;min-height:0;display:flex;align-items:center;justify-content:center;height:310px;}
#reator{width:100%;height:100%;display:block}
.core-label{position:absolute;bottom:4px;left:50%;transform:translateX(-50%);font-size:10px;
  letter-spacing:5px;color:#4f8798;white-space:nowrap}
footer{border-top:1px solid rgba(0,240,255,.22);padding-top:8px;display:grid;grid-template-rows:auto auto;gap:6px;min-height:0}
.legend{display:grid;grid-template-columns:1fr;gap:4px;overflow:hidden;min-height:0;
  width:100%;max-width:760px;margin:0 auto}
.linha{border-left:2px solid rgba(0,240,255,.35);padding-left:12px;min-width:0}
.linha span{display:block;font-size:9px;letter-spacing:4px;color:#4f8798;margin-bottom:6px}
.linha p{font-size:12px;color:#bfe9f5;line-height:1.4;overflow:hidden;
  display:-webkit-box;-webkit-line-clamp:1;-webkit-box-orient:vertical}
body.expandido .linha p{display:block;-webkit-line-clamp:unset;white-space:pre-wrap}
body.expandido .legend{max-height:170px;overflow:auto;padding-right:6px}
.linha.jarvis span{color:var(--cyan)}
.linha.jarvis b{color:#e8ffff;font-weight:normal}
form{display:flex;gap:8px;height:38px;flex:0 0 auto;
  width:100%;max-width:760px;margin:0 auto}
button,input{font-family:var(--font);background:rgba(0,240,255,.05);color:var(--cyan);
  border:1px solid rgba(0,240,255,.35);padding:0 18px;letter-spacing:2px;font-size:12px;outline:none}
button{cursor:pointer;transition:all .2s}
button:hover{background:rgba(0,240,255,.22);box-shadow:0 0 22px rgba(0,240,255,.35)}
button.ativo{background:rgba(0,240,255,.28);box-shadow:0 0 16px rgba(0,240,255,.4)}
button:focus-visible{outline:2px solid var(--gold);outline-offset:2px}
input{flex:1;padding-left:14px;color:#dff9ff}
input::placeholder{color:#3d6f80}
body[data-status="OUVINDO"] .status,body[data-status="OUVINDO"] .state{color:#ffb84d;border-color:#ffb84d}
body[data-status="PROCESSANDO"] .status,body[data-status="PROCESSANDO"] .state{color:#b98cff;border-color:#b98cff}
body[data-status="FALANDO"] .status,body[data-status="FALANDO"] .state{color:#eaffff;text-shadow:0 0 18px var(--accent)}

/* Mark VII — realces dinâmicos e componentes táticos */
.brand,.clock,.status,.state,.linha.jarvis span,.metric b{color:var(--accent)}
.status,.linha,.panel{border-color:var(--accent)}
.brand{text-shadow:0 0 18px var(--accent)}
.clock{text-shadow:0 0 20px var(--accent)}
.bar{height:8px;padding:2px;background:rgba(255,255,255,.04)}
.bar i{display:block;height:100%;width:0;
  background:repeating-linear-gradient(90deg,var(--accent) 0 6px,transparent 6px 9px);
  box-shadow:0 0 8px var(--accent)}
.temperatura{font-family:var(--display);font-size:22px;color:var(--accent)}
.panel{gap:10px;padding:12px;clip-path:polygon(0 0,100% 0,100% 94%,94% 100%,0 100%)}
.protocolos{display:grid;grid-template-columns:1fr 1fr;gap:6px}
button.tatico{font-size:10px;padding:8px 4px;letter-spacing:1px;line-height:1.2;
  background:rgba(0,240,255,.05);border:1px solid var(--accent);color:var(--accent);
  clip-path:polygon(0 0,100% 0,100% 75%,88% 100%,0 100%);
  box-shadow:0 0 8px rgba(0,240,255,.12) inset}
button.tatico:hover{background:rgba(255,255,255,.12);box-shadow:0 0 20px var(--accent),0 0 12px var(--accent) inset,0 0 8px var(--glow-gold) inset}
button.tatico:hover{background:rgba(255,255,255,.10);box-shadow:0 0 14px var(--accent)}
.mini-terminal{font-size:10px;line-height:1.5;color:#7fa6b5;max-height:92px;overflow:hidden;
  border-top:1px solid rgba(0,240,255,.18);padding-top:6px;word-break:break-word}
.mini-terminal b{color:var(--accent);font-weight:normal}

/* Referência Mark VII */
.titulo{font-family:var(--display);font-size:12px;letter-spacing:2px;color:#bfe9f5}
.cabecalho-direito{display:flex;flex-direction:column;align-items:flex-end;font-size:9px;color:#4f8798;letter-spacing:2px}
.cabecalho-direito b{font-size:13px;color:var(--accent);letter-spacing:4px}
.clima-card{display:flex;align-items:center;gap:10px;border:1px solid rgba(0,240,255,.2);
  padding:8px;background:rgba(0,240,255,.03)}
.clima-card svg{width:34px;height:34px;flex:0 0 auto;fill:none;stroke:var(--accent);stroke-width:1.5}
.clima-card div{display:flex;flex-direction:column;line-height:1.35}
.clima-card b{font-family:var(--display);font-size:18px;color:var(--accent)}
.clima-card span,.clima-card small{font-size:9px;color:#7fa6b5;letter-spacing:1px}
.clima-card .local{font-size:8px;color:#4f8798;letter-spacing:2px}
.protocolos{grid-template-columns:1fr;gap:7px}
button.tatico{width:100%;font-size:11px;letter-spacing:2px;padding:7px 4px;
  text-shadow:0 0 8px var(--accent);box-shadow:0 0 8px rgba(0,240,255,.12) inset}
button.tatico:hover{box-shadow:0 0 16px var(--accent),0 0 10px var(--accent) inset}
.core-label{top:4px;bottom:auto}
.chips{position:absolute;bottom:22%;left:50%;transform:translateX(-50%);display:flex;gap:14px;
  font-size:8px;letter-spacing:2px;color:#4f8798;white-space:nowrap}
footer{grid-template-rows:auto auto auto;gap:4px;padding-top:6px;padding-bottom:4px}
.rodape-hora{text-align:center;line-height:1.2}
.rodape-hora b{font-family:var(--display);font-size:14px;color:var(--accent);letter-spacing:3px}
.rodape-hora small{display:block;font-size:8px;color:#6aa9bb;letter-spacing:2px}

/* Impacto neon da referência */
.panel,.clima-card,.status,.mini-terminal,.bar,input,button,button.tatico{
  border:1.5px solid #00f0ff;
  box-shadow:0 0 15px rgba(0,240,255,.35), inset 0 0 10px rgba(0,240,255,.07);
}
.label,.date,.sys,.mini-terminal,.clima-card span,.clima-card small,.chips{color:#a9d8e6}
.sys{background:rgba(0,30,50,.45);padding:8px;position:relative;overflow:hidden;
  clip-path:polygon(0 0,100% 0,100% 80%,92% 100%,0 100%)}
.sys::after{content:'';position:absolute;left:-45%;bottom:0;height:3px;width:45%;
  background:#00f0ff;box-shadow:0 0 12px #00f0ff;animation:varredura 2.6s linear infinite}
@keyframes varredura{to{left:100%}}

/* Acabamento cinematográfico */
.bokeh{position:fixed;inset:0;z-index:0;overflow:hidden;pointer-events:none}
.bokeh i{position:absolute;display:block;border-radius:50%;filter:blur(70px);opacity:.32}
.bokeh i:nth-child(1){width:420px;height:420px;left:8%;top:18%;
  background:radial-gradient(circle,#00e5ff,transparent 70%);animation:deriva1 17s ease-in-out infinite}
.bokeh i:nth-child(2){width:360px;height:360px;right:10%;top:38%;
  background:radial-gradient(circle,#ff9d00,transparent 70%);animation:deriva2 21s ease-in-out infinite}
.bokeh i:nth-child(3){width:300px;height:300px;left:42%;bottom:8%;
  background:radial-gradient(circle,#00ff88,transparent 70%);animation:deriva1 25s ease-in-out infinite reverse}
@keyframes deriva1{50%{transform:translate(90px,60px) scale(1.15)}}
@keyframes deriva2{50%{transform:translate(-80px,-70px) scale(1.1)}}
.hud{position:relative;z-index:1}
.hud::after{content:'';position:absolute;left:0;right:0;top:0;height:2px;pointer-events:none;
  background:linear-gradient(90deg,transparent,var(--accent),transparent);
  box-shadow:0 0 18px var(--accent);opacity:.5;animation:scanhud 7s linear infinite}
@keyframes scanhud{0%{top:0}100%{top:100%}}
.panel,.clima-card,.mini-terminal,.sys{backdrop-filter:blur(8px);
  background:linear-gradient(150deg,rgba(0,40,60,.55),rgba(0,12,24,.28))}
.panel{border-radius:4px}
</style>
</head>
<body data-status="STANDBY">
<div class="bokeh"><i></i><i></i><i></i></div>
<div class="hud">
  <header>
    <div class="brand">hud_jarvis.py</div>
    <div class="titulo">hud_jarvis visualizacao 3D HUD [Mark VII]</div>
    <div class="cabecalho-direito"><span>Ns 45-10</span><b>JARVIS</b></div>
    <div class="status" id="status">STANDBY</div>
  </header>
  <main>
    <aside class="panel">
      <div class="label">TELEMETRIA // AMBIENTE</div>
      <div class="clima-card">
        <svg viewBox="0 0 40 40"><path d="M10 27h18a7 7 0 0 0 1-14 10 10 0 0 0-19 3 6 6 0 0 0 0 11z"/></svg>
        <div>
          <b id="temperatura">-- °C</b>
          <span id="condicao">Carregando...</span>
          <small id="vento">Vento -- km/h</small>
          <small id="umidade">Umidade --%</small>
        </div>
      </div>
      <div class="metric">CPU <b id="cpu_val">0%</b><div class="bar"><i id="cpu_bar"></i></div></div>
      <div class="metric">MEMORIA RAM <b id="ram_val">0%</b><div class="bar"><i id="ram_bar"></i></div></div>
      <div class="metric">DISCO <b id="disco_val">0%</b><div class="bar"><i id="disco_bar"></i></div></div>
      <div class="metric">BATERIA <b id="bateria_val">--</b><div class="bar"><i id="bateria_bar"></i></div></div>
      <div class="sys" id="sys_estado">NUCLEO: ONLINE<br>CANAL: SEGURO<br>MARK VII / HUD<br>SSE: ATIVO</div>
    </aside>
    <section class="core">
      <canvas id="reator"></canvas>
      <div class="core-label">ARC REACTOR // MARK VII</div>
      <div class="chips">STANDBY &nbsp;·&nbsp; LISTENING &nbsp;·&nbsp; PROCESSANDO</div>
    </section>
    <aside class="panel">
      <div class="label">PROTOCOLOS // LOG</div>
      <div class="state" id="estado_texto">STANDBY</div>
      <div class="protocolos">
        <button type="button" class="tatico" data-cmd="faça o resumo do dia">[ RESUMO DO DIA ]</button>
        <button type="button" class="tatico" data-cmd="leia meus e-mails">[ LER E-MAILS ]</button>
        <button type="button" class="tatico" data-cmd="busque as notícias">[ NOTÍCIAS ]</button>
        <button type="button" class="tatico" data-cmd="status do sistema">[ STATUS DO SISTEMA ]</button>
      </div>
      <div class="mini-terminal" id="log"><b>&gt;</b> Sistemas nominais.</div>
      <div class="sys">PROTOCOLO: JARVIS-PT<br>GEMINI LIVE / STREAM<br>FONTE: ANTONIO NEURAL<br>PITCH: -2Hz / RATE: +5%</div>
    </aside>
  </main>
  <footer>
    <div class="rodape-hora"><b id="hora">--:--:--</b><small id="data">--/--/----</small></div>
    <div class="legend">
      <div class="linha"><span>ULTIMA FALA</span><p id="legenda_usuario">—</p></div>
      <div class="linha jarvis"><span>J.A.R.V.I.S.</span><p id="legenda_jarvis"><b>Pronto, senhor.</b></p></div>
    </div>
    <form id="form">
      <button type="button" id="mic">MIC</button>
      <button type="button" id="continuo" title="Escuta contínua">CONTÍNUO</button>
      <button type="button" id="txt" title="Expandir ou recolher o texto completo">TEXTO</button>
      <input id="campo" autocomplete="off" placeholder="Digite um comando ou 'texto completo'...">
      <button type="submit">ENVIAR</button>
    </form>
  </footer>
</div>
<script>
// Token local da sessao: toda escrita exige este cabecalho (impede CSRF de outro site).
const JARVIS_TOKEN=(document.querySelector('meta[name="jarvis-token"]')||{}).content||'';
const fetchOriginal=window.fetch.bind(window);
window.fetch=(entrada,opcoes)=>{
  const cfg=Object.assign({},opcoes||{});
  cfg.headers=Object.assign({},cfg.headers||{});
  cfg.headers['X-Jarvis-Token']=JARVIS_TOKEN;
  return fetchOriginal(entrada,cfg);
};
const canvas=document.getElementById('reator'), g=canvas.getContext('2d');
const audio=new Audio(); audio.preload='auto';
let actx=null, analyser=null, dados=null, W=0,H=0,cx=0,cy=0,R=0,energia=0,freqData=null;

function redimensionar(){
  const r=canvas.getBoundingClientRect(), dpr=window.devicePixelRatio||1;
  canvas.width=Math.max(1,Math.floor(r.width*dpr));
  canvas.height=Math.max(1,Math.floor(r.height*dpr));
  g.setTransform(dpr,0,0,dpr,0,0);
  W=r.width;H=r.height;cx=W/2;cy=H/2;R=Math.min(W,H)*0.33;
}
window.addEventListener('resize',redimensionar); redimensionar();

function garantirAudio(){
  if(!actx){
    actx=new (window.AudioContext||window.webkitAudioContext)();
    analyser=actx.createAnalyser();
    analyser.fftSize=256;
    analyser.smoothingTimeConstant=0.7;
    dados=new Uint8Array(analyser.frequencyBinCount);
    freqData=new Uint8Array(analyser.frequencyBinCount);
    const fonte=actx.createMediaElementSource(audio);
    fonte.connect(analyser); analyser.connect(actx.destination);
  }
  if(actx.state==='suspended') actx.resume();
}

function beep(freq=880,dur=0.05){
  try{
    if(!actx) return;
    const osc=actx.createOscillator(), ganho=actx.createGain();
    osc.type='square'; osc.frequency.value=freq;
    ganho.gain.value=0.018;
    osc.connect(ganho); ganho.connect(actx.destination);
    osc.start(); osc.stop(actx.currentTime+dur);
  }catch(e){}
}

// Cores aprimoradas: ciano neon e dourado arc
const CORES={STANDBY:[0,240,255,1],OUVINDO:[0,255,136,1],PROCESSANDO:[255,183,0,1],TRANSCREVENDO:[185,140,255,1],FALANDO:[235,255,255,1]};
const PONTOS=[];
for(let i=0;i<380;i++){
  const y=1-(i/379)*2, rr=Math.sqrt(Math.max(0,1-y*y)), th=i*2.399963;
  PONTOS.push([Math.cos(th)*rr,y,Math.sin(th)*rr]);
}
function cor(c,a){return 'rgba('+c[0]+','+c[1]+','+c[2]+','+a+')';}

// --- Novo: equalizador de ondas douradas ---
function desenharEqualizadorOuro(energia){
  const graus = 8;
  const anguloBase = Math.PI / 18;
  for(let i=0; i<graus; i++){
    const ang = i * anguloBase;
    const brilho = Math.min(1, (energia + 0.1) * 0.6);
    const largura = 3 + brilho * 5;
    const altura = 8 + brilho * 12;
    const x = cx + Math.cos(ang) * (R * 0.7);
    const y = cy + Math.sin(ang) * (R * 0.7);
    g.strokeStyle = `rgba(255,215,0,${0.4 + brilho * 0.6})`;
    g.lineWidth = 2;
    g.beginPath();
    g.moveTo(x - largura/2, y - altura/2);
    g.lineTo(x + largura/2, y - altura/2);
    g.stroke();
  }
}

function desenharArcosSegmentados(t){
  const status = document.body.dataset.status || 'STANDBY';
  const cores = {STANDBY:[0,240,255], OUVINDO:[0,255,136], PROCESSANDO:[255,183,0], TRANSCREVENDO:[185,140,255], FALANDO:[235,255,255]};
  const c = cores[status] || cores.STANDBY;
  const gold = [255, 215, 0];
  
  // Arco externo ciano neon
  g.strokeStyle = `rgba(${c[0]},${c[1]},${c[2]},0.7)`;
  g.lineWidth = 3;
  g.beginPath();
  g.arc(cx, cy, R * 0.92, 0, Math.PI * 2);
  g.stroke();
  
  // Arcos segmentados internos dourados
  const segmentos = 8;
  for (let s = 0; s < segmentos; s++) {
    const angInicial = (s / segmentos) * Math.PI * 2 - t * 0.15;
    const angFinal = ((s + 1) / segmentos) * Math.PI * 2 - t * 0.15;
    const progresso = Math.sin(t * 2 + s) * 0.3 + 0.7; // pulsação
    
    g.strokeStyle = `rgba(${gold[0]},${gold[1]},${gold[2]}, ${0.4 + progresso * 0.4})`;
    g.lineWidth = 2 + progresso * 1.5;
    g.beginPath();
    g.arc(cx, cy, R * (0.5 + s * 0.08), angInicial, angFinal);
    g.stroke();
    
    // Detalhes menores no arco dourado
    for (let d = 0; d < 4; d++) {
      const desloc = (d + 1) * (Math.PI / 8);
      const x1 = cx + Math.cos(angInicial + desloc) * R * 0.5;
      const y1 = cy + Math.sin(angInicial + desloc) * R * 0.5;
      const x2 = cx + Math.cos(angFinal - desloc) * R * 0.5;
      const y2 = cy + Math.sin(angFinal - desloc) * R * 0.5;
      g.strokeStyle = `rgba(${gold[0]},${gold[1]},${gold[2]}, 0.3)`;
      g.lineWidth = 1;
      g.beginPath();
      g.moveTo(x1, y1);
      g.lineTo(x2, y2);
      g.stroke();
    }
  }
}

function desenhar(ts){
  const t=ts/1000;
  const c=CORES[document.body.dataset.status]||CORES.STANDBY;
  g.clearRect(0,0,W,H);
  let vals=null;
  if(analyser && !audio.paused && !audio.ended){ analyser.getByteFrequencyData(dados); vals=dados; }
  let medio=0;
  if(vals){ for(let i=0;i<vals.length;i++) medio+=vals[i]; medio/=(vals.length*255); }
  const alvo=vals?medio:(0.16+0.05*Math.sin(t*1.4));
  energia+=(alvo-energia)*0.14;

  // Eixo cruzado
  g.strokeStyle=cor(c,0.06);g.lineWidth=1;
  g.beginPath();g.moveTo(cx-R*1.7,cy);g.lineTo(cx+R*1.7,cy);
  g.moveTo(cx,cy-R*1.7);g.lineTo(cx,cy+R*1.7);g.stroke();

  const N=96;
  for(let k=0;k<N;k++){
    const ang=(k/N)*Math.PI*2-t*0.09;
    const v=vals?vals[Math.floor(k*vals.length/N)]/255:(0.12+0.07*Math.sin(t*2.1+k*0.33));
    const r0=R*0.98, len=7+v*R*(0.45+energia*0.4);
    g.strokeStyle=cor(c,0.18+v*0.8);g.lineWidth=2;
    g.beginPath();
    g.moveTo(cx+Math.cos(ang)*r0,cy+Math.sin(ang)*r0);
    g.lineTo(cx+Math.cos(ang)*(r0+len),cy+Math.sin(ang)*(r0+len));
    g.stroke();
  }

  for(let i=0;i<4;i++){
    const rr=R*(0.58+i*0.12), dir=i%2?-1:1, ini=t*(0.28+i*0.13)*dir;
    g.strokeStyle=cor(c,0.55-i*0.09);g.lineWidth=1.6;
    g.beginPath();g.arc(cx,cy,rr,ini,ini+Math.PI*(0.75+i*0.16));g.stroke();
    for(let k=0;k<24;k++){
      const a=k*Math.PI/12, l=k%6===0?9:4;
      g.strokeStyle=cor(c,k%6===0?0.5:0.18);g.lineWidth=1;
      g.beginPath();
      g.moveTo(cx+Math.cos(a)*rr,cy+Math.sin(a)*rr);
      g.lineTo(cx+Math.cos(a)*(rr+l),cy+Math.sin(a)*(rr+l));
      g.stroke();
    }
  }

  // Arcos grossos segmentados: ciano e dourado com brilho
  g.save();
  g.shadowBlur=20;
  for(let i=0;i<2;i++){
    g.shadowColor=i?'#ff9d00':'#00f0ff';
    g.strokeStyle=i?'rgba(255,157,0,0.92)':'rgba(0,240,255,0.95)';
    g.lineWidth=6;
    g.setLineDash([R*0.17,R*0.07]);
    const ini=t*(i?-0.34:0.30);
    g.beginPath();g.arc(cx,cy,R*(0.74+i*0.15),ini,ini+Math.PI*1.3);g.stroke();
  }
  g.restore();
  g.setLineDash([]);

  // Quatro equalizadores dourados nos pontos cardeais
  const cardeais=[[0,-1],[1,0],[0,1],[-1,0]];
  g.save();g.shadowBlur=20;g.shadowColor='#ff9d00';g.fillStyle='rgba(255,157,0,0.92)';
  for(let j=0;j<4;j++){
    const ux=cardeais[j][0], uy=cardeais[j][1];
    const bx=cx+ux*R*1.16, by=cy+uy*R*1.16;
    for(let k=-3;k<=3;k++){
      const indice=Math.abs(k*5+20)%Math.max(1,vals?vals.length:1);
      const amp=vals?vals[indice]/255:(0.32+0.24*Math.sin(t*3+k*0.55));
      const alt=4+amp*24;
      if(ux===0) g.fillRect(bx+k*5-1.5,by-alt/2,3,alt);
      else g.fillRect(bx-alt/2,by+k*5-1.5,alt,3);
    }
  }
  g.restore();

  // Grade radial sutil dentro do reator
  g.strokeStyle=cor(c,0.05);g.lineWidth=1;
  for(let i=0;i<12;i++){
    const ang=i*Math.PI/6+t*0.03;
    g.beginPath();
    g.moveTo(cx+Math.cos(ang)*R*0.24,cy+Math.sin(ang)*R*0.24);
    g.lineTo(cx+Math.cos(ang)*R*0.86,cy+Math.sin(ang)*R*0.86);
    g.stroke();
  }

  const a=t*0.28, ca=Math.cos(a), sa=Math.sin(a);
  for(const p of PONTOS){
    const x=p[0]*ca-p[2]*sa, z=p[0]*sa+p[2]*ca;
    const y=p[1]*Math.cos(0.35)-z*Math.sin(0.35), z2=p[1]*Math.sin(0.35)+z*Math.cos(0.35);
    const esc=2.6/(2.6+z2), sx=cx+x*R*0.46*esc, sy=cy+y*R*0.46*esc;
    const brilho=Math.max(0.12,(z2+1)/2);
    g.fillStyle=cor(c,0.12+brilho*0.55);
    g.fillRect(sx,sy,1.5+brilho,1.5+brilho);
  }

  const raio=R*0.30*(1+energia*0.25);
  g.save();g.shadowBlur=28;g.shadowColor=cor(c,0.9);
  const grad=g.createRadialGradient(cx,cy,1,cx,cy,raio);
  grad.addColorStop(0,'rgba(255,255,255,.95)');
  grad.addColorStop(0.18,cor(c,0.85));
  grad.addColorStop(0.55,cor(c,0.35));
  grad.addColorStop(1,cor(c,0));
  g.fillStyle=grad;g.beginPath();g.arc(cx,cy,raio,0,Math.PI*2);g.fill();
  g.restore();
  g.save();g.translate(cx,cy);g.rotate(-t*0.6);
  g.strokeStyle=cor(c,0.5);g.lineWidth=1.5;g.setLineDash([R*0.08,R*0.05]);
  g.beginPath();g.arc(0,0,R*0.22,0,Math.PI*2);g.stroke();g.restore();g.setLineDash([]);

  requestAnimationFrame(desenhar);
}
requestAnimationFrame(desenhar);

function postStatus(s){
  document.body.dataset.status=s;
  document.getElementById('status').textContent=s;
  document.getElementById('estado_texto').textContent=s;
  fetch('/api/status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:s})}).catch(()=>{});
}
function logar(txt){
  const el=document.getElementById('log');
  el.innerHTML='<span>&gt;</span> '+txt+'<br>'+el.innerHTML;
}
async function telemetria(){
  try{
    const d=await (await fetch('/api/telemetria')).json();
    document.getElementById('hora').textContent=d.hora;
    document.getElementById('data').textContent=d.data;
    document.getElementById('cpu_val').textContent=d.cpu+'%';
    document.getElementById('ram_val').textContent=d.ram+'%';
    document.getElementById('disco_val').textContent=d.disco+'%';
    document.getElementById('cpu_bar').style.width=d.cpu+'%';
    document.getElementById('ram_bar').style.width=d.ram+'%';
    document.getElementById('disco_bar').style.width=d.disco+'%';
    const bat=document.getElementById('bateria_val');
    bat.textContent=d.bateria===null?'--':d.bateria+'%';
    document.getElementById('bateria_bar').style.width=(d.bateria||0)+'%';
    const sys=document.getElementById('sys_estado');
    if(sys){
      if(!d.mic_ativo) sys.textContent='OUVIDO: INDISPONIVEL';
      else if(d.mic_sem_sinal_seg>20) sys.textContent='MICROFONE SEM SINAL — VERIFIQUE O MUDO';
      else sys.textContent='MIC ATIVO · NIVEL '+Math.round(d.mic_nivel||0);
    }
    if(document.body.dataset.status!==d.status){
      document.body.dataset.status=d.status;
      document.getElementById('status').textContent=d.status;
      document.getElementById('estado_texto').textContent=d.status;
    }
  }catch(e){}
}
setInterval(telemetria,1000);telemetria();
async function clima(){
  try{
    const d=await (await fetch('/api/clima')).json();
    if(d.temperatura!==undefined && d.temperatura!==null)
      document.getElementById('temperatura').textContent=d.temperatura+' °C';
    if(d.condicao) document.getElementById('condicao').textContent=d.condicao;
    if(d.vento!==undefined) document.getElementById('vento').textContent='Vento '+d.vento+' km/h';
    if(d.umidade!==undefined) document.getElementById('umidade').textContent='Umidade '+d.umidade+'%';
  }catch(e){}
}
setInterval(clima,600000);clima();

let filaAudio=[], tocando=false, controleChat=null;

function limparFala(){
  if(controleChat) controleChat.abort();
  try{ speechSynthesis.cancel(); }catch(e){}
  try{ audio.pause(); audio.currentTime=0; }catch(e){}
  filaAudio=[]; tocando=false;
  fetch('/api/ouvido_livre',{method:'POST'}).catch(()=>{});
}
function bargeInLocal(){
  if(tocando || document.body.dataset.status==='FALANDO'){
    limparFala(); postStatus('OUVINDO');
    document.getElementById('legenda_usuario').textContent='Ouvindo...';
  }
}
window.bargeInLocal=bargeInLocal;
window.acordou=()=>{
  postStatus('OUVINDO'); garantirAudio(); beep(1180,0.06);
  document.getElementById('legenda_usuario').textContent='Ouvindo...';
};
window.mostrarStatus=(s)=>{ postStatus(s); };
window.enviarLocal=(texto)=>{ postStatus('OUVINDO'); enviar(texto); };
function marcarFalando(valor){
  ouvidoPythonFalando=valor;
  if(valor) fetch('/api/ouvido_ocupado',{method:'POST'}).catch(()=>{});
  else fetch('/api/ouvido_livre',{method:'POST'}).catch(()=>{});
}
let ouvidoPythonFalando=false;
window.marcarFalando=marcarFalando;
function finalizarFala(pausa){
  tocando=false;
  if(filaAudio.length){ tocarProximo(); return; }
  setTimeout(()=>{
    marcarFalando(false);
    postStatus(escutaContinua?'OUVINDO':'STANDBY');
  }, pausa===undefined?300:pausa);
}
function falarNavegador(texto){
  if(!('speechSynthesis' in window)){ finalizarFala(0); return; }
  const fala=new SpeechSynthesisUtterance(texto);
  fala.lang='pt-BR'; fala.rate=1.15; fala.pitch=0.95;
  fala.onend=()=>finalizarFala(1000);
  fala.onerror=()=>finalizarFala(0);
  speechSynthesis.speak(fala);
}
function tocarProximo(){
  if(tocando || !filaAudio.length) return;
  tocando=true;
  const item=filaAudio.shift();
  postStatus('FALANDO'); marcarFalando(true);
  if(item.audio){
    try{
      audio.src=item.audio;
      const p=audio.play();
      if(p && p.catch) p.catch(()=>{ falarNavegador(item.texto); });
    }catch(e){ falarNavegador(item.texto); }
  }else{
    falarNavegador(item.texto);
  }
}
audio.addEventListener('ended',()=>finalizarFala(300));
audio.addEventListener('error',()=>finalizarFala(0));
window.pararAudioJarvis = function() {
  try {
    audio.pause();
    audio.currentTime = 0;
  } catch (e) {}
  filaAudio.length = 0;
  tocando = false;
  marcarFalando(false);
  postStatus('OUVINDO');
};


async function enviar(texto){
  const cmd=texto.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim();
  if(['texto completo','mostrar texto','ver texto completo','recolher texto'].includes(cmd)){
    alternarTexto(); return;
  }
  document.getElementById('legenda_usuario').textContent=texto;
  document.getElementById('legenda_jarvis').innerHTML='<b>Processando...</b>';
  postStatus('PROCESSANDO'); logar('Comando: '+texto);
  limparFala();
  controleChat=new AbortController();
  let completo='';
  try{
    const r=await fetch('/api/chat',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({texto}),
      signal:controleChat.signal,
    });
    if(!r.ok) throw new Error('Falha no núcleo.');
    const leitor=r.body.getReader(), decodificador=new TextDecoder();
    let buffer='';
    while(true){
      const {done,value}=await leitor.read();
      if(done) break;
      buffer+=decodificador.decode(value,{stream:true});
      let pos;
      while((pos=buffer.indexOf('\n'))>=0){
        const linha=buffer.slice(0,pos).trim(); buffer=buffer.slice(pos+1);
        if(!linha) continue;
        const ev=JSON.parse(linha);
        if(ev.tipo==='frase'){
          completo+=(completo?' ':'')+ev.texto;
          document.getElementById('legenda_jarvis').innerHTML='<b>'+completo+'</b>';
          if(ev.audio) filaAudio.push({texto:ev.texto,audio:ev.audio});
          tocarProximo();
        }else if(ev.tipo==='fim'){
          completo=ev.resposta||completo;
          document.getElementById('legenda_jarvis').innerHTML='<b>'+completo+'</b>';
          logar('via Gemini');
        }else if(ev.tipo==='erro'){
          throw new Error(ev.mensagem||'Falha no Gemini.');
        }
      }
    }
  }catch(e){
    if(e.name==='AbortError') return;
    document.getElementById('legenda_jarvis').innerHTML='<b>'+e.message+'</b>';
    postStatus(escutaContinua?'OUVINDO':'STANDBY');
  }
}
document.getElementById('form').addEventListener('submit',(ev)=>{
  ev.preventDefault(); garantirAudio(); beep(760,0.04);
  const campo=document.getElementById('campo'), texto=campo.value.trim();
  if(!texto)return; campo.value=''; enviar(texto);
});
const mic=document.getElementById('mic'), contBtn=document.getElementById('continuo');
let escutaContinua=false;   // falso = modo wake word ("Jarvis"); verdadeiro = MIC contínuo

function aplicarModoContinuo(valor){
  escutaContinua=valor;
  mic.textContent=escutaContinua?'MIC ●':'MIC';
  mic.title=escutaContinua?'MIC contínuo ativo (clique para exigir a wake word)':'Modo wake word "Jarvis" (clique para MIC contínuo)';
  mic.classList.toggle('ativo',escutaContinua);
  contBtn.classList.toggle('ativo',escutaContinua);
  contBtn.textContent=escutaContinua?'CONTÍNUO ✔':'CONTÍNUO';
  logar(escutaContinua?'MIC contínuo: qualquer fala é transcrita.':'Modo wake word: diga "Jarvis".');
  postStatus('OUVINDO');
  fetch('/api/escuta',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ativo:true, continuo:escutaContinua})}).catch(()=>{});
}
mic.addEventListener('click',()=>{
  garantirAudio(); beep(1180,0.05);
  aplicarModoContinuo(!escutaContinua);
});
contBtn.addEventListener('click',()=>{
  garantirAudio(); beep(1180,0.05);
  aplicarModoContinuo(!escutaContinua);
});
aplicarModoContinuo(false);
const botaoTexto=document.getElementById('txt');
function alternarTexto(){
  const aberto=document.body.classList.toggle('expandido');
  botaoTexto.textContent=aberto?'RECOLHER':'TEXTO';
  botaoTexto.classList.toggle('ativo',aberto);
}
botaoTexto.addEventListener('click',()=>{ beep(720,0.04); alternarTexto(); });
document.querySelectorAll('button.tatico').forEach(b=>{
  b.addEventListener('click',()=>{
    garantirAudio(); beep(980,0.05);
    const cmd=b.dataset.cmd;
    logar('PROTOCOLO: '+cmd);
    document.getElementById('campo').value=cmd;
    enviar(cmd);
  });
});
window.addEventListener('load',()=>{
  fetch('/api/escuta',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ativo:true, continuo:escutaContinua})}).catch(()=>{});
  postStatus('OUVINDO');
});
setInterval(async () => {
  try {
    const r = await fetch('/api/proximo_comando');
    const d = await r.json();
    if (d.texto) { garantirAudio(); enviar(d.texto); }
  } catch (e) {}
}, 300)
</script>
</body>
</html>
"""



# ===== OUVIDO LOCAL: FFmpeg (DirectShow) + openWakeWord + faster-whisper =====

fila_comandos_ui = queue.Queue()


def encontrar_ffmpeg_hud():
    """Localiza o ffmpeg no PATH ou na pasta de pacotes do WinGet."""
    caminho = shutil.which("ffmpeg")
    if caminho:
        return caminho
    base = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages")
    for raiz, _, arquivos in os.walk(base):
        if "ffmpeg.exe" in arquivos:
            return os.path.join(raiz, "ffmpeg.exe")
    return None


def encontrar_microfone_hud(ffmpeg):
    """Lista os dispositivos DirectShow e prefere o grupo de microfones Realtek."""
    if not ffmpeg:
        return None
    try:
        resultado = subprocess.run(
            [ffmpeg, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except Exception as erro:
        print(f"[Ouvido] FFmpeg nao listou dispositivos: {erro}", flush=True)
        return None

    texto = (resultado.stderr or "") + "\n" + (resultado.stdout or "")
    nomes = re.findall(r'"([^"]+)"\s*\(audio\)', texto)
    if not nomes:
        return None
    bloqueados = ("alto-falante", "speaker", "output", "headphone", "saída", "saida")

    def pontuar(nome):
        n = nome.lower()
        pontos = 0
        if "grupo de microfones" in n or "microphone array" in n or "mic array" in n:
            pontos += 100
        if "realtek" in n:
            pontos += 50
        if any(t in n for t in bloqueados):
            pontos -= 200
        return pontos

    melhor = max(nomes, key=pontuar)
    print(f"[Ouvido] Microfone escolhido: '{melhor}'", flush=True)
    return melhor if pontuar(melhor) > 0 else None


def comando_com_jarvis(texto):
    padrao = r"\b(hey\s+|ei\s+)?(jarvis|javes|chave)\b"
    if not re.search(padrao, texto, re.IGNORECASE):
        return None
    limpo = re.sub(padrao, " ", texto, count=1, flags=re.IGNORECASE)
    comando = " ".join(limpo.split())
    comando = re.sub(r"^(hey|ei)\s+", "", comando, flags=re.IGNORECASE)
    return comando.strip(" ,.;:!?-")

def ler_bloco_ouvidor(stream, tamanho):
    """Le exatamente um bloco de audio; sinaliza quando o FFmpeg morre."""
    dados = bytearray()
    while len(dados) < tamanho:
        parte = stream.read(tamanho - len(dados))
        if not parte:
            raise EOFError("FFmpeg encerrou o fluxo de audio")
        dados.extend(parte)
    return bytes(dados)


def normalizar_pico(audio):
    """Ganho suave no bloco, como no voz.py, para a wake word nao sofrer com volume baixo."""
    pico = float(np.max(np.abs(audio.astype(np.int32))))
    if pico == 0:
        return audio
    fator = min(30000.0 / pico, 3.0)
    return np.clip(audio.astype(np.float32) * fator, -32768, 32767).astype(np.int16)


def publicar(metodo, dados=None):
    """Chama um metodo JavaScript da HUD, se a janela estiver viva."""
    if janela_webview is None:
        return
    try:
        janela_webview.evaluate_js(
            f"window.{metodo}({json.dumps(dados or {}, ensure_ascii=False)})"
        )
    except Exception:
        pass


def transcrever_frase(modelo, pedacos):
    """faster-whisper em portugues, com normalizacao e sem alucinar silencio."""
    fala = np.concatenate(pedacos).astype(np.float32) / 32768.0
    if fala.size == 0:
        return ""
    pico = float(np.max(np.abs(fala)))
    if pico > 0.01:
        fala = np.clip(fala * min(0.9 / pico, 3.0), -1.0, 1.0)
    try:
        inicio = time.time()
        segmentos, _ = modelo.transcribe(
            fala,
            language="pt",
            initial_prompt=PROMPT_PT,
            beam_size=1,
            no_speech_threshold=0.6,
        )
        texto = " ".join(s.text for s in segmentos).strip()
        print(f"[Ouvido] transcricao em {time.time() - inicio:.2f}s", flush=True)
        return texto
    except Exception as erro:
        print(f"[Ouvido] Whisper falhou: {erro}", flush=True)
        return ""


def ouvir_local_loop():
    """Ouvido sempre ativo: wake word por padrao, modo continuo no botao MIC."""
    try:
        from faster_whisper import WhisperModel
        from openwakeword.model import Model
    except Exception as erro:
        mic_diagnostico["ativo"] = False
        print(f"[Ouvido] Dependencias ausentes (faster-whisper/openwakeword): {erro}", flush=True)
        return

    ffmpeg = encontrar_ffmpeg_hud()
    dispositivo = encontrar_microfone_hud(ffmpeg)
    if not ffmpeg or not dispositivo:
        mic_diagnostico["ativo"] = False
        print("[Ouvido] FFmpeg ou microfone nao encontrado, senhor.", flush=True)
        return

    print("[Ouvido] Carregando openWakeWord e Whisper...", flush=True)
    try:
        oww = Model(
            wakeword_models=["hey_jarvis"],
            inference_framework="onnx",
            vad_threshold=0.5,
        )
    except Exception as erro:
        mic_diagnostico["ativo"] = False
        print(f"[Ouvido] openWakeWord falhou: {erro}", flush=True)
        return
    whisper = WhisperModel(MODELO_WHISPER, device="cpu", compute_type="int8")
    mic_diagnostico.update(dispositivo=dispositivo, ativo=True, ultimo_sinal=time.time())

    comando_ffmpeg = [
        ffmpeg, "-hide_banner", "-loglevel", "error",
        "-f", "dshow", "-sample_rate", "48000", "-channels", "2",
        "-i", f"audio={dispositivo}",
        "-ac", "1", "-ar", str(TAXA_OUVIDO), "-f", "s16le", "pipe:1",
    ]

    def abrir_ffmpeg():
        return subprocess.Popen(
            comando_ffmpeg,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )

    processo = abrir_ffmpeg()
    print(
        f"[Ouvido] Ativo em '{dispositivo}' (hey_jarvis, modo "
        f"{'continuo' if modo_continuo.is_set() else 'wake word'})",
        flush=True,
    )
    time.sleep(0.5)

    pre_buffer = deque(maxlen=PRE_BUFFER)
    capturando = False
    pedacos = []
    silencio = 0.0
    inicio_frase = 0.0
    frames_fala = 0
    frames_interrupcao = 0

    try:
        while True:
            try:
                bloco = ler_bloco_ouvidor(processo.stdout, BLOCO_OUVIDO * 2)
            except EOFError:
                erro = b""
                try:
                    erro = processo.stderr.read() or b""
                except Exception:
                    pass
                print(
                    f"[Ouvido] FFmpeg parou (codigo {processo.poll()}): "
                    f"{erro.decode('utf-8', 'replace')[:200]}",
                    flush=True,
                )
                try:
                    processo.terminate()
                except Exception:
                    pass
                time.sleep(2)
                processo = abrir_ffmpeg()
                pre_buffer.clear()
                capturando = False
                pedacos = []
                continue

            audio = np.frombuffer(bloco, dtype="<i2").astype(np.int16)
            rms = float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))
            mic_diagnostico["nivel"] = rms
            if rms > LIMIAR_FALA / 2:
                mic_diagnostico["ultimo_sinal"] = time.time()

            # MIC desligado pela interface: so descarta o audio.
            if not ouvido_ativo.is_set():
                pre_buffer.clear()
                capturando = False
                pedacos = []
                continue

            # --- Jarvis falando: barge-in (falar por cima interrompe a voz) ---
            if ouvido_ocupado.is_set():
                pre_buffer.append(audio.copy())
                if time.time() - inicio_fala[0] < 1.2:
                    frames_interrupcao = 0
                    continue
                if rms > LIMIAR_INTERRUPCAO:
                    frames_interrupcao += 1
                else:
                    frames_interrupcao = 0
                if frames_interrupcao >= FRAMES_INTERRUPCAO:
                    frames_interrupcao = 0
                    print("[Ouvido] Barge-in: interrompendo o Jarvis.", flush=True)
                    publicar("bargeInLocal")
                    ouvido_ocupado.clear()
                    capturando = True
                    pedacos = list(pre_buffer)
                    silencio = 0.0
                    inicio_frase = time.time()
                continue

            # --- Capturando uma frase ja ativada ---
            if capturando:
                pedacos.append(audio.copy())
                if rms > LIMIAR_FALA / 2:
                    silencio = 0.0
                else:
                    silencio += BLOCO_OUVIDO / TAXA_OUVIDO
                if silencio >= SILENCIO_FIM or time.time() - inicio_frase > LIMITE_FRASE:
                    capturando = False
                    definir_status("TRANSCREVENDO")
                    texto = transcrever_frase(whisper, pedacos)
                    pedacos = []
                    pre_buffer.clear()
                    if texto:
                        print(f"[Ouvido] Voce disse: {texto}", flush=True)
                        if modo_continuo.is_set():
                            comando = texto
                        else:
                            comando = comando_com_jarvis(texto)
                            if comando is None:
                                comando = texto
                        if comando.strip():
                            fila_comandos_ui.put(comando.strip())
                            definir_status("PROCESSANDO")
                        else:
                            definir_status("OUVINDO")
                    else:
                        definir_status("OUVINDO")
                continue

            # --- Esperando ativacao ---
            pre_buffer.append(audio.copy())
            ativou = False
            if modo_continuo.is_set():
                if rms > LIMIAR_FALA:
                    frames_fala += 1
                else:
                    frames_fala = 0
                if frames_fala >= FRAMES_FALA:
                    frames_fala = 0
                    ativou = True
            else:
                try:
                    predicao = oww.predict(
                        normalizar_pico(audio),
                        patience={"hey_jarvis": 3},
                        threshold={"hey_jarvis": LIMIAR_WAKE},
                    )
                except TypeError:
                    predicao = oww.predict(normalizar_pico(audio))
                except Exception:
                    predicao = {}
                score = float(predicao.get("hey_jarvis", 0) or 0)
                if score >= LIMIAR_WAKE:
                    ativou = True

            if ativou:
                if not modo_continuo.is_set():
                    print("[Ouvido] Wake word detectada.", flush=True)
                definir_status("OUVINDO")
                publicar("acordou")
                capturando = True
                pedacos = list(pre_buffer)
                silencio = 0.0
                inicio_frase = time.time()
    finally:
        try:
            processo.terminate()
        except Exception:
            pass


def iniciar_ouvido():
    """Inicia o ouvido local; se ele cair, fica registrado no log."""
    try:
        ouvir_local_loop()
    except Exception:
        LOG.exception("O ouvido local parou")
        mic_diagnostico["ativo"] = False


def main():
    global janela_webview
    prompt_sistema()
    iniciar_cliente_gemini()
    threading.Thread(target=worker_tts, daemon=True).start()
    atexit.register(encerrar_worker_tts)
    def servir():
        """Waitress em vez do servidor de desenvolvimento do Flask."""
        try:
            from waitress import serve
        except Exception:
            print("[HUD] Waitress ausente; usando o servidor de desenvolvimento.", flush=True)
            app.run(host="127.0.0.1", port=PORTA, threaded=True, use_reloader=False)
            return
        serve(app, host="127.0.0.1", port=PORTA, threads=8, _quiet=True)

    servidor = threading.Thread(target=servir, daemon=True)
    servidor.start()
    time.sleep(0.8)
    print(f"[HUD] Servidor local na porta {PORTA}, senhor.", flush=True)
    ouvido_ativo.set()
    threading.Thread(target=iniciar_ouvido, daemon=True).start()
    janela_webview = webview.create_window(
        "J.A.R.V.I.S. // HUD",
        f"http://127.0.0.1:{PORTA}/",
        width=1280,
        height=820,
        min_size=(900, 560),
        background_color="#050a14",
        resizable=True,
        maximized=True,
    )
    webview.start()


if __name__ == "__main__":
    main()