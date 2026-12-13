"""Caminhos, logging, credenciais e constantes do J.A.R.V.I.S."""
import logging
import logging.handlers
import os

PASTA_PACOTE = os.path.dirname(os.path.abspath(__file__))
PASTA_BASE = os.path.dirname(PASTA_PACOTE)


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


CAMINHO_MEMORIA = os.path.join(PASTA_BASE, "memoria.db")


VERSAO = "1.0.0"
