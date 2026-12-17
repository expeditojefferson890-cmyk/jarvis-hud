"""Servidor Flask/Waitress, rotas da HUD e ponto de entrada."""
import atexit
import importlib.util
import json
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from datetime import datetime

import psutil
import webview
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context

from . import demo as demo_mod
from . import estado as estado_mod
from . import saude as saude_mod
from .audio import (
    agendar_tts,
    encerrar_worker_tts,
    falar_local,
    gerar_audio,
    iniciar_ouvido,
    mic_diagnostico,
    trava_tts,
    tts_estados,
    worker_tts,
)
from .cerebro import (
    chamar_rapido,
    cliente_gemini,
    evento_fim_json,
    evento_frase_json,
    iniciar_cliente_gemini,
    modelos_gemini,
    prompt_sistema,
)
from .config import (
    LOG,
    PASTA_AUDIO,
    PASTA_BASE,
)
from .estado import (
    definir_status,
    estado,
    fila_comandos_ui,
    inicio_fala,
    modo_continuo,
    ouvido_ativo,
    ouvido_ocupado,
    tempos_etapas,
    trava_estado,
)
from .ferramentas import (
    avancar_confirmacao,
    descricao_acao,
    eh_acao,
    executar_acao,
    executar_ferramenta,
    ferramentas_gemini,
    precisa_confirmacao,
    registrar_pendencia,
)
from .memoria import (
    cache_respostas,
    guardar_cache,
    historico,
    registrar_historico,
    trava_historico,
)
from .texto import chave_pergunta, dividir_frases, limpar_resposta, resposta_local

app = Flask(
    __name__,
    static_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), "web"),
    static_url_path="/static",
)

CAMINHO_HTML = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "web", "index.html"
)


@app.route("/")
def index():
    with open(CAMINHO_HTML, encoding="utf-8") as origem:
        pagina = origem.read()
    return Response(pagina.replace("__TOKEN__", TOKEN_HUD), mimetype="text/html")


def porta_livre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORTA = porta_livre()


TOKEN_HUD = uuid.uuid4().hex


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


@app.route("/api/telemetria")
def telemetria():
    memoria = psutil.virtual_memory()
    bateria = psutil.sensors_battery()
    with trava_estado:
        status = estado["status"]
    demo = demo_mod.ativo
    if demo and status == "OUVINDO":
        status = "STANDBY"
    agora = datetime.now()
    resumo_saude = saude_mod.resumo()
    return jsonify(
        status=status,
        versao=resumo_saude["versao"],
        saude=resumo_saude,
        demo=demo,
        cpu=round(psutil.cpu_percent(interval=None), 1),
        ram=round(memoria.percent, 1),
        ram_usada=round(memoria.used / (1024 ** 3), 1),
        ram_total=round(memoria.total / (1024 ** 3), 1),
        disco=round(psutil.disk_usage(PASTA_BASE).percent, 1),
        bateria=round(bateria.percent, 1) if bateria else None,
        hora=agora.strftime("%H:%M:%S"),
        data=agora.strftime("%d/%m/%Y"),
        mic_nivel=0.0 if demo else round(float(mic_diagnostico["nivel"]), 1),
        mic_ativo=False if demo else bool(mic_diagnostico["ativo"]),
        mic_dispositivo="demonstração" if demo else mic_diagnostico["dispositivo"],
        mic_sem_sinal_seg=0.0 if demo else round(
            time.time() - float(mic_diagnostico["ultimo_sinal"]), 1
        ),
    )


@app.route("/api/saude")
def api_saude():
    """Diagnostico legivel por maquina, sem revelar valores de credenciais."""
    return jsonify(saude_mod.resumo(forcar=True))


_clima_cache = {"dados": None, "atualizado": 0.0}


@app.route("/api/clima")
def clima():
    """Clima de Araripe via wttr.in, com cache de 10 minutos."""
    if demo_mod.ativo:
        return jsonify(
            temperatura="28",
            condicao="Céu limpo",
            vento="12",
            umidade="48",
            demo=True,
        )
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


_gestos_globais = {"processo": None, "log": None}
_trava_gestos_globais = threading.Lock()


def gestos_globais_dependencias():
    """Lista o que falta para o controle global de gestos funcionar."""
    faltando = []
    if importlib.util.find_spec("mediapipe") is None:
        faltando.append("mediapipe")
    if importlib.util.find_spec("cv2") is None:
        faltando.append("opencv-contrib-python")
    modelo = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "web",
        "gestos",
        "hand_landmarker.task",
    )
    if not os.path.isfile(modelo):
        faltando.append("hand_landmarker.task")
    return faltando


def _fechar_log_gestos():
    log = _gestos_globais.get("log")
    if log is not None:
        try:
            log.close()
        except Exception:
            pass
        _gestos_globais["log"] = None


def gestos_globais_status():
    with _trava_gestos_globais:
        processo = _gestos_globais["processo"]
        if processo is not None and processo.poll() is None:
            return {"ativo": True, "pid": processo.pid, "erro": None}
        if processo is not None:
            _gestos_globais["processo"] = None
            _fechar_log_gestos()
        return {"ativo": False, "pid": None, "erro": None}


def iniciar_gestos_globais(espera=1.0):
    """Sobe o controle global em processo proprio, com log em logs/."""
    with _trava_gestos_globais:
        atual = _gestos_globais["processo"]
        if atual is not None and atual.poll() is None:
            return {"ativo": True, "pid": atual.pid, "erro": None}
        _gestos_globais["processo"] = None
        _fechar_log_gestos()
        faltando = gestos_globais_dependencias()
        if faltando:
            return {
                "ativo": False,
                "pid": None,
                "erro": "Instale para gestos globais: pip install -r requirements-gestos.txt (falta: "
                + ", ".join(faltando)
                + ")",
            }
        pasta_logs = os.path.join(PASTA_BASE, "logs")
        os.makedirs(pasta_logs, exist_ok=True)
        log = open(
            os.path.join(pasta_logs, "gestos_globais.log"),
            "a",
            encoding="utf-8",
        )
        comando = [
            sys.executable,
            "-m",
            "jarvis.gestos_globais",
            "--pai-pid",
            str(os.getpid()),
        ]
        try:
            processo = subprocess.Popen(
                comando,
                cwd=PASTA_BASE,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        except Exception as erro:
            log.close()
            return {"ativo": False, "pid": None, "erro": f"Falha ao iniciar controle global: {erro}"}
        _gestos_globais["processo"] = processo
        _gestos_globais["log"] = log

    limite = time.time() + espera
    while time.time() < limite:
        if processo.poll() is not None:
            codigo = processo.poll()
            with _trava_gestos_globais:
                if _gestos_globais["processo"] is processo:
                    _gestos_globais["processo"] = None
                    _fechar_log_gestos()
            return {
                "ativo": False,
                "pid": None,
                "erro": f"Controle global encerrou ao iniciar (codigo {codigo}).",
            }
        time.sleep(0.1)
    return {"ativo": True, "pid": processo.pid, "erro": None}


def parar_gestos_globais(espera=3.0):
    with _trava_gestos_globais:
        processo = _gestos_globais["processo"]
        if processo is None or processo.poll() is not None:
            _gestos_globais["processo"] = None
            _fechar_log_gestos()
            return {"ativo": False, "pid": None, "erro": None}
    try:
        processo.terminate()
        processo.wait(timeout=espera)
    except Exception:
        try:
            processo.kill()
            processo.wait(timeout=1.0)
        except Exception:
            pass
    with _trava_gestos_globais:
        if _gestos_globais["processo"] is processo:
            _gestos_globais["processo"] = None
            _fechar_log_gestos()
    return {"ativo": False, "pid": None, "erro": None}


@app.route("/api/gestos_globais")
def api_gestos_globais_status():
    return jsonify(gestos_globais_status())


@app.route("/api/gestos_globais", methods=["POST"])
def api_gestos_globais():
    dados = request.get_json(silent=True) or {}
    if bool(dados.get("ativo", True)):
        return jsonify(iniciar_gestos_globais())
    return jsonify(parar_gestos_globais())


@app.route("/api/escuta", methods=["POST"])
def api_escuta():
    """Controla o ouvido: ligado/desligado e modo wake word x MIC contínuo."""
    if demo_mod.ativo:
        return jsonify(ok=True, ativo=False, continuo=False, demo=True)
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

    if demo_mod.ativo:
        resposta_demo = demo_mod.resposta(texto)
        with trava_estado:
            estado["ultimo_usuario"] = texto
            estado["ultima_resposta"] = resposta_demo
            estado["status"] = "FALANDO"
        return jsonify(
            resposta=resposta_demo, audio=None, fonte="demonstração", demo=True
        )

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

    if demo_mod.ativo:
        def fluxo_demo():
            texto_demo = demo_mod.resposta(texto)
            for frase in dividir_frases(texto_demo)[0] or [texto_demo]:
                yield json.dumps(
                    {"tipo": "frase", "texto": frase, "audio": None},
                    ensure_ascii=False,
                ) + "\n"
            yield json.dumps(
                {"tipo": "fim", "resposta": texto_demo, "fonte": "demonstração"},
                ensure_ascii=False,
            ) + "\n"

        with trava_estado:
            estado["ultimo_usuario"] = texto
            estado["status"] = "FALANDO"
        return Response(fluxo_demo(), mimetype="application/x-ndjson")
    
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
                        parts=[types.Part(
                            text=f"Resultado da ferramenta {nome}: "
                                 f"<<<DADOS_NAO_CONFIAVEIS\n{resultado}\n>>>"
                        )],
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


def aplicar_permissao_camera(core, permitidas, estado_allow):
    """Liga o handler do WebView2 que libera camera e microfone para a HUD."""

    def _permitir(sender, args):
        try:
            if args.PermissionKind in permitidas:
                args.State = estado_allow
        except Exception:
            LOG.exception("Falha ao responder pedido de permissao da HUD")

    core.PermissionRequested += _permitir
    return _permitir


def _enums_webview2():
    """Importa os enums do WebView2 sob demanda; None quando nao ha suporte."""
    try:
        from Microsoft.Web.WebView2.Core import (
            CoreWebView2PermissionKind,
            CoreWebView2PermissionState,
        )
    except Exception as erro:
        LOG.info("WebView2 sem suporte a permissao (%s); gestos ficam no navegador.", erro)
        return None
    return CoreWebView2PermissionKind, CoreWebView2PermissionState


def habilitar_camera_webview(janela, espera=15.0):
    """Espera o WebView2 ficar pronto e libera a camera so para a HUD local.

    Sem esse handler o Chromium nega camera por padrao e os gestos so
    funcionariam no navegador. Falhar aqui nunca derruba a HUD.
    """
    enums = _enums_webview2()
    if enums is None:
        return False
    tipo_permissao, estado_permissao = enums
    permitidas = (tipo_permissao.Camera, tipo_permissao.Microphone)
    limite = time.time() + espera
    while time.time() < limite:
        try:
            core = janela.gui.webview.CoreWebView2
        except Exception:
            core = None
        if core is not None:
            aplicar_permissao_camera(core, permitidas, estado_permissao.Allow)
            LOG.info("Camera liberada para a HUD, senhor.")
            return True
        time.sleep(0.25)
    LOG.warning("WebView2 nao ficou pronto a tempo; gestos ficam no navegador.")
    return False


def main():
    demo_mod.configurar_por_argumentos()
    atexit.register(parar_gestos_globais)
    if demo_mod.ativo:
        LOG.info("MODO DEMONSTRACAO ativo: sem credenciais, sem rede e sem microfone.")
        print("[HUD] Modo demonstracao ativo.", flush=True)
    else:
        prompt_sistema()
        iniciar_cliente_gemini()
        threading.Thread(target=worker_tts, daemon=True).start()
        atexit.register(encerrar_worker_tts)

    def servir():
        """Waitress em vez do servidor de desenvolvimento do Flask."""
        try:
            from waitress import serve
        except Exception:
            LOG.warning("Waitress ausente; usando o servidor de desenvolvimento.")
            app.run(host="127.0.0.1", port=PORTA, threaded=True, use_reloader=False)
            return
        serve(app, host="127.0.0.1", port=PORTA, threads=8, _quiet=True)

    threading.Thread(target=servir, daemon=True).start()
    time.sleep(0.8)
    LOG.info("Servidor local na porta %s, senhor.", PORTA)
    if not demo_mod.ativo:
        ouvido_ativo.set()
        threading.Thread(target=iniciar_ouvido, daemon=True).start()
    janela = webview.create_window(
        "J.A.R.V.I.S. // HUD // DEMONSTRACAO" if demo_mod.ativo else "J.A.R.V.I.S. // HUD",
        f"http://127.0.0.1:{PORTA}/",
        width=1280,
        height=820,
        min_size=(900, 560),
        background_color="#050a14",
        resizable=True,
        maximized=True,
    )
    estado_mod.definir_janela(janela)
    webview.start(habilitar_camera_webview, janela)
