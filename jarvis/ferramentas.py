"""Ferramentas reais: noticias, e-mails, OpenCode e travas de confirmacao."""
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from .config import PASTA_BASE, SESSAO_HUD, TEMPO_NUCLEO
from .estado import estado
from .texto import limpar_resposta, normalizar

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


def chamar_opencode(texto):
    """Nucleo local com -c; se falhar ou demorar, cai no OpenRouter."""
    from .cerebro import chamar_reserva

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

    linhas = [linha.strip() for linha in (resultado.stdout or "").splitlines() if linha.strip()]
    itens = []
    for indice, linha in enumerate(linhas):
        if not linha.startswith("De:"):
            continue
        assunto = ""
        if indice + 1 < len(linhas) and linhas[indice + 1].startswith("Assunto:"):
            assunto = linhas[indice + 1]
        itens.append(f"{linha} ({assunto})" if assunto else linha)
    itens = itens[:3]
    if not itens:
        detalhe = (resultado.stderr or "").strip()[:120]
        return "Não consegui ler seus e-mails, senhor." + (f" {detalhe}" if detalhe else "")
    return "Últimos e-mails, senhor: " + " | ".join(itens)


def eh_acao(texto):
    t = normalizar(texto)
    if re.search(r"\b(noticias|novidades|manchetes|resumo do dia)\b", t):
        return True
    if re.search(
        r"\b(ler|leia|lea|liste|listar|mostre|mostrar|verifique|verificar|"
        r"cheque|checa|checar|veja|ve|conte|conta)\b"
        r".{0,40}\b(e-?mails?|caixa de entrada|inbox)\b",
        t,
    ):
        return True
    if re.search(
        r"\b(abra|abre|abrir|crie|criar|edite|editar|apague|apagar|mova|mover|"
        r"organize|organizar|salve|salvar|rode|execute|executar|envie|enviar|delete|deletar)\b",
        t,
    ):
        return True
    return False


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
        linhas = [
            linha.strip()
            for linha in (resultado.stdout or "").splitlines()
            if re.match(r"^\d+\.", linha.strip())
        ]
        if not linhas:
            return "Não consegui buscar notícias agora, senhor."
        return "Cinco destaques, senhor: " + " ".join(linhas[:5])[:420]

    if re.search(r"\be-?mails?\b|\bcaixa de entrada\b|\binbox\b", t):
        return ler_emails()

    return chamar_opencode(texto)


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


PEDIDO_DE_LEITURA = re.compile(
    r"\b(ler|leia|listar|liste|mostrar|mostre|resumir|resuma|verificar|verifique|"
    r"checar|cheque|quais|o que chegou)\b.{0,60}\b"
    r"(e-?mails?|caixa de entrada|inbox|noticias|manchetes)\b"
)

VERBOS_DE_ACAO = re.compile(
    r"\b(crie|criar|escreva|escrever|salve|salvar|edite|editar|apague|apagar|"
    r"mova|mover|envie|enviar|responda|responder|marque|marcar|organize|"
    r"organizar|mande|mandar|execute|executar|rode|rodar|instale|instalar|"
    r"baixe|baixar|abra|abrir)\b"
)


def pedido_autoriza_acao(texto):
    """Um turno que so pede leitura nao pode autorizar acoes disparadas por conteudo."""
    normalizado = normalizar(texto)
    if not PEDIDO_DE_LEITURA.search(normalizado):
        return True
    return bool(VERBOS_DE_ACAO.search(normalizado))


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
        if not pedido_autoriza_acao(estado.get("ultimo_usuario", "")):
            return (
                "Não vou iniciar uma ação a partir do conteúdo de um e-mail ou notícia, "
                "senhor. Se deseja isso, peça diretamente em uma nova mensagem."
            )
        return registrar_pendencia(nome, argumentos, descricao_acao(nome, argumentos))

    if nome == "delegar_ao_opencode":
        if not pedido_autoriza_acao(estado.get("ultimo_usuario", "")):
            return (
                "Não vou executar uma ação a partir do conteúdo de um e-mail ou notícia, "
                "senhor. Se deseja isso, peça diretamente em uma nova mensagem."
            )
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
