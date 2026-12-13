"""Estado compartilhado entre servidor, ouvido e interface."""
import json
import queue
import threading


ouvido_ativo = threading.Event()     # backend de captura ligado (sempre, na pratica)


ouvido_ocupado = threading.Event()  # True enquanto o Jarvis esta falando (barge-in)


modo_continuo = threading.Event()   # True = transcreve qualquer fala sem exigir a wake word


inicio_fala = [0.0]                  # momento em que a resposta do Jarvis comecou a tocar


estado = {"status": "STANDBY", "ultimo_usuario": "", "ultima_resposta": ""}


trava_estado = threading.Lock()


tempos_etapas = {}   # cronômetro: Gravação / Transcrição / IA / TTS


fila_comandos_ui = queue.Queue()


def definir_status(novo):
    with trava_estado:
        estado["status"] = novo


def definir_janela(janela):
    """Guarda a janela nativa para o backend poder chamar JavaScript."""
    global janela_webview
    janela_webview = janela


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


janela_webview = None
