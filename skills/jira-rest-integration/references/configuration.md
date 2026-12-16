# Configuração, transporte e limites

## `.jira-integration`

Fica na raiz do checkout atual ou, fora do Git, no diretório atual. Sem aspas:

```env
JIRA_URL=https://empresa.atlassian.net
JIRA_EMAIL=email@empresa.com
JIRA_API_TOKEN=token
```

- `JIRA_URL` precisa ser `https://`, sem usuário, senha, `?` ou `#`.
- São aceitos comentários com `#`, linhas em branco, CRLF e valores com `=`. Outras chaves são ignoradas.
- Linha fora do formato, valor vazio ou entre aspas e chave repetida com valores diferentes são erro. A mensagem cita a linha e a chave, nunca o valor.
- O helper lê o arquivo por parsing. Nunca o carregue com `source`.
- Depois de editar o arquivo, execute `jira_init` de novo.

### De onde as credenciais não vêm

Variáveis `JIRA_URL`, `JIRA_EMAIL` e `JIRA_API_TOKEN` do ambiente são descartadas, e arquivos de outro checkout não são procurados. Uma worktree nova precisa do próprio arquivo: peça ao usuário que o crie, sem copiar de outro lugar.

Ao mudar de projeto no mesmo shell, o helper recarrega o contexto. Se o novo projeto não tiver um arquivo válido, as credenciais anteriores são descartadas e a chamada falha.

### Aviso do Git

`jira_init` avisa em stderr em dois casos. Repasse o aviso ao usuário antes de prosseguir, e só faça a correção se ele pedir.

| Situação | Correção |
|---|---|
| O arquivo não está coberto pelo `.gitignore` | Acrescentar `.jira-integration` ao `.gitignore` |
| O arquivo já está rastreado pelo Git | O `.gitignore` não basta: `git rm --cached .jira-integration`, acrescentar ao `.gitignore` e, se ele já entrou em algum commit, revogar o token |

## Chamadas manuais com `jira_curl`

Use quando não houver função para a operação. `jira_curl` é o curl com a autenticação e aceita as opções comuns dele. Monte o endereço com uma função de URL, sempre entre aspas:

```bash
jira_curl "$(jira_api_url "issue/PROJ-123" "fields=summary,status")"
jira_curl "$(jira_agile_url "board/7")"
jira_curl "$(jira_software_url "board/7/issue" "jql=key = PROJ-123" "fields=status")"
```

| Função | Base | Para |
|---|---|---|
| `jira_api_url` | `/rest/api/3` | Issues, busca, comentários, campos |
| `jira_agile_url` | `/rest/agile/1.0` | Dados dos boards, sprints e movimentação entre backlog, board e sprint |
| `jira_software_url` | `/rest/software/1.0` | Só leitura das issues de um board (`board/ID/issue`), do backlog (`board/ID/backlog`) e de um sprint (`sprint/ID/issue`) |

As funções de URL aceitam caminho com ou sem barra inicial, codificam cada `nome=valor` e, sem argumentos, devolvem a base sem barra final. Uma URL escrita à mão com `?` e sem aspas é expandida como curinga pelo Zsh.

As leituras de issues do board e do backlog pela API Agile estão em retirada e param em 30/01/2027. Não as use, nem endpoints internos como `/rest/greenhopper`.

Diferenças em relação às outras funções:

- Um erro HTTP devolve `0`. Confira o status com `-w '\n%{http_code}\n'` ou use `--fail`.
- Recusa local devolve `1`. Fora isso, o código é o do próprio curl.
- Não há repetição nem limite de tempo total, para não cortar downloads.
- POST, PUT e DELETE são escritas, exceto em `search/jql` e `issue/bulkfetch`.

Para enviar um corpo, use `--data @-`, com o JSON na entrada padrão.

São recusados, antes do envio: endereço de outra origem que não a de `JIRA_URL`, opções que trocam ou expõem a credencial (`-u`, `-K`, `-n`, `-v`, `--trace`, `--location-trusted`, `--next`), TLS sem verificação (`-k`) e qualquer opção desconhecida. O `.curlrc` é ignorado. Se houver proxy, configure `HTTPS_PROXY`.

Não duplique em comandos avulsos o que uma função já faz, não imprima `JIRA_API_TOKEN` e não exporte as variáveis `JIRA_*`.

## Tempo

Variáveis opcionais do shell, em segundos. Não pertencem ao `.jira-integration`.

| Variável | Padrão | Limita |
|---|---|---|
| `JIRA_CONNECT_TIMEOUT` | 10 | Conexão e TLS |
| `JIRA_MAX_TIME` | 60 | Requisição JSON completa. Não vale para `jira_curl` |
| `JIRA_STALL_TIMEOUT` | 60 | Transferência parada |
| `JIRA_MAX_ATTEMPTS` | 4 | Tentativas de uma leitura. `1` desliga a repetição |
| `JIRA_RETRY_BUDGET` | 60 | Soma das esperas entre tentativas |
| `JIRA_VERIFY_ATTEMPTS` | 4 | Leituras do board, ou da busca de uma criação incerta, até o resultado aparecer. De 1 a 10 |

```bash
JIRA_MAX_TIME=120 jira_search_all "project = PROJ ORDER BY key" 500 "summary"
```

Tempo esgotado na conexão devolve `11`. Depois do envio de uma escrita, devolve `12`. Opções de tempo passadas a `jira_curl` prevalecem.

## Limite de requisições

Em `429` ou `503` com `Retry-After`, o helper repete sozinho, com espera crescente, só o que não altera o Jira. Uma escrita nunca é repetida: em `69` (HTTP 429), aguarde o tempo informado em stderr e então decida. Não crie laços de repetição por fora.

A repetição exige curl 7.84 ou superior. Com versões anteriores, o erro é devolvido na primeira resposta.
