# Criar, editar, vincular, atribuir, transicionar e comentar

Siga antes a seção "Autorização" do `SKILL.md`. Para board e backlog, veja [board.md](board.md). Para descrição ou comentário com formatação, veja [adf.md](adf.md).

Toda escrita monta e valida o JSON antes de abrir a conexão. Argumento ausente ou payload inválido devolve `10` sem enviar nada.

## Textos e arquivos

Escreva textos e payloads em arquivo, com o delimitador do heredoc entre aspas simples. Assim, `$`, crases e apóstrofos não são interpretados pelo shell. Use um diretório temporário, fora do controle de versão, e nomes exclusivos da tarefa, para que outra sessão não troque o conteúdo:

```bash
texto="${TMPDIR:-/tmp}/PROJ-123-comentario.txt"
cat > "$texto" <<'TEXTO'
Pronto para revisão.
PR: https://github.com/org/repo/pull/123

O custo caiu de R$ 10 para R$ 8, e o `job` não roda mais 'duas vezes'.
TEXTO
jira_add_comment PROJ-123 "$(cat "$texto")"
```

Em `jira_create_issue` e `jira_add_comment`, o texto é simples: uma linha em branco separa parágrafos, e as outras quebras de linha são mantidas. Markdown e marcação wiki não são interpretados. Comentário vazio é recusado.

## Criar

| Precisa de | Função |
|---|---|
| Só resumo, tipo e descrição em texto | `jira_create_issue PROJETO RESUMO [TIPO] [DESCRIÇÃO]` |
| Labels, responsável, campos personalizados ou ADF | `jira_create_issue_file [--plan] ARQUIVO` |
| O mesmo, com padrões do projeto, destino no board ou retomada | `jira_create_and_place [--plan] ARQUIVO [opções]` |

```bash
jira_create_issue PROJ "Resumo da issue" Task "Descrição da issue"
```

O arquivo leva o corpo da API, e vai como está:

```bash
cat > "${TMPDIR:-/tmp}/nova-issue.json" <<'JSON'
{"fields": {
  "project": {"key": "PROJ"},
  "issuetype": {"name": "Task"},
  "summary": "Resumo da issue",
  "labels": ["minha-tag"],
  "customfield_10010": {"value": "Opção"}
}}
JSON
jira_create_issue_file --plan "${TMPDIR:-/tmp}/nova-issue.json"
jira_create_issue_file "${TMPDIR:-/tmp}/nova-issue.json"
```

Projeto, tipo e resumo são obrigatórios. `assignee` é `{"id": "ACCOUNT_ID"}`, e `description` só aceita ADF. Os demais campos obrigatórios variam por projeto e tipo: `jira_create_fields` os lista. Se faltar algum, o Jira recusa com `40`, nada é criado e o nome do campo aparece em stderr.

A resposta traz `id` e `key`: informe-os antes de qualquer outro passo. A criação é enviada uma única vez. Depois de um resultado incerto (`12`, `48` ou `1xx`), procure a issue antes de pensar em criar outra:

```bash
jira_search "project = PROJ AND creator = currentUser() ORDER BY created DESC" 10 "summary,created,issuetype"
```

A busca pode atrasar alguns minutos, então uma lista sem a issue não prova que ela não foi criada. `jira_create_and_place` faz essa procura na retomada, descrita em [board.md](board.md).

## Editar

O arquivo leva `fields` e/ou `update`. `fields` substitui o valor inteiro, e `update` altera só uma parte, como acrescentar uma label sem apagar as outras:

```bash
cat > "${TMPDIR:-/tmp}/edicao.json" <<'JSON'
{"fields": {"customfield_10016": 3}, "update": {"labels": [{"add": "backend"}]}}
JSON
jira_edit_issue_file PROJ-123 "${TMPDIR:-/tmp}/edicao.json"
jira_issue_state PROJ-123 "labels,customfield_10016"
```

A edição não confere o resultado: compare a leitura com o pedido. Para saber se um campo pode ser editado, use `jira_edit_fields`.

## Vincular

```bash
jira_link_issues PROJ-123 PROJ-456 Relates
```

`jira_link_issues ENTRADA SAÍDA [TIPO]` envia a primeira como `inwardIssue` e a segunda como `outwardIssue`. Em tipos com sentido, como `Blocks`, confira em `links` de `jira_issue_context` qual issue ficou de cada lado e avise o usuário se estiver invertido. Repetir um vínculo idêntico não cria outro.

## Atribuir

```bash
jira_assign PROJ-123 me
```

Aceita `me`, a conta da credencial, ou um `accountId`. Nome e email não servem. Se o responsável já for o pedido, nada é enviado (`state: "skipped"`). `state: "done"` significa que a releitura confirmou a atribuição, e `previous` traz o responsável anterior. A função não remove responsáveis.

## Transicionar

```bash
jira_transition_options PROJ-123
jira_transition_to PROJ-123 "Code Review"
```

`jira_transition_to CHAVE DESTINO` recebe o nome ou o ID numérico do status de destino, não o da transição. Ela lê o estado, dispensa a escrita se a issue já estiver lá, escolhe a transição que leva ao destino e relê a issue antes de devolver `state: "done"`.

| Opção | Uso |
|---|---|
| `--transition ID` | Escolha do usuário quando mais de uma transição leva ao destino |
| `--known JSON` | Transição guardada em `.jira-memories`. Veja [memory.md](memory.md) |
| `--fields ARQUIVO` | Campos da tela da transição, em `fields` e/ou `update` |

```bash
printf '%s\n' '{"fields": {"resolution": {"name": "Done"}}}' > "${TMPDIR:-/tmp}/campos.json"
jira_transition_to PROJ-123 "Done" --fields "${TMPDIR:-/tmp}/campos.json"
```

O código `16` significa que nada foi enviado: destino ambíguo, indisponível ou com campos obrigatórios vazios. As opções estão em stderr. `jira_transition_options CHAVE fields` mostra os campos e valores de cada transição. Lista vazia indica que não há transição disponível no status atual ou que falta permissão.

O `id` da transição e o `to.id` do status são números diferentes. `jira_transition_names` mostra só ID e nome, e `jira_list_transitions`, a resposta original. `jira_transition_issue CHAVE ID` executa uma transição pelo ID numérico, sem conferir o resultado: prefira `jira_transition_to`.

**Risco de `--known`.** Se o ID guardado passou a levar a outro status, a transição errada acontece e só é percebida depois, com código `15`. `jira_advance_issue --plan` confere a lista antes.

## Comentar

`jira_add_comment CHAVE TEXTO` devolve o `id` do comentário: guarde-o até o fim da tarefa. Se o envio terminar com resultado incerto (`12`, `48` ou `1xx`), não comente de novo. Procure primeiro, com a marca obtida antes do envio:

```bash
pr="https://github.com/org/repo/pull/123"
marca="$(jira_comment_mark PROJ-123)"
jira_add_comment PROJ-123 "Pronto para revisão. PR: $pr"
jira_find_comment PROJ-123 "Pronto para revisão. PR: $pr" "$pr" "$marca"
```

| `verdict` | Conduta |
|---|---|
| `published` | Foi publicado. O ID está em `matches` |
| `ambiguous`, código `14` | Não dá para distinguir. Mostre os IDs ao usuário e não republique |
| `absent` | Nada encontrado até aqui. Um envio recente ainda pode ser processado: só republique com decisão do usuário |

Um texto parecido, sozinho, não impede um comentário novo e legítimo.

## Várias etapas, com retomada

`jira_advance_issue` atribui, transiciona e comenta, nessa ordem, só o que for pedido:

```bash
pr="https://github.com/org/repo/pull/123"
relatorio="${TMPDIR:-/tmp}/PROJ-123-relatorio.json"
jira_advance_issue PROJ-123 --plan --assign me --to "Code Review" --comment "Pronto para revisão. PR: $pr" --reference "$pr"
jira_advance_issue PROJ-123 --assign me --to "Code Review" --comment "Pronto para revisão. PR: $pr" --reference "$pr" > "$relatorio"
jq '{outcome, code, steps}' "$relatorio"
```

`--plan` não envia nada. Na execução, o comentário só sai depois de uma leitura confirmar o destino. `--reference` é um trecho que identifica a entrega, como a URL do PR. `--transition`, `--known` e `--fields` funcionam como em `jira_transition_to`.

### Relatório

É JSON e sai mesmo quando uma etapa falha. Antes da primeira etapa, uma falha de leitura deixa stdout vazio, e nada foi enviado.

| Campo | Conteúdo |
|---|---|
| `outcome` | `planned`, `completed`, `blocked`, `failed` ou `uncertain` |
| `code` | `0` ou o código da primeira etapa que não terminou. É também o código de saída |
| `steps[].state` | `pending`: não executada. `skipped`: desnecessária. `done`: aplicada e conferida. `failed`: recusada, sem efeito. `uncertain`: pode ter sido aplicada |
| `steps[].priorState` | Situação já conhecida de uma execução anterior, quando a atual falhou |

O relatório de uma execução não contém o texto do comentário. O de um plano contém.

### Retomar

Repita o mesmo comando, com os mesmos argumentos, e acrescente `--resume`. Grave em outro arquivo: redirecionar para o próprio arquivo de `--resume` o apaga antes da leitura.

```bash
anterior="${TMPDIR:-/tmp}/PROJ-123-1.json"
jira_advance_issue PROJ-123 --to "Code Review" --comment "Pronto para revisão." > "$anterior"
jira_advance_issue PROJ-123 --to "Code Review" --comment "Pronto para revisão." \
  --resume "$anterior" > "${TMPDIR:-/tmp}/PROJ-123-2.json"
```

- O estado é relido no Jira, então o que já foi feito não se repete.
- Na retomada seguinte, use o relatório mais recente.
- O relatório precisa ser do mesmo site, issue e pedido.
- Uma etapa `uncertain` não é reenviada sozinha. Mostre o caso ao usuário e só acrescente `--resend assign`, `--resend transition` ou `--resend comment` depois da decisão dele. Mesmo assim, se o histórico mostrar o comentário ou algo parecido, nada é publicado.
- Não versione relatórios nem os copie para `.jira-memories`.
