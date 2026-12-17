"""Testes do controle global de gestos e das rotas que o iniciam."""

import io
import os
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import gestos_globais as g  # noqa: E402
from jarvis import servidor  # noqa: E402

TOKEN = {"X-Jarvis-Token": servidor.TOKEN_HUD}


def _base():
    return [
        (0.50, 0.80),  # 0 pulso
        (0.42, 0.75), (0.35, 0.68), (0.30, 0.62), (0.28, 0.58),  # 1-4 polegar
        (0.45, 0.60), (0.45, 0.52), (0.45, 0.43), (0.45, 0.35),  # 5-8 indicador
        (0.50, 0.60), (0.50, 0.52), (0.50, 0.43), (0.50, 0.35),  # 9-12 medio
        (0.55, 0.60), (0.55, 0.52), (0.55, 0.43), (0.55, 0.35),  # 13-16 anelar
        (0.60, 0.60), (0.62, 0.52), (0.64, 0.43), (0.66, 0.35),  # 17-20 mindinho
    ]


def _mao(gesto):
    pontos = _base()
    if gesto == "aberta":
        return pontos
    if gesto == "pinça":
        pontos[4] = (0.48, 0.46)
        pontos[8] = (0.45, 0.45)
        return pontos
    if gesto == "punho":
        pontos[4] = (0.72, 0.62)
        pontos[8] = (0.43, 0.55)
        pontos[12] = (0.50, 0.58)
        pontos[16] = (0.56, 0.58)
        pontos[20] = (0.62, 0.58)
        return pontos
    if gesto == "apontando":
        pontos[10] = (0.50, 0.60)
        pontos[11] = (0.50, 0.61)
        pontos[12] = (0.50, 0.62)
        pontos[14] = (0.55, 0.60)
        pontos[15] = (0.55, 0.61)
        pontos[16] = (0.55, 0.62)
        pontos[18] = (0.60, 0.60)
        pontos[19] = (0.60, 0.61)
        pontos[20] = (0.60, 0.62)
        return pontos
    if gesto == "neutro":
        # Medio e anelar estendidos; indicador e mindinho dobrados.
        pontos[6] = (0.45, 0.60)
        pontos[7] = (0.45, 0.61)
        pontos[8] = (0.45, 0.62)
        pontos[18] = (0.60, 0.60)
        pontos[19] = (0.60, 0.61)
        pontos[20] = (0.60, 0.62)
        return pontos
    raise ValueError(gesto)


class Classificacao(unittest.TestCase):
    def test_mao_aberta(self):
        self.assertEqual(g.classificar(_mao("aberta")), "aberta")

    def test_pinca(self):
        self.assertEqual(g.classificar(_mao("pinça")), "pinça")

    def test_punho(self):
        self.assertEqual(g.classificar(_mao("punho")), "punho")

    def test_punho_com_polegar_perto_do_indicador_continua_punho(self):
        pontos = _mao("punho")
        pontos[4] = (0.44, 0.56)
        self.assertEqual(g.classificar(pontos), "punho")

    def test_apontando(self):
        self.assertEqual(g.classificar(_mao("apontando")), "apontando")

    def test_neutro(self):
        self.assertEqual(g.classificar(_mao("neutro")), "neutro")

    def test_pontos_incompletos(self):
        self.assertEqual(g.classificar(None), "neutro")
        self.assertEqual(g.classificar([(0.5, 0.5)]), "neutro")

    def test_aceita_objetos_com_x_e_y(self):
        pontos = [
            types.SimpleNamespace(x=p[0], y=p[1]) for p in _mao("aberta")
        ]
        self.assertEqual(g.classificar(pontos), "aberta")


class Mapeamento(unittest.TestCase):
    def test_centro_da_palma(self):
        x, y = g.centro_palma(_mao("aberta"))
        self.assertAlmostEqual(x, 0.52)
        self.assertAlmostEqual(y, 0.64)

    def test_posicao_espelhada(self):
        nx, ny = g.posicao_alvo(_mao("aberta"), "aberta")
        self.assertAlmostEqual(nx, 0.55)
        self.assertAlmostEqual(ny, 0.35)

    def test_posicao_da_pinca_usa_palma(self):
        nx, ny = g.posicao_alvo(_mao("pinça"), "pinça")
        self.assertAlmostEqual(nx, 0.48)
        self.assertAlmostEqual(ny, 0.64)

    def test_suavizacao(self):
        x, y = g.suavizar((0.0, 1.0), (1.0, 0.0), 0.25)
        self.assertAlmostEqual(x, 0.25)
        self.assertAlmostEqual(y, 0.75)

    def test_mapeia_zona_ativa_para_tela(self):
        self.assertEqual(g.mapear_para_tela(0.5, 0.5, 1920, 1080), (960, 540))
        self.assertEqual(g.mapear_para_tela(0.12, 0.10, 1920, 1080), (0, 0))
        self.assertEqual(g.mapear_para_tela(0.88, 0.90, 1920, 1080), (1919, 1079))

    def test_fora_da_zona_fica_no_limite(self):
        self.assertEqual(g.mapear_para_tela(0.0, 1.0, 1000, 500), (0, 499))
        self.assertEqual(g.mapear_para_tela(1.0, 0.0, 1000, 500), (999, 0))

    def test_origem_negativa_para_monitor_a_esquerda(self):
        self.assertEqual(
            g.mapear_para_tela(0.12, 0.10, 3840, 1080, origem_x=-1920, origem_y=0),
            (-1920, 0),
        )
        self.assertEqual(
            g.mapear_para_tela(0.88, 0.90, 3840, 1080, origem_x=-1920, origem_y=0),
            (1919, 1079),
        )


class MouseFalso:
    def __init__(self):
        self.movimentos = []
        self.cliques = 0

    def mover(self, x, y):
        self.movimentos.append((x, y))

    def clicar(self):
        self.cliques += 1


class Controlador(unittest.TestCase):
    def setUp(self):
        self.mouse = MouseFalso()
        self.controle = g.ControladorGesto(
            self.mouse, 1000, 1000, atraso_clique=0.0
        )

    def _pincar(self, inicio, quantidade=3, passo=0.05, permitir_clique=True):
        gesto = None
        for indice in range(quantidade):
            gesto = self.controle.processar(
                _mao("pinça"),
                agora=inicio + indice * passo,
                permitir_clique=permitir_clique,
            )
        return gesto

    def test_mao_aberta_move_cursor(self):
        gesto = self.controle.processar(_mao("aberta"), agora=1.0)
        self.assertEqual(gesto, "aberta")
        self.assertEqual(len(self.mouse.movimentos), 1)
        x, y = self.mouse.movimentos[0]
        self.assertAlmostEqual(x, 565, delta=2)
        self.assertAlmostEqual(y, 312, delta=2)
        self.assertEqual(self.mouse.cliques, 0)

    def test_sem_mao_nao_move(self):
        self.assertIsNone(self.controle.processar(None, agora=1.0))
        self.assertEqual(self.mouse.movimentos, [])

    def test_pinca_clica_uma_vez_por_transicao(self):
        self._pincar(10.0)
        self.assertEqual(self.mouse.cliques, 1)
        self._pincar(10.2)
        self.assertEqual(self.mouse.cliques, 1)
        self.controle.processar(_mao("aberta"), agora=10.4)
        self._pincar(10.5)
        self.assertEqual(self.mouse.cliques, 2)
        self.controle.processar(_mao("aberta"), agora=11.0)
        self._pincar(11.1)
        self.assertEqual(self.mouse.cliques, 3)

    def test_pinca_curta_nao_clica(self):
        self._pincar(10.0, quantidade=2)
        self.assertEqual(self.mouse.cliques, 0)
        self.controle.processar(_mao("aberta"), agora=10.2)
        self._pincar(10.3, quantidade=1)
        self.assertEqual(self.mouse.cliques, 0)

    def test_repinca_rapida_respeita_intervalo(self):
        self._pincar(10.0)
        self.controle.processar(_mao("aberta"), agora=10.2)
        self._pincar(10.25)
        self.assertEqual(self.mouse.cliques, 1)

    def test_sem_clique_nao_clica(self):
        self._pincar(10.0, permitir_clique=False)
        self.assertEqual(self.mouse.cliques, 0)

    def test_atraso_inicial_bloqueia_clique(self):
        self.controle.atraso_clique = 1.0
        self.controle.inicio = None
        self._pincar(0.0, passo=0.05)
        self.assertEqual(self.mouse.cliques, 0)
        self.controle.processar(_mao("aberta"), agora=0.2)
        self._pincar(1.1)
        self.assertEqual(self.mouse.cliques, 1)

    def test_neutro_nao_move(self):
        self.controle.processar(_mao("aberta"), agora=1.0)
        antes = len(self.mouse.movimentos)
        gesto = self.controle.processar(_mao("neutro"), agora=1.1)
        self.assertEqual(gesto, "neutro")
        self.assertEqual(len(self.mouse.movimentos), antes)
        self.assertEqual(self.mouse.cliques, 0)

    def test_punho_pausa_movimento_e_clique(self):
        self.controle.processar(_mao("aberta"), agora=1.0)
        antes = len(self.mouse.movimentos)
        gesto = self.controle.processar(_mao("punho"), agora=2.0)
        self.assertEqual(gesto, "punho")
        self.assertEqual(len(self.mouse.movimentos), antes)
        self.assertEqual(self.mouse.cliques, 0)

    def test_punho_cancela_pinca_em_andamento(self):
        self._pincar(10.0)
        self.assertEqual(self.mouse.cliques, 1)
        self.controle.processar(_mao("punho"), agora=10.2)
        self._pincar(10.5)
        self.assertEqual(self.mouse.cliques, 2)

    def test_redimensionar_tela(self):
        self.controle.redimensionar(2000, 1000)
        self.controle.processar(_mao("aberta"), agora=1.0)
        x, y = self.mouse.movimentos[0]
        self.assertLessEqual(x, 1999)
        self.assertLessEqual(y, 999)

    def test_origem_do_monitor_desloca_o_cursor(self):
        controle = g.ControladorGesto(
            self.mouse, 1920, 1080, atraso_clique=0.0, origem_x=-1920
        )
        controle.processar(_mao("aberta"), agora=1.0)
        x, y = self.mouse.movimentos[0]
        self.assertLess(x, 0)
        self.assertGreaterEqual(x, -1920)
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(y, 1079)


class AtalhoEParada(unittest.TestCase):
    def test_ctrl_alt_q_solicita_parada(self):
        user32 = types.SimpleNamespace(
            GetAsyncKeyState=lambda vk: 0x8000
            if vk in (g.VK_CONTROL, g.VK_ALT, g.VK_Q)
            else 0
        )
        self.assertTrue(g.parada_solicitada(user32))

    def test_sem_atalho_nao_para(self):
        user32 = types.SimpleNamespace(
            GetAsyncKeyState=lambda vk: 0x8000 if vk == g.VK_Q else 0
        )
        self.assertFalse(g.parada_solicitada(user32))

    def test_erro_ao_ler_tecla_nao_para(self):
        def explodir(vk):
            raise OSError("sem user32")

        self.assertFalse(g.parada_solicitada(types.SimpleNamespace(GetAsyncKeyState=explodir)))

    def test_mouse_fora_do_windows(self):
        with patch("jarvis.gestos_globais.os.name", "posix"):
            with self.assertRaises(RuntimeError):
                g.MouseWindows()


class RotaDosGestosGlobais(unittest.TestCase):
    def setUp(self):
        servidor.app.testing = True
        self.cliente = servidor.app.test_client()
        self.estado_original = dict(servidor._gestos_globais)
        servidor._gestos_globais.update(processo=None, log=None)

    def tearDown(self):
        servidor.parar_gestos_globais(espera=0.5)
        servidor._gestos_globais.update(self.estado_original)

    def test_status_inicial(self):
        dados = self.cliente.get("/api/gestos_globais").get_json()
        self.assertEqual(dados["ativo"], False)
        self.assertIsNone(dados["erro"])

    def test_escrita_sem_token_e_recusada(self):
        resposta = self.cliente.post("/api/gestos_globais", json={"ativo": True})
        self.assertEqual(resposta.status_code, 403)

    def test_falta_de_dependencia_explica_no_erro(self):
        fake = types.SimpleNamespace(pid=123, poll=lambda: None)
        with patch(
            "jarvis.servidor.gestos_globais_dependencias",
            return_value=["mediapipe"],
        ), patch("jarvis.servidor.subprocess.Popen", return_value=fake):
            resposta = self.cliente.post(
                "/api/gestos_globais", json={"ativo": True}, headers=TOKEN
            )
        dados = resposta.get_json()
        self.assertEqual(dados["ativo"], False)
        self.assertIn("requirements-gestos.txt", dados["erro"])
        self.assertIn("mediapipe", dados["erro"])

    def test_inicia_processo_e_depois_para(self):
        criado = {}

        class ProcessoFalso:
            def __init__(self):
                self.pid = 4321
                self.codigo = None
                self.terminado = False
                self.morto = False

            def poll(self):
                return self.codigo

            def terminate(self):
                self.terminado = True
                self.codigo = 0

            def wait(self, timeout=None):
                return self.codigo or 0

            def kill(self):
                self.morto = True
                self.codigo = -9

        def criar(*args, **kwargs):
            criado["processo"] = ProcessoFalso()
            criado["args"] = args
            criado["kwargs"] = kwargs
            return criado["processo"]

        with patch("jarvis.servidor.gestos_globais_dependencias", return_value=[]), patch(
            "jarvis.servidor.subprocess.Popen", side_effect=criar
        ), patch("jarvis.servidor.open", return_value=io.StringIO(), create=True):
            dados = self.cliente.post(
                "/api/gestos_globais", json={"ativo": True}, headers=TOKEN
            ).get_json()
        self.assertTrue(dados["ativo"])
        self.assertEqual(dados["pid"], 4321)
        self.assertIn("jarvis.gestos_globais", criado["args"][0])

        with patch("jarvis.servidor.gestos_globais_dependencias", return_value=[]), patch(
            "jarvis.servidor.subprocess.Popen", side_effect=AssertionError("nao deveria criar outro")
        ):
            repetido = self.cliente.post(
                "/api/gestos_globais", json={"ativo": True}, headers=TOKEN
            ).get_json()
        self.assertTrue(repetido["ativo"])

        parado = self.cliente.post(
            "/api/gestos_globais", json={"ativo": False}, headers=TOKEN
        ).get_json()
        self.assertFalse(parado["ativo"])
        self.assertTrue(criado["processo"].terminado)
        self.assertEqual(self.cliente.get("/api/gestos_globais").get_json()["ativo"], False)

    def test_processo_que_morre_ao_iniciar_vira_erro(self):
        class MorreLogo:
            pid = 99

            def poll(self):
                return 3

        with patch("jarvis.servidor.gestos_globais_dependencias", return_value=[]), patch(
            "jarvis.servidor.subprocess.Popen", return_value=MorreLogo()
        ), patch("jarvis.servidor.open", return_value=io.StringIO(), create=True):
            dados = servidor.iniciar_gestos_globais(espera=0.05)
        self.assertFalse(dados["ativo"])
        self.assertIn("codigo 3", dados["erro"])

    def test_processo_que_nao_encerra_e_morto(self):
        class Teimoso:
            pid = 77

            def __init__(self):
                self.codigo = None
                self.morto = False
                self.terminou = False

            def poll(self):
                return self.codigo

            def terminate(self):
                self.terminou = True

            def wait(self, timeout=None):
                if not self.morto:
                    raise TimeoutError("nao saiu")

            def kill(self):
                self.morto = True
                self.codigo = -9

        processo = Teimoso()
        servidor._gestos_globais.update(processo=processo, log=None)
        dados = servidor.parar_gestos_globais(espera=0.01)
        self.assertFalse(dados["ativo"])
        self.assertTrue(processo.terminou)
        self.assertTrue(processo.morto)

    def test_status_limpa_processo_morto(self):
        class Morto:
            pid = 1

            def poll(self):
                return 0

        servidor._gestos_globais.update(processo=Morto(), log=io.StringIO())
        self.assertEqual(servidor.gestos_globais_status()["ativo"], False)
        self.assertIsNone(servidor._gestos_globais["processo"])


class MouseWindowsBasico(unittest.TestCase):
    def _mouse(self, metrics):
        mouse = g.MouseWindows.__new__(g.MouseWindows)
        self.chamadas = []
        mouse._user32 = types.SimpleNamespace(
            GetSystemMetrics=lambda indice: metrics[indice] if indice < len(metrics) else 0,
            SetCursorPos=lambda x, y: self.chamadas.append(("mover", x, y)),
            mouse_event=lambda *args: self.chamadas.append(("mouse",) + args),
        )
        return mouse

    def test_tamanho_mover_e_clicar(self):
        mouse = self._mouse([1920, 1080])
        self.assertEqual(mouse.tamanho_tela(), (1920, 1080))
        self.assertEqual(mouse.area_tela(), (0, 0, 1920, 1080))
        mouse.mover(10.7, 20.2)
        with patch("jarvis.gestos_globais.time.sleep") as dormir:
            mouse.clicar()
        self.assertEqual(self.chamadas[0], ("mover", 10, 20))
        self.assertEqual(self.chamadas[1][0:2], ("mouse", 0x0002))
        self.assertEqual(self.chamadas[2][0:2], ("mouse", 0x0004))
        dormir.assert_called_once_with(0.02)

    def test_tela_invalida_gera_erro(self):
        mouse = self._mouse([0, 0])
        with self.assertRaises(RuntimeError):
            mouse.tamanho_tela()

    def test_area_abrange_todos_os_monitores(self):
        metrics = [1920, 1080] + [0] * 74 + [-1920, 0, 3840, 1080]
        mouse = self._mouse(metrics)
        self.assertEqual(mouse.area_tela(), (-1920, 0, 3840, 1080))
        self.assertEqual(mouse.tamanho_tela(), (3840, 1080))

    def test_preparar_dpi_fora_do_windows(self):
        with patch("jarvis.gestos_globais.os.name", "posix"):
            g.preparar_dpi()

    def test_preparar_dpi_no_windows(self):
        with patch("jarvis.gestos_globais.os.name", "nt"):
            g.preparar_dpi()


class DetectorECamera(unittest.TestCase):
    def test_criar_detector_monta_opcoes(self):
        capturado = {}
        mp_pkg = types.ModuleType("mediapipe")
        tasks = types.ModuleType("mediapipe.tasks")
        mp_python = types.ModuleType("mediapipe.tasks.python")
        vision = types.ModuleType("mediapipe.tasks.python.vision")

        def base_options(**kwargs):
            return types.SimpleNamespace(**kwargs)

        def opcoes(**kwargs):
            capturado.update(kwargs)
            return types.SimpleNamespace(**kwargs)

        vision.RunningMode = types.SimpleNamespace(VIDEO="VIDEO")
        vision.HandLandmarkerOptions = opcoes
        vision.HandLandmarker = types.SimpleNamespace(
            create_from_options=lambda config: ("detector", config)
        )
        mp_python.BaseOptions = base_options
        mp_python.vision = vision
        tasks.python = mp_python
        mp_pkg.tasks = tasks
        modulos = {
            "mediapipe": mp_pkg,
            "mediapipe.tasks": tasks,
            "mediapipe.tasks.python": mp_python,
            "mediapipe.tasks.python.vision": vision,
        }
        with patch.dict(sys.modules, modulos):
            detector = g.criar_detector("caminho.task")
        self.assertEqual(detector[0], "detector")
        self.assertEqual(capturado["num_hands"], 1)
        self.assertEqual(capturado["base_options"].model_asset_path, "caminho.task")

    def test_abrir_camera_com_fallback(self):
        chamadas = []

        class Captura:
            def __init__(self, aberta):
                self.aberta = aberta
                self.released = False
                self.props = {}

            def isOpened(self):
                return self.aberta

            def release(self):
                self.released = True

            def set(self, chave, valor):
                self.props[chave] = valor

        abertas = [Captura(False), Captura(True)]

        class Cv2:
            CAP_DSHOW = 1
            CAP_PROP_FRAME_WIDTH = 3
            CAP_PROP_FRAME_HEIGHT = 4

            def VideoCapture(self, indice, backend=0):
                chamadas.append((indice, backend))
                return abertas[len(chamadas) - 1]

        cv2 = Cv2()
        with patch.dict(sys.modules, {"cv2": cv2}):
            captura = g.abrir_camera(0)
        self.assertTrue(captura.aberta)
        self.assertTrue(abertas[0].released)
        self.assertEqual(chamadas, [(0, 1), (0, 0)])
        self.assertEqual(captura.props[3], 640)
        self.assertEqual(captura.props[4], 480)

    def test_abrir_camera_sem_dispositivo(self):
        class Captura:
            def isOpened(self):
                return False

            def release(self):
                pass

        class Cv2:
            CAP_DSHOW = 1

            def VideoCapture(self, indice, backend=0):
                return Captura()

        with patch.dict(sys.modules, {"cv2": Cv2()}):
            with self.assertRaises(RuntimeError):
                g.abrir_camera(0, tentativas=1)

    def test_abrir_camera_prefere_msmf(self):
        chamadas = []

        class Captura:
            def __init__(self, aberta):
                self.aberta = aberta
                self.released = False
                self.props = {}

            def isOpened(self):
                return self.aberta

            def release(self):
                self.released = True

            def set(self, chave, valor):
                self.props[chave] = valor

        abertas = [Captura(False), Captura(True)]

        class Cv2:
            CAP_MSMF = 1400
            CAP_DSHOW = 700
            CAP_PROP_FRAME_WIDTH = 3
            CAP_PROP_FRAME_HEIGHT = 4

            def VideoCapture(self, indice, backend=0):
                chamadas.append((indice, backend))
                return abertas[len(chamadas) - 1]

        with patch.dict(sys.modules, {"cv2": Cv2()}):
            captura = g.abrir_camera(0, tentativas=1)
        self.assertTrue(captura.aberta)
        self.assertTrue(abertas[0].released)
        self.assertEqual(chamadas, [(0, 1400), (0, 700)])

    def test_abrir_camera_tenta_de_novo_quando_ocupada(self):
        chamadas = []

        class Captura:
            def __init__(self, aberta):
                self.aberta = aberta
                self.released = False
                self.props = {}

            def isOpened(self):
                return self.aberta

            def release(self):
                self.released = True

            def set(self, chave, valor):
                self.props[chave] = valor

        abertas = [Captura(False), Captura(True)]

        class Cv2:
            CAP_PROP_FRAME_WIDTH = 3
            CAP_PROP_FRAME_HEIGHT = 4

            def VideoCapture(self, indice, backend=0):
                chamadas.append(indice)
                return abertas[len(chamadas) - 1]

        with patch.dict(sys.modules, {"cv2": Cv2()}), patch(
            "jarvis.gestos_globais.time.sleep"
        ) as dormir:
            captura = g.abrir_camera(0, tentativas=3, pausa=0.2)
        self.assertTrue(captura.aberta)
        self.assertTrue(abertas[0].released)
        self.assertEqual(chamadas, [0, 0])
        dormir.assert_called_once_with(0.2)
        self.assertEqual(captura.props[3], 640)
        self.assertEqual(captura.props[4], 480)


class Execucao(unittest.TestCase):
    class Mouse:
        def __init__(self):
            self._user32 = object()
            self.movimentos = []

        def area_tela(self):
            return 0, 0, 1920, 1080

        def tamanho_tela(self):
            return 1920, 1080

        def mover(self, x, y):
            self.movimentos.append((x, y))

        def clicar(self):
            pass

    class Detector:
        def __init__(self, maos):
            self.maos = maos
            self.fechado = False

        def detect_for_video(self, imagem, timestamp):
            return types.SimpleNamespace(hand_landmarks=self.maos)

        def close(self):
            self.fechado = True

    class Captura:
        def __init__(self, leituras):
            self.leituras = list(leituras)
            self.released = False
            self.props = {}

        def read(self):
            if len(self.leituras) > 1:
                return self.leituras.pop(0)
            return self.leituras[0]

        def set(self, chave, valor):
            self.props[chave] = valor

        def release(self):
            self.released = True

    def _modulos(self, wait_key=27):
        cv2 = types.ModuleType("cv2")
        cv2.COLOR_BGR2RGB = 4
        cv2.cvtColor = lambda quadro, codigo: quadro
        cv2.circle = lambda *args, **kwargs: None
        cv2.imshow = lambda *args, **kwargs: None
        cv2.waitKey = lambda ms: wait_key
        cv2.destroyAllWindows = lambda: setattr(cv2, "destruiu", True)
        cv2.destruiu = False
        mp = types.ModuleType("mediapipe")
        mp.ImageFormat = types.SimpleNamespace(SRGB="SRGB")
        mp.Image = lambda **kwargs: kwargs
        return cv2, mp

    def test_loop_com_janela_e_encerramento_por_esc(self):
        cv2, mp = self._modulos(wait_key=27)
        pontos = [
            types.SimpleNamespace(x=p[0], y=p[1]) for p in _mao("aberta")
        ]
        detector = self.Detector([pontos])
        captura = self.Captura([(True, types.SimpleNamespace(shape=(4, 4, 3)))])
        mouse = self.Mouse()
        with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": mp}), patch(
            "jarvis.gestos_globais.os.path.isfile", return_value=True
        ), patch("jarvis.gestos_globais.MouseWindows", return_value=mouse), patch(
            "jarvis.gestos_globais.criar_detector", return_value=detector
        ), patch("jarvis.gestos_globais.abrir_camera", return_value=captura):
            codigo = g.executar(janela=True)
        self.assertEqual(codigo, 0)
        self.assertTrue(captura.released)
        self.assertTrue(detector.fechado)
        self.assertTrue(cv2.destruiu)
        self.assertEqual(len(mouse.movimentos), 1)

    def test_loop_encerra_por_atalho(self):
        cv2, mp = self._modulos()
        detector = self.Detector([])
        captura = self.Captura([(True, types.SimpleNamespace(shape=(4, 4, 3)))])
        with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": mp}), patch(
            "jarvis.gestos_globais.os.path.isfile", return_value=True
        ), patch("jarvis.gestos_globais.MouseWindows", return_value=self.Mouse()), patch(
            "jarvis.gestos_globais.criar_detector", return_value=detector
        ), patch(
            "jarvis.gestos_globais.abrir_camera", return_value=captura
        ), patch("jarvis.gestos_globais.parada_solicitada", return_value=True):
            codigo = g.executar()
        self.assertEqual(codigo, 0)
        self.assertTrue(captura.released)

    def test_camera_parada_gera_erro(self):
        cv2, mp = self._modulos()
        captura = self.Captura([(False, None)])
        with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": mp}), patch(
            "jarvis.gestos_globais.os.path.isfile", return_value=True
        ), patch("jarvis.gestos_globais.MouseWindows", return_value=self.Mouse()), patch(
            "jarvis.gestos_globais.criar_detector", return_value=self.Detector([])
        ), patch("jarvis.gestos_globais.abrir_camera", return_value=captura), patch(
            "jarvis.gestos_globais.parada_solicitada", return_value=False
        ), patch("jarvis.gestos_globais.time.sleep"):
            with self.assertRaises(RuntimeError):
                g.executar()
        self.assertTrue(captura.released)

    def test_modelo_ausente(self):
        with patch("jarvis.gestos_globais.os.path.isfile", return_value=False):
            with self.assertRaises(RuntimeError):
                g.executar()

    def test_dependencia_ausente(self):
        with patch("jarvis.gestos_globais.os.path.isfile", return_value=True), patch.dict(
            sys.modules, {"cv2": None, "mediapipe": None}
        ):
            with self.assertRaises(RuntimeError) as erro:
                g.executar()
        self.assertIn("requirements-gestos.txt", str(erro.exception))

    def test_loop_para_quando_hud_morre(self):
        cv2, mp = self._modulos()
        detector = self.Detector([])
        captura = self.Captura([(True, types.SimpleNamespace(shape=(4, 4, 3)))])
        with patch.dict(sys.modules, {"cv2": cv2, "mediapipe": mp}), patch(
            "jarvis.gestos_globais.os.path.isfile", return_value=True
        ), patch("jarvis.gestos_globais.MouseWindows", return_value=self.Mouse()), patch(
            "jarvis.gestos_globais.criar_detector", return_value=detector
        ), patch("jarvis.gestos_globais.abrir_camera", return_value=captura), patch(
            "jarvis.gestos_globais.parada_solicitada", return_value=False
        ), patch("jarvis.gestos_globais.pai_vivo", return_value=False):
            codigo = g.executar(pai_pid=1234)
        self.assertEqual(codigo, 0)
        self.assertTrue(captura.released)

    def test_pai_vivo_sem_pid(self):
        self.assertTrue(g.pai_vivo(0))

    def test_pai_vivo_com_pid_atual(self):
        self.assertTrue(g.pai_vivo(os.getpid()))

    def test_pai_vivo_com_pid_inexistente(self):
        self.assertFalse(g.pai_vivo(99999999))

    def test_main_encaminha_argumentos(self):
        with patch("jarvis.gestos_globais.executar", return_value=0) as executar:
            self.assertEqual(
                g.main(["--camera", "2", "--sem-clique", "--janela", "--pai-pid", "77"]),
                0,
            )
        executar.assert_called_once_with(
            camera=2, sem_clique=True, janela=True, pai_pid=77
        )

    def test_main_erro_retorna_um(self):
        with patch("jarvis.gestos_globais.executar", side_effect=RuntimeError("falhou")):
            self.assertEqual(g.main([]), 1)


if __name__ == "__main__":
    unittest.main()
