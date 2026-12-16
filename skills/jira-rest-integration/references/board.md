# Board e backlog

Siga antes a seção "Autorização" do `SKILL.md`.

`BOARD` é o número do board, informado pelo usuário ou guardado em `.jira-memories`. Nunca o deduza. Com um valor da memória, passe o objeto com o contexto, descrito em [memory.md](memory.md), para o helper conferir.

As chaves vão em um só argumento, separadas por vírgula.

## Onde as issues estão

```bash
jira_board_places 7 "PROJ-123,PROJ-130"
jira_board_places 7 "PROJ-130" board
```

| `place` | Significado |
|---|---|
| `board` | No board, fora do backlog |
| `backlog` | No backlog do board |
| `sprint` | Em um sprint futuro |
| `outside` | Em board Scrum, sem sprint |
| `absent` | Ausência comprovada |
| `unknown` | Sem conclusão. `reason`: `visibility` (a conta pode não enxergar o board), `indexing` (índice atrasado), `incomplete` ou `backlog` (leitura recusada) |

`notFound` lista chaves inexistentes ou sem permissão. Com o terceiro argumento, `board` ou `backlog`, a função relê por alguns segundos até as issues chegarem ao lugar esperado. O código `14` indica que alguma não foi confirmada. Isso não autoriza repetir a movimentação: a leitura pode só estar atrasada.

A listagem do board inclui issues do backlog. Por isso, ela não serve sozinha como prova, e tampouco status, rank ou lista vazia.

## Mover do backlog para o board

```bash
jira_move_to_board --plan 7 "PROJ-123,PROJ-124"
jira_move_to_board 7 "PROJ-123,PROJ-124" > "${TMPDIR:-/tmp}/movimentacao.json"
```

**Efeitos.** Em um board Kanban, a issue vai para a primeira coluna, o que pode mudar o status dela. `previousStatus` guarda o anterior. Em um board Scrum, a operação não escolhe sprint. Não substitua a movimentação por uma edição de status ou de rank.

A função elimina chaves repetidas, envia lotes de até 50, só move o que está comprovadamente no backlog desse board e para no primeiro lote recusado ou sem resposta. Depois, confere pela leitura do board e do backlog.

O relatório segue o formato descrito em [writing.md](writing.md), com uma etapa `move`:

- `lots`: código de cada lote, ou `null` se não foi enviado.
- `issues`: `state`, `place`, `status` e, quando houver, `reason` de cada chave.
- `reconciled: false`: o Jira não aceitou a leitura sem atraso, e o lugar mostrado pode ser o anterior.

Para continuar, repita o comando com `--resume ARQUIVO`. Issues `uncertain` só são reenviadas com `--resend move`, depois da decisão do usuário.

## Devolver ao backlog

São dois casos. Para deixar uma issue nova no backlog, crie-a e não a mova. Para devolver uma que já está no board:

```bash
jira_move_to_backlog --plan 7 "PROJ-130"
jira_move_to_backlog 7 "PROJ-130"
```

**Efeitos.** A issue sai de sprint ativo ou futuro. Sem `--allow-sprint-removal`, ela não é enviada e fica com `reason: "sprintRemoval"`. Só acrescente a opção quando o usuário aceitar esse efeito. O sprint anterior aparece no plano, e a função não o restaura. Em um board sem sprints, a devolução pode mudar o status.

O backlog só lista issues abertas. Uma issue concluída pode ficar `uncertain` mesmo com o envio aceito.

## Criar e levar ao destino

```bash
cat > "${TMPDIR:-/tmp}/nova-issue.json" <<'JSON'
{"fields": {"project": {"key": "PROJ"}, "issuetype": {"name": "Task"}, "summary": "Resumo da issue"}}
JSON
jira_create_and_place --plan "${TMPDIR:-/tmp}/nova-issue.json" --board 7
jira_create_and_place "${TMPDIR:-/tmp}/nova-issue.json" --board 7 > "${TMPDIR:-/tmp}/criacao.json"
```

| Opção | Uso |
|---|---|
| `--board BOARD` | Move para esse board depois de criar |
| `--backlog` | Só cria |
| `--defaults JSON` | Labels, responsável e board guardados em `.jira-memories`. Veja [memory.md](memory.md) |

O que está no arquivo prevalece sobre `--defaults`, e `--board` ou `--backlog` prevalecem sobre o destino padrão. Sem nenhuma opção de destino, a issue só é criada. O plano mostra o payload final e o efeito sobre o board.

A chave e o ID saem em stderr assim que o Jira responde, e ficam no relatório mesmo que a movimentação falhe. Informe-os ao usuário imediatamente.

### Retomar uma criação

Repita o comando com `--resume criacao.json`, gravando em outro arquivo. Nunca crie outra issue para recuperar a movimentação.

- **Criada, mas não movida.** A issue existente é conferida e só a movimentação prossegue.
- **Criação `uncertain`.** O helper procura a issue por projeto, criador, tipo e resumo. Se encontrar uma única, continua com ela. Na dúvida, mostra `candidates` e não cria nada. Se o usuário reconhecer uma delas, siga com `jira_move_to_board` e essa chave.
- **Nada encontrado.** A busca pode estar atrasada. Espere, retome de novo e só use `--resend create` com a decisão do usuário.

**Limite da procura.** Se outra automação da mesma conta criar, no mesmo período, uma issue com projeto, tipo e resumo iguais, o helper pode tomá-la como a da criação incerta. Confira a chave com o usuário quando houver essa possibilidade.
