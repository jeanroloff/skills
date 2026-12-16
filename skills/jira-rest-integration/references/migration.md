# Migração de versões anteriores

Para quem tem scripts, anotações ou hábitos da primeira versão do helper, que só tinha funções da API core e devolvia o código do curl ou do jq. Nomes, argumentos posicionais e o JSON de sucesso das funções antigas continuam iguais, exceto no que está abaixo.

## Mudanças que podem quebrar um script

| Antes | Agora | O que fazer |
|---|---|---|
| Uma resposta HTTP de erro devolvia `0`, com o corpo em stdout | Devolve o código da tabela do `SKILL.md`, com stdout vazio e o diagnóstico em stderr | Teste o código de saída. Não procure `errorMessages` em stdout |
| `jira_search` usava `/rest/api/3/search` | Usa `/rest/api/3/search/jql`. A resposta não traz `total`, `startAt` nem `maxResults` | Troque `.total` por `jira_search_all` e `.count`, com `complete: true` |
| `jira_search` trazia todos os campos navegáveis | Traz sete campos comuns | Informe os campos no terceiro argumento |
| `jira_search` devolvia `0` com uma página cortada | Devolve `14`, com os dados em stdout | Trate `14` como resultado parcial |
| `jira_search` aceitava limite `0` e JQL sem restrição | Limite de 1 a 999999. A API recusa JQL só com `ORDER BY` | Para contar, use `jira_search_all` |
| `jira_curl` aceitava qualquer endereço e opção | Só a origem de `JIRA_URL`. `-u`, `-K`, `-n`, `-v`, `-k`, `--next`, `--trace`, `--location-trusted` e opções desconhecidas são recusadas com `1`. O `.curlrc` é ignorado | Use o curl comum para outros sites. Configure proxy em `HTTPS_PROXY` |
| `JIRA_URL` podia ser `http://` | Só `https://`, sem usuário, senha, `?` ou `#` | Corrija `.jira-integration` |
| Valor entre aspas, linha fora do formato e chave repetida passavam | São erro em `jira_init` | Corrija `.jira-integration` |
| `JIRA_URL`, `JIRA_EMAIL` e `JIRA_API_TOKEN` do ambiente eram aceitas | São descartadas. O contexto vem do arquivo da raiz atual e é recarregado ao mudar de projeto | Crie o arquivo em cada checkout ou worktree |
| As variáveis `JIRA_*` podiam estar exportadas para outros programas | O helper retira a exportação | Não dependa delas em subprocessos |
| `jira_api_url` sem argumento terminava em `/` | Devolve a base sem barra final | `"$(jira_api_url)/issue/..."` funciona. Não concatene sem a barra |
| `jira_transition_issue` enviava qualquer texto | Só aceita o ID numérico | Use `jira_transition_to` com o nome do status |
| `jira_create_issue` sem descrição enviava um ADF inválido | A descrição vazia é omitida | Nada |
| `jira_add_comment` aceitava texto vazio | Recusa com `10` | Nada |
| Quebras de linha iam dentro de um único nó de texto | Linha em branco separa parágrafos, e as demais viram quebra de linha | Nada |
| `jira_edit_issue_file` enviava qualquer arquivo | Só aceita um objeto com `fields`, `update`, `historyMetadata` ou `properties` | Remova outras chaves, como `transition` |
| Não havia limite de tempo | Requisição JSON: 60 s. Conexão: 10 s | Ajuste `JIRA_MAX_TIME` e `JIRA_CONNECT_TIMEOUT` |

Um trecho que conferia o erro pelo texto passa a conferir o código:

```bash
if resumo="$(jira_issue_summary PROJ-123)"; then
  printf '%s\n' "$resumo"
else
  printf 'Falha %s\n' "$?" >&2
fi
```

## Operações manuais que ganharam função

| Antes | Agora |
|---|---|
| `jira_curl` com `?fields=` | `jira_issue_fields`, `jira_issue_state` |
| `jira_curl` em `search/jql` | `jira_search`, `jira_search_all` |
| `jira_curl` em `myself` e `assignee` | `jira_myself`, `jira_assign` |
| `jira_transition_names`, escolha do ID e `jira_transition_issue` | `jira_transition_to` |
| `jira_curl` em `/rest/agile/1.0/board/ID/issue` para mover | `jira_move_to_board` |
| `jira_curl` em `/rest/agile/1.0/sprint/ID/issue` para mover | `jira_move_to_sprint` |
| Leitura de issues do board ou do backlog pela API Agile | `jira_board_places`, ou `jira_curl` com `jira_software_url` |
| `jira_fields` antes de editar | `jira_create_fields`, `jira_edit_fields` |

As chamadas manuais a `jira_curl` continuam válidas, dentro das restrições acima.

## `.jira-memories`

Arquivos antigos continuam legíveis. Para aproveitar `--known`, `--defaults` e o board padrão, acrescente `site`, `board` e o `to` de cada transição, como em [memory.md](memory.md).
