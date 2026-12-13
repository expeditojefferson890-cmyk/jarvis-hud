# Seguranca

## Modelo de ameaca

O J.A.R.V.I.S. roda na maquina do Senhor, com acesso a e-mail, arquivos,
microfone e comandos locais. As ameacas relevantes sao:

1. **Site malicioso na mesma maquina** tentando chamar a HUD.
2. **Conteudo nao confiavel** (e-mail, noticia, pagina) tentando instruir o
   modelo a executar acoes.
3. **Vazamento de credenciais** por Git, log, copia de arquivo ou terminal.
4. **Acao destrutiva** por engano ou por voz ambigua.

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
- Fazer backup do projeto e das credenciais em local separado.

## Reporte

Este e um projeto privado. Falhas devem ser corrigidas diretamente pelo
proprietario, sem publicacao de detalhes ou credenciais.
