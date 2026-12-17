"""Controle global do mouse por gestos da camera, para o Windows.

Roda em processo proprio para continuar funcionando com a HUD minimizada.
A camera so e aberta quando este modulo e iniciado explicitamente (pelo
botao da HUD ou por "python -m jarvis.gestos_globais").

Gestos:
    mao aberta / indicador  -> move o cursor do notebook
    pinca                   -> clique esquerdo
    punho                   -> pausa (nao move e nao clica)
    Ctrl+Alt+Q              -> encerra o controle global

Uso:
    python -m jarvis.gestos_globais
    python -m jarvis.gestos_globais --camera 0 --sem-clique
    python -m jarvis.gestos_globais --janela
"""
import argparse
import math
import os
import sys
import time

PASTA_GESTOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "gestos")
CAMINHO_MODELO = os.path.join(PASTA_GESTOS, "hand_landmarker.task")

ZONA_X = (0.12, 0.88)
ZONA_Y = (0.10, 0.90)
SUAVIZACAO = 0.42
INTERVALO_CLIQUE = 0.45
FRAMES_PINCA = 3
ATRASO_CLIQUE = 1.0

VK_CONTROL = 0x11
VK_ALT = 0x12
VK_Q = 0x51

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def _coordenadas(ponto):
    if hasattr(ponto, "x"):
        return float(ponto.x), float(ponto.y)
    return float(ponto[0]), float(ponto[1])


def distancia(a, b):
    ax, ay = _coordenadas(a)
    bx, by = _coordenadas(b)
    return math.hypot(ax - bx, ay - by)


def centro_palma(pontos):
    ids = (0, 5, 9, 13, 17)
    xs = 0.0
    ys = 0.0
    for indice in ids:
        x, y = _coordenadas(pontos[indice])
        xs += x
        ys += y
    total = float(len(ids))
    return xs / total, ys / total


def classificar(pontos):
    """Porta fiel da classificacao usada na HUD (gestos.js)."""
    if not pontos or len(pontos) < 21:
        return "neutro"
    pulso = pontos[0]
    palma = centro_palma(pontos)
    escala = max(0.001, distancia(pontos[0], pontos[9]))

    # O punho vem antes da pinca: ao fechar a mao o polegar passa perto do
    # indicador e, sem essa ordem, o fechamento viraria um clique acidental.
    fechados = 0
    for indice in (8, 12, 16, 20):
        if distancia(pontos[indice], palma) < escala * 0.85:
            fechados += 1
    if fechados >= 4:
        return "punho"

    if distancia(pontos[4], pontos[8]) < escala * 0.45:
        return "pinça"

    estendidos = 0
    for ponta, meio in ((8, 6), (12, 10), (16, 14), (20, 18)):
        if distancia(pontos[ponta], pulso) > distancia(pontos[meio], pulso) * 1.12:
            estendidos += 1
    indicador = distancia(pontos[8], pulso) > distancia(pontos[6], pulso) * 1.12

    if estendidos >= 3:
        return "aberta"
    if estendidos == 1 and indicador:
        return "apontando"
    return "neutro"


def posicao_alvo(pontos, gesto):
    """Devolve (x, y) normalizados e espelhados, como o cursor da HUD."""
    if gesto in ("pinça", "punho"):
        x, y = centro_palma(pontos)
    else:
        x, y = _coordenadas(pontos[8])
    return 1.0 - x, y


def suavizar(atual, alvo, fator=SUAVIZACAO):
    return (
        atual[0] + (alvo[0] - atual[0]) * fator,
        atual[1] + (alvo[1] - atual[1]) * fator,
    )


def mapear_para_tela(
    nx, ny, largura, altura, zona_x=ZONA_X, zona_y=ZONA_Y, origem_x=0, origem_y=0
):
    """Mapeia a zona ativa da camera para a area de tela, com bordas seguras.

    origem_x/origem_y deslocam o resultado para a tela virtual inteira, que
    comeca em coordenadas negativas quando ha um monitor a esquerda.
    """
    largura = max(1, int(largura))
    altura = max(1, int(altura))
    fx = (float(nx) - zona_x[0]) / max(0.001, zona_x[1] - zona_x[0])
    fy = (float(ny) - zona_y[0]) / max(0.001, zona_y[1] - zona_y[0])
    fx = min(1.0, max(0.0, fx))
    fy = min(1.0, max(0.0, fy))
    return (
        int(origem_x) + round(fx * (largura - 1)),
        int(origem_y) + round(fy * (altura - 1)),
    )


class ControladorGesto:
    """Traduz landmarks em movimento e clique, com suavizacao e histerese."""

    def __init__(
        self,
        mouse,
        largura,
        altura,
        suavizacao=SUAVIZACAO,
        intervalo_clique=INTERVALO_CLIQUE,
        atraso_clique=ATRASO_CLIQUE,
        origem_x=0,
        origem_y=0,
    ):
        self.mouse = mouse
        self.largura = largura
        self.altura = altura
        self.origem_x = origem_x
        self.origem_y = origem_y
        self.suavizacao = suavizacao
        self.intervalo_clique = intervalo_clique
        self.atraso_clique = atraso_clique
        self.suave = None
        self.pinca_anterior = False
        self.frames_pinca = 0
        self.inicio = None
        self.ultimo_clique = -1e9
        self.cliques = 0

    def redimensionar(self, largura, altura):
        self.largura = largura
        self.altura = altura

    def processar(self, pontos, agora, permitir_clique=True):
        if not pontos or len(pontos) < 21:
            self.pinca_anterior = False
            self.frames_pinca = 0
            return None
        if self.inicio is None:
            self.inicio = agora
        gesto = classificar(pontos)
        pinca = gesto == "pinça"
        self.frames_pinca = self.frames_pinca + 1 if pinca else 0

        # Punho pausa tudo; neutro nao move, para a mao relaxada nao puxar o
        # cursor para cima do proprio punho.
        if gesto in ("punho", "neutro"):
            self.pinca_anterior = False
            return gesto

        alvo = posicao_alvo(pontos, gesto)
        if self.suave is None:
            self.suave = alvo
        else:
            self.suave = suavizar(self.suave, alvo, self.suavizacao)
        x, y = mapear_para_tela(
            self.suave[0],
            self.suave[1],
            self.largura,
            self.altura,
            origem_x=self.origem_x,
            origem_y=self.origem_y,
        )
        self.mouse.mover(x, y)

        # A pinca so clica depois de alguns quadros seguidos: um fechamento
        # rapido de mao nao chega a virar clique.
        confirmada = pinca and self.frames_pinca >= FRAMES_PINCA
        if (
            permitir_clique
            and confirmada
            and not self.pinca_anterior
            and agora - self.ultimo_clique >= self.intervalo_clique
            and agora - self.inicio >= self.atraso_clique
        ):
            self.ultimo_clique = agora
            self.cliques += 1
            self.mouse.clicar()
        self.pinca_anterior = confirmada
        return gesto


def preparar_dpi():
    """Deixa o processo ciente do DPI para SetCursorPos usar pixels reais."""
    if os.name != "nt":
        return
    import ctypes

    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


class MouseWindows:
    """Move o cursor e clica usando a API do Windows, sem dependencias extras."""

    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("O controle global de gestos so funciona no Windows.")
        preparar_dpi()
        import ctypes

        self._user32 = ctypes.windll.user32

    def area_tela(self):
        """Retorna (esquerda, topo, largura, altura) de todos os monitores."""
        medir = self._user32.GetSystemMetrics
        esquerda = int(medir(SM_XVIRTUALSCREEN))
        topo = int(medir(SM_YVIRTUALSCREEN))
        largura = int(medir(SM_CXVIRTUALSCREEN))
        altura = int(medir(SM_CYVIRTUALSCREEN))
        if largura <= 0 or altura <= 0:
            esquerda = 0
            topo = 0
            largura = int(medir(0))
            altura = int(medir(1))
        if largura <= 0 or altura <= 0:
            raise RuntimeError("Nao consegui ler o tamanho da tela.")
        return esquerda, topo, largura, altura

    def tamanho_tela(self):
        _, _, largura, altura = self.area_tela()
        return largura, altura

    def mover(self, x, y):
        self._user32.SetCursorPos(int(x), int(y))

    def clicar(self):
        self._user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.02)
        self._user32.mouse_event(0x0004, 0, 0, 0, 0)


def _tecla_pressionada(user32, vk):
    try:
        return bool(user32.GetAsyncKeyState(vk) & 0x8000)
    except Exception:
        return False


def parada_solicitada(user32):
    """Ctrl+Alt+Q encerra o controle global mesmo com a HUD minimizada."""
    return (
        _tecla_pressionada(user32, VK_CONTROL)
        and _tecla_pressionada(user32, VK_ALT)
        and _tecla_pressionada(user32, VK_Q)
    )


def pai_vivo(pid):
    """Confere se a HUD que iniciou o controle ainda existe."""
    if not pid:
        return True
    try:
        import psutil

        return psutil.pid_exists(int(pid))
    except Exception:
        return True


def criar_detector(caminho_modelo=CAMINHO_MODELO):
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    opcoes = vision.HandLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=caminho_modelo),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
        min_hand_detection_confidence=0.6,
        min_hand_presence_confidence=0.5,
        min_tracking_confidence=0.5,
    )
    return vision.HandLandmarker.create_from_options(opcoes)


def abrir_camera(indice=0, tentativas=4, pausa=0.4):
    """Abre a webcam, tentando de novo enquanto outro programa a libera."""
    import cv2

    # Media Foundation (CAP_MSMF) le a 30 fps nesta camera; o DirectShow cai
    # para cerca de 15 fps. Tentamos na ordem e ficamos no que abrir.
    backends = []
    for nome in ("CAP_MSMF", "CAP_DSHOW"):
        backend = getattr(cv2, nome, 0)
        if backend:
            backends.append(backend)
    total = max(1, int(tentativas))
    for tentativa in range(total):
        for backend in backends + [None]:
            captura = (
                cv2.VideoCapture(indice, backend)
                if backend is not None
                else cv2.VideoCapture(indice)
            )
            if captura.isOpened():
                captura.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                captura.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                return captura
            captura.release()
        if tentativa + 1 < total:
            time.sleep(pausa)
    raise RuntimeError(
        f"Nao consegui abrir a camera {indice}. Verifique se outro programa esta usando."
    )


def executar(camera=0, sem_clique=False, janela=False, pai_pid=0):
    """Laco principal do controle global; Ctrl+C ou Ctrl+Alt+Q encerram."""
    if not os.path.isfile(CAMINHO_MODELO):
        raise RuntimeError(f"Modelo de maos ausente: {CAMINHO_MODELO}")
    os.environ.setdefault("GLOG_minloglevel", "2")
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    try:
        import cv2
        import mediapipe as mp
    except Exception as erro:
        raise RuntimeError(
            "Gestos globais precisam de mediapipe/opencv. Rode: "
            "pip install -r requirements-gestos.txt"
        ) from erro

    mouse = MouseWindows()
    esquerda, topo, largura, altura = mouse.area_tela()
    controle = ControladorGesto(
        mouse, largura, altura, origem_x=esquerda, origem_y=topo
    )
    detector = criar_detector()
    captura = abrir_camera(camera)
    user32 = mouse._user32
    inicio = time.monotonic()
    ultimo_ts = 0
    falhas = 0
    gesto_anterior = None
    ultimo_check_pai = time.monotonic()
    print(
        "[Gestos globais] Ativo. Mao aberta/indicador move, pinca clica, punho pausa. "
        "Ctrl+Alt+Q encerra.",
        flush=True,
    )

    try:
        while True:
            if parada_solicitada(user32):
                print("[Gestos globais] Encerrado pelo atalho Ctrl+Alt+Q.", flush=True)
                break
            agora = time.monotonic()
            if pai_pid and agora - ultimo_check_pai >= 1.0:
                ultimo_check_pai = agora
                if not pai_vivo(pai_pid):
                    print("[Gestos globais] HUD encerrada; controle global parando.", flush=True)
                    break
            ok, quadro = captura.read()
            if not ok or quadro is None:
                falhas += 1
                if falhas > 40:
                    raise RuntimeError("A camera parou de entregar imagens.")
                time.sleep(0.05)
                continue
            falhas = 0

            rgb = cv2.cvtColor(quadro, cv2.COLOR_BGR2RGB)
            imagem = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            timestamp = int((time.monotonic() - inicio) * 1000)
            if timestamp <= ultimo_ts:
                timestamp = ultimo_ts + 1
            ultimo_ts = timestamp
            resultado = detector.detect_for_video(imagem, timestamp)
            maos = resultado.hand_landmarks or []
            pontos = maos[0] if maos else None
            gesto = controle.processar(
                pontos, time.monotonic(), permitir_clique=not sem_clique
            )
            if gesto != gesto_anterior:
                gesto_anterior = gesto
                if gesto:
                    print(f"[Gestos globais] Gesto: {gesto}", flush=True)

            if janela:
                for ponto in pontos or []:
                    cv2.circle(
                        quadro,
                        (int(ponto.x * quadro.shape[1]), int(ponto.y * quadro.shape[0])),
                        4,
                        (0, 220, 255),
                        -1,
                    )
                cv2.imshow("JARVIS // Gestos globais (ESC encerra)", quadro)
                if cv2.waitKey(1) & 0xFF == 27:
                    break
    except KeyboardInterrupt:
        print("[Gestos globais] Encerrado pelo teclado.", flush=True)
    finally:
        captura.release()
        try:
            detector.close()
        except Exception:
            pass
        if janela:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Controle global de mouse por gestos.")
    parser.add_argument("--camera", type=int, default=0, help="indice da webcam (padrao 0)")
    parser.add_argument("--sem-clique", action="store_true", help="so move o cursor, sem clicar")
    parser.add_argument("--janela", action="store_true", help="abre previa da camera")
    parser.add_argument("--pai-pid", type=int, default=0, help="encerra se este processo (HUD) morrer")
    argumentos = parser.parse_args(argv)
    try:
        return executar(
            camera=argumentos.camera,
            sem_clique=argumentos.sem_clique,
            janela=argumentos.janela,
            pai_pid=argumentos.pai_pid,
        )
    except Exception as erro:
        print(f"[Gestos globais] {erro}", flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
