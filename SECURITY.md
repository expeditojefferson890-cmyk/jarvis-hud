# Seguranca

## Modelo de ameaca

O J.A.R.V.I.S. roda na maquina do Senhor, com acesso a e-mail, arquivos,
microfone e comandos locais. As ameacas relevantes sao:

1. **Site malicioso na mesma maquina** tentando chamar a HUD.
2. **Conteudo nao confiavel** (e-mail, noticia, pagina) tentando instruir o
   modelo a executar acoes.
3. **Vazamento de credenciais** por Git, log, copia de arquivo ou terminal.
4. **Acao destrutiva** por engano ou por voz ambigua.
5. **Camera capturada sem consentimento** pelos gestos.
6. **Clique involuntario** do controle global de gestos em outro aplicativo.

## Controles implementados

- O servidor aceita apenas `127.0.0.1` e exige `X-Jarvis-Token` em POST, PUT,
  PATCH e DELETE. O token e aleatorio por execucao e vai no HTML servido.
- `.env`, `credentials.json` e `token.json` ficam fora do Git.
- O agente tem leitura e edicao de `.env` negadas na configuracao.
- Exclusao, envio, movimentacao e edicao exigem duas confirmacoes explicitas,
  com expiracao de 90 segundos.
- Conteudo de ferramentas e marcado como dado nao confiavel no prompt.
- Ferramentas de acao nao podem ser disparadas por um turno que so pede leitura
  de e-mail ou noticia.
- O Gmail usa OAuth2 com escopos minimos (`gmail.modify` e `gmail.send`).
- Logs nao registram valores de credenciais.
- `backup.py` exclui `.env`, credenciais, banco, cache, logs e audio por padrao;
  um teste automatizado garante que os segredos nao entram no `.zip`.
- `pip-audit` roda no CI e localmente; a suite atual nao tem vulnerabilidades
  conhecidas nas dependencias fixadas.
- A camera dos gestos so abre quando o Senhor clica em **ATIVAR CÂMERA** e e
  liberada ao desligar. O modelo roda local (WASM), nenhum quadro e transmitido
  nem gravado, e o WebView2 so recebe permissao de camera/microfone para a HUD
  em `127.0.0.1`.
- O controle global de gestos so sobe por `POST /api/gestos_globais` com o token
  local ou por comando explicito `python -m jarvis.gestos_globais`, em processo
  separado e sem rede. Ele encerra ao fechar a HUD, pelo atalho **Ctrl+Alt+Q** ou
  pelo proprio botao. O punho pausa movimento e clique; ainda assim, o clique
  ocorre onde o cursor estiver, entao use o atalho de parada antes de sair.

## Riscos residuais

- O `.env` e o `token.json` ficam em texto puro no disco. Recomenda-se ACL
  restrita ao usuario e backup em cofre.
- O app OAuth em modo "Testing" no Google Cloud expira o refresh token em sete
  dias. Publicar/verificar o app ou reautorizar periodicamente e necessario.
- O `opencode.json` libera comandos e diretorios externos para o agente. E uma
  escolha de autonomia; qualquer reducao deve ser feita com teste.
- Nao ha assinatura de codigo nem sandbox de processo.

## Boas praticas

- Nunca colar tokens, chaves ou conteudo de `.env` em chat, issue ou log.
- Revisar pedidos de voz que envolvam apagar, mover, enviar ou editar.
- Manter o Windows, o Python e as dependencias atualizados.
- Rodar `python doctor.py` depois de mudar de maquina ou de microfone.
- Rodar `python -m pip_audit -r requirements.txt --progress-spinner off` e
  `python -m pip_audit -r requirements-gestos.txt --progress-spinner off` de vez
  em quando e depois de instalar algo novo.
- Fazer backup do projeto com `python backup.py` e guardar os segredos em cofre
  ou pacote protegido por senha, separado do codigo.

## Reporte

Este e um projeto pessoal, publicado como portfolio. Falhas devem ser corrigidas
diretamente pelo proprietario, sem publicacao de detalhes ou credenciais. Se o
repositorio for publico, abra uma issue sem dados sensiveis.
