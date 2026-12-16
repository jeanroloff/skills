# Board, backlog e sprint

Siga antes a seção "Autorização" do `SKILL.md`.

`BOARD` é o número do board, informado pelo usuário ou guardado em `.jira-memories`. Nunca o deduza. Com um valor da memória, passe o objeto com o contexto, descrito em [memory.md](memory.md), para o helper conferir.

As chaves vão em um só argumento, separadas por vírgula.

## Qual função usar

| Board | Issue nova | Para ela aparecer no board |
|---|---|---|
| Scrum, ou `simple` com sprints | Nasce no backlog | `jira_move_to_sprint BOARD active CHAVES`, porque o board só mostra o sprint ativo |
| Kanban com backlog | Nasce no backlog | `jira_move_to_board BOARD CHAVES` |
| Kanban ou `simple` sem backlog | Já nasce no board | Nada |

Em todos, uma issue em status sem coluna não aparece no board. O tipo e o destino padrão ficam em `.jira-memories`. O ID do sprint nunca fica, porque muda a cada sprint.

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

**Efeitos.** Em um board Kanban, a issue vai para a primeira coluna, o que pode mudar o status dela. `previousStatus` guarda o anterior. Em um board Scrum, a operação não escolhe sprint: use `jira_move_to_sprint`. Não substitua a movimentação por uma edição de status ou de rank.

A função elimina chaves repetidas, envia lotes de até 50, só move o que está comprovadamente no backlog desse board e para no primeiro lote recusado ou sem resposta. Depois, confere pela leitura do board e do backlog.

O relatório segue o formato descrito em [writing.md](writing.md), com uma etapa `move`:

- `lots`: código de cada lote, ou `null` se não foi enviado.
- `issues`: `state`, `place`, `status` e, quando houver, `reason` de cada chave.
- `reconciled: false`: o Jira não aceitou a leitura sem atraso, e o lugar mostrado pode ser o anterior.

Para continuar, repita o comando com `--resume ARQUIVO`. Issues `uncertain` só são reenviadas com `--resend move`, depois da decisão do usuário.

## Pôr em um sprint

```bash
jira_board_sprints 7
jira_move_to_sprint --plan 7 active "PROJ-123,PROJ-124"
jira_move_to_sprint 7 active "PROJ-123,PROJ-124" > "${TMPDIR:-/tmp}/sprint.json"
```

O segundo argumento é `active` ou o ID de um sprint ativo ou futuro desse board. Com `active`, o helper consulta o Jira a cada execução e registra o sprint em `target.sprint`. Se não houver nenhum sprint ativo, ou houver mais de um, ele devolve `16` e lista as opções: mostre-as ao usuário e use o ID que ele escolher. Um board que não aceita sprints também devolve `16`.

**Efeitos.** Pôr uma issue em um sprint ativo muda o escopo dele. Uma issue que já está em outro sprint ativo ou futuro sairia desse sprint: ela não é enviada e fica com `reason: "sprintRemoval"`. Só acrescente `--allow-sprint-removal` quando o usuário aceitar. O plano mostra o sprint atual de cada issue, e o relatório o guarda em `previousSprint`.

Lotes, relatório e retomada são os de `jira_move_to_board`. A prova é a leitura das issues do sprint. Se uma terminar `done` com `place: "absent"`, ela está no sprint, mas o status dela não tem coluna no board: avise o usuário.

Na retomada com `active`, vale o sprint do relatório. Se ele terminou, a função para com `16` em vez de mover para o seguinte: pergunte ao usuário e, se for o caso, faça um pedido novo.

A função não cria, não inicia e não encerra sprints.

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
| `--active-sprint BOARD` | Põe no sprint ativo desse board depois de criar |
| `--backlog` | Só cria |
| `--defaults JSON` | Labels, responsável e board guardados em `.jira-memories`. Veja [memory.md](memory.md) |

O que está no arquivo prevalece sobre `--defaults`, e `--board`, `--active-sprint` ou `--backlog` prevalecem sobre o destino padrão. Sem nenhuma opção de destino, a issue só é criada. O plano mostra o payload final e o efeito sobre o board.

Com `--active-sprint`, o sprint é resolvido antes da criação. Sem um único sprint ativo, o código é `16` e nada é criado:

```bash
jira_create_and_place --plan nova-issue.json --active-sprint 7
jira_create_and_place nova-issue.json --active-sprint 7 > "${TMPDIR:-/tmp}/criacao-sprint.json"
```

A chave e o ID saem em stderr assim que o Jira responde, e ficam no relatório mesmo que a movimentação falhe. Informe-os ao usuário imediatamente.

### Retomar uma criação

Repita o comando com `--resume criacao.json`, gravando em outro arquivo. Nunca crie outra issue para recuperar a movimentação.

- **Criada, mas não movida.** A issue existente é conferida e só a movimentação prossegue.
- **Criação `uncertain`.** O helper procura a issue por projeto, criador, tipo e resumo. Se encontrar uma única, continua com ela. Na dúvida, mostra `candidates` e não cria nada. Se o usuário reconhecer uma delas, siga com `jira_move_to_board` e essa chave.
- **Sprint encerrado desde a criação.** A retomada para com `16`, sem criar nem mover. A issue já existe: use a chave do relatório com `jira_move_to_sprint`, no sprint que o usuário escolher.
- **Nada encontrado.** A busca pode estar atrasada. Espere, retome de novo e só use `--resend create` com a decisão do usuário.

**Limite da procura.** Se outra automação da mesma conta criar, no mesmo período, uma issue com projeto, tipo e resumo iguais, o helper pode tomá-la como a da criação incerta. Confira a chave com o usuário quando houver essa possibilidade.
