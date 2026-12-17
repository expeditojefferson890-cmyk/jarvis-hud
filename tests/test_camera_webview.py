"""Testes da permissao de camera no WebView2 e dos arquivos da HUD."""

import os
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jarvis import servidor  # noqa: E402


class EventoFalso:
    """Imita o evento .NET que aceita += handler."""

    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self


class CoreFalso:
    def __init__(self):
        self.PermissionRequested = EventoFalso()


class JanelaFalsa:
    def __init__(self, core=None, falhar=False):
        self.gui = types.SimpleNamespace(
            webview=types.SimpleNamespace(CoreWebView2=core)
        )
        if falhar:
            self.gui = None


class AplicarPermissao(unittest.TestCase):
    def test_libera_camera_e_microfone(self):
        core = CoreFalso()
        servidor.aplicar_permissao_camera(core, ("Camera", "Microphone"), "Allow")
        handler = core.PermissionRequested.handlers[0]

        pedido = types.SimpleNamespace(PermissionKind="Camera", State="Deny")
        handler(None, pedido)
        self.assertEqual(pedido.State, "Allow")

        pedido_mic = types.SimpleNamespace(PermissionKind="Microphone", State="Deny")
        handler(None, pedido_mic)
        self.assertEqual(pedido_mic.State, "Allow")

    def test_nao_mexe_em_outras_permissoes(self):
        core = CoreFalso()
        servidor.aplicar_permissao_camera(core, ("Camera",), "Allow")
        handler = core.PermissionRequested.handlers[0]

        pedido = types.SimpleNamespace(PermissionKind="Geolocation", State="Deny")
        handler(None, pedido)
        self.assertEqual(pedido.State, "Deny")

    def test_args_quebrado_nao_propaga_erro(self):
        core = CoreFalso()
        servidor.aplicar_permissao_camera(core, ("Camera",), "Allow")
        handler = core.PermissionRequested.handlers[0]
        handler(None, types.SimpleNamespace())  # sem PermissionKind


class HabilitarCamera(unittest.TestCase):
    def test_sem_webview2_retorna_false(self):
        with patch("jarvis.servidor._enums_webview2", return_value=None):
            self.assertFalse(servidor.habilitar_camera_webview(JanelaFalsa(), espera=0.1))

    def test_sucesso_registra_handler(self):
        tipo = types.SimpleNamespace(Camera="Camera", Microphone="Microphone")
        estado = types.SimpleNamespace(Allow="Allow")
        core = CoreFalso()
        janela = JanelaFalsa(core=core)
        with patch(
            "jarvis.servidor._enums_webview2", return_value=(tipo, estado)
        ):
            ok = servidor.habilitar_camera_webview(janela, espera=0.5)
        self.assertTrue(ok)
        self.assertEqual(len(core.PermissionRequested.handlers), 1)

    def test_janela_sem_gui_espera_e_desiste(self):
        tipo = types.SimpleNamespace(Camera="Camera", Microphone="Microphone")
        estado = types.SimpleNamespace(Allow="Allow")
        with patch("jarvis.servidor._enums_webview2", return_value=(tipo, estado)):
            ok = servidor.habilitar_camera_webview(JanelaFalsa(falhar=True), espera=0.3)
        self.assertFalse(ok)

    def test_core_ausente_espera_e_desiste(self):
        tipo = types.SimpleNamespace(Camera="Camera", Microphone="Microphone")
        estado = types.SimpleNamespace(Allow="Allow")
        with patch("jarvis.servidor._enums_webview2", return_value=(tipo, estado)):
            ok = servidor.habilitar_camera_webview(JanelaFalsa(core=None), espera=0.3)
        self.assertFalse(ok)


class ArquivosDosGestos(unittest.TestCase):
    def setUp(self):
        self.pasta = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "jarvis",
            "web",
            "gestos",
        )

    def test_arquivos_obrigatorios_existem(self):
        for nome in (
            "gestos.js",
            "vision_bundle.mjs",
            "hand_landmarker.task",
            os.path.join("wasm", "vision_wasm_internal.js"),
            os.path.join("wasm", "vision_wasm_internal.wasm"),
        ):
            caminho = os.path.join(self.pasta, nome)
            self.assertTrue(os.path.isfile(caminho), nome)
            self.assertGreater(os.path.getsize(caminho), 0, nome)

    def test_servidor_entrega_o_modulo(self):
        cliente = servidor.app.test_client()
        resposta = cliente.get("/static/gestos/gestos.js")
        self.assertEqual(resposta.status_code, 200)
        self.assertIn("javascript", resposta.headers.get("Content-Type", ""))

    def test_wasm_com_mime_correto(self):
        cliente = servidor.app.test_client()
        resposta = cliente.get("/static/gestos/wasm/vision_wasm_internal.wasm")
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(resposta.headers.get("Content-Type"), "application/wasm")

    def test_hud_tem_botao_do_controle_global(self):
        cliente = servidor.app.test_client()
        corpo = cliente.get("/").data.decode("utf-8")
        self.assertIn("gestos_globais_botao", corpo)
        self.assertIn("NOTEBOOK: DESLIGADO", corpo)


if __name__ == "__main__":
    unittest.main()
