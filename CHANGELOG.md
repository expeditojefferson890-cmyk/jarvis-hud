# Changelog

Todas as mudancas relevantes do J.A.R.V.I.S. ficam registradas aqui.
O formato segue, de forma simplificada, o Keep a Changelog.

## [1.1.0] - 2026-12-12

### Adicionado

- **Modo demonstração** (`python hud_jarvis.py --demo` ou `JARVIS_DEMO=1`):
  responde com dados fictícios sem chaves, sem rede e sem microfone. A HUD exibe
  o selo de sistemas simulados; útil para avaliação e portfólio.
- Licença MIT, substituindo a licença proprietária.
- `env.exemplo` com os nomes das variáveis, sem valores.
- `docs/COMO-GRAVAR.md` com roteiro de captura de tela e GIF.
- `docs/hud.png` com a captura da HUD em modo demonstração.
- README reescrito para portfólio: badges, diagrama em Mermaid, tabela de
  decisões de engenharia, modo demo e limitações honestas.
- `backup.py`: gera um `.zip` com código, documentação e testes, deixando de fora
  `.env`, credenciais OAuth, banco, cache, logs, áudio e histórico (salvo com
  `--com-historico`). Testado para não vazar segredos.
- `tarefas.ps1`: atalho único para lint, pyflakes, testes, cobertura, `doctor` e
  backup.
- `.pre-commit-config.yaml` com hooks locais de ruff, pyflakes e testes.
- CI agora roda `pip-audit` e cancela execuções antigas do mesmo branch.

### Alterado

- HUD redesenhada (MARK VIII): paleta ciano com acento dourado, tipografia
  embarcada (Orbitron, Rajdhani e Share Tech Mono), três colunas, cartões com
  cantos técnicos, relógio legível e reator mais limpo. Fontes agora são locais,
  sem depender do Google Fonts em tempo de execução.
- `litellm` removido (24 vulnerabilidades conhecidas e uso apenas como reserva).
  A reserva do OpenRouter passa a usar `urllib` direto, como o restante do
  projeto; `assistente_email.py` também deixou de depender dele.
- `requests` atualizado para 2.33.0, corrigindo duas vulnerabilidades.
- `waitress` fixado em 3.0.2.
- Cobertura mínima do projeto elevada de 55% para 80% (real: 82%).
- `MODELO_RESERVA` corrigido para `openrouter/free`.

### Testes

- Suite passou de 187 para **261 testes**, com cobertura de **82%** do pacote
  `jarvis/`. Novos testes para `backup`, `config`, `estado`, cache de memória,
  ferramentas, reserva do OpenRouter e modo demonstração.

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
