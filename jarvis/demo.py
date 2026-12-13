"""Modo demonstração: HUD funcional sem credenciais, rede ou microfone.

Ativado com `python hud_jarvis.py --demo` (ou `JARVIS_DEMO=1`). Serve para
qualquer pessoa abrir a interface e conversar sem chaves de API, sem Gmail e
sem microfone. Todas as respostas são fictícias e identificadas como tal.
"""

import os
import sys

from .texto import normalizar

ativo = False


AVISO = "Modo demonstração: resposta simulada, sem credenciais e sem rede."


_EMAILS_FICTICIOS = [
    {
        "id": "demo-1",
        "remetente": "equipe@exemplo.com",
        "assunto": "Relatório semanal de engenharia",
        "data": "seg, 14 dez 2026",
    },
    {
        "id": "demo-2",
        "remetente": "alertas@exemplo.com",
        "assunto": "Backup concluído com sucesso",
        "data": "sáb, 13 dez 2026",
    },
    {
        "id": "demo-3",
        "remetente": "rh@exemplo.com",
        "assunto": "Convite para conversa técnica",
        "data": "sex, 12 dez 2026",
    },
]


_NOTICIAS_FICTICIAS = (
    "Manchetes simuladas: avanço em energia solar, nova versão de Python e "
    "expansão do setor de dados. Nada disso é real; é apenas demonstração."
)


def ativar():
    """Liga o modo demonstração de forma idempotente."""
    global ativo
    ativo = True
    return ativo


def desativar():
    """Desliga o modo demonstração; usado pelos testes."""
    global ativo
    ativo = False
    return ativo


def configurar_por_argumentos(argumentos=None):
    """Lê `--demo` da linha de comando ou a variável JARVIS_DEMO."""
    argumentos = sys.argv[1:] if argumentos is None else list(argumentos)
    if "--demo" in argumentos or os.environ.get("JARVIS_DEMO") == "1":
        ativar()
    return ativo


def resposta(texto):
    """Resposta fictícia e determinística por assunto, sem tocar em modelo algum."""
    t = normalizar(texto)

    if any(palavra in t for palavra in ("e-mail", "email", "caixa de entrada", "correio")):
        return ("Na demonstração, a caixa de entrada é fictícia: três mensagens, "
                "nenhuma urgente. Nenhum dado real foi acessado.")
    if any(palavra in t for palavra in ("noticia", "manchete", "resumo do dia")):
        return _NOTICIAS_FICTICIAS
    if any(palavra in t for palavra in ("clima", "temperatura", "tempo hoje")):
        return "Clima simulado: vinte e oito graus, céu limpo e vento fraco."
    if any(palavra in t for palavra in ("status", "sistema", "diagnostico", "saude")):
        return ("Sistemas nominais em modo demonstração: núcleo simulado, sem "
                "credenciais e sem microfone.")
    if any(palavra in t for palavra in ("piada", "conta uma")):
        return "Por que o programador foi ao médico? Porque estava com um bug no sistema."
    if any(palavra in t for palavra in ("quem e voce", "seu nome", "o que voce faz",
                                        "se apresente")):
        return ("Sou o J.A.R.V.I.S., assistente local. Nesta demonstração eu respondo "
                "sem chaves de API, sem e-mail e sem microfone.")
    if any(palavra in t for palavra in ("obrigad", "valeu", "agradec")):
        return "À disposição, senhor."
    if any(palavra in t for palavra in ("tchau", "adeus", "ate logo")):
        return "Até logo, senhor."
    return ("Esta é uma resposta simulada do modo demonstração. Nenhuma credencial "
            "foi usada e nenhuma ação real foi executada.")


def emails(limite=3):
    """Lista de e-mails fictícios, no mesmo formato do módulo real."""
    return _EMAILS_FICTICIOS[:max(0, int(limite))]


def noticias():
    """Manchetes fictícias para o painel e para as ferramentas."""
    return _NOTICIAS_FICTICIAS
