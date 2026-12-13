# Changelog

Todas as mudancas relevantes do J.A.R.V.I.S. ficam registradas aqui.
O formato segue, de forma simplificada, o Keep a Changelog.

## [1.0.0] - 2026-12-12

### Adicionado

- Pacote `jarvis/` com modulos separados: `config`, `texto`, `memoria`, `estado`,
  `ferramentas`, `cerebro`, `audio`, `saude` e `servidor`.
- Interface web em `jarvis/web/` (`index.html`, `style.css`, `app.js`).
- Autorizacao do Gmail por OAuth2 com a API oficial (`gerenciador_emails.py`).
- `autorizar_gmail.py` para a autorizacao inicial e renovacao do token.
- Endpoint `/api/saude` e painel de saude na HUD.
- `doctor.py` para diagnostico de ambiente, dependencias, FFmpeg e credenciais.
- CI no GitHub Actions com lint, pyflakes, testes e cobertura minima.
- Suite com 187 testes e cobertura de 73% do pacote `jarvis/` (audio, cerebro,
  clima, rotas, doctor, e-mails, memoria, noticias, saude e texto).
- `requirements-test.txt`, `pyproject.toml`, `.editorconfig`, `SECURITY.md`,
  `ARCHITECTURE.md`, `TROUBLESHOOTING.md` e `LICENSE`.
- Trava contra injeção de prompt: conteudo de e-mail/noticia e tratado como dado
  nao confiavel e nao autoriza ferramentas sozinho.

### Alterado

- `hud_jarvis.py` virou apenas o ponto de entrada da HUD.
- `ler_emails.py` e `assistente_email.py` usam o mesmo modulo de e-mail.
- Autostart passou a abrir a HUD (`hud_jarvis.py`), nao mais o `voz.py`.
- Console do Windows forca UTF-8 para nao quebrar com emoji em assuntos.

### Corrigido

- `PASTA_BASE` do pacote aponta para a raiz do projeto.
- IDs de e-mail tratados como texto (IDs do Gmail).
- URL da API da Groq e remocao de bloco morto no cerebro.
- Exibicao de remetente e assunto na ferramenta de e-mail por voz.

### Seguranca

- Token local `X-Jarvis-Token` em toda escrita da HUD.
- `.env`, `credentials.json` e `token.json` fora do Git.
- Permissao de leitura/edicao de `.env` negada ao agente.
