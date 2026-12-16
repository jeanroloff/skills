# Configuração inicial do projeto

Procedimento **configuração inicial**: pergunta o básico, lê o Jira e cria o `.jira-memories` do projeto. Use só texto, shell e perguntas na conversa, sem recurso próprio de um agente.

## Quando usar

- O usuário pede: "inicie o projeto", "configure o Jira neste projeto", "faça a configuração inicial", ou chama a skill com `configurar`, com ou sem a chave do projeto.
- É a primeira tarefa em um projeto sem `.jira-memories`. Nesse caso, ofereça em uma frase e siga com a tarefa. Não insista se o usuário recusar ou não responder.

`jira_init` é outra coisa: só carrega as credenciais no shell, a cada uso, e não cria nada.

O pedido autoriza ler o Jira e criar o arquivo local. Não autoriza nenhuma escrita no Jira.

## 1. Conferir o ponto de partida

Execute `jira_init`. Se faltar `.jira-integration`, peça ao usuário que o crie, com o formato de [configuration.md](configuration.md), e pare aqui. Não peça o token na conversa.

Se `.jira-memories` já existir, siga também a seção "Arquivo que já existe".

Se o pedido não disser qual é o projeto, pergunte a chave, como `PROJ`. Não a deduza do nome da pasta, da branch ou de commits. Espere a resposta, porque as outras perguntas dependem da leitura.

## 2. Ler o Jira

```bash
jira_project_metadata PROJ > "${TMPDIR:-/tmp}/PROJ-metadados.json"
jira_project_transitions PROJ > "${TMPDIR:-/tmp}/PROJ-transicoes.json"
jq '{project, boards, board, incomplete}' "${TMPDIR:-/tmp}/PROJ-metadados.json"
jq '[.issueTypes[] | {id, name, statuses: [.statuses[] | "\(.id) \(.name) (\(.category))"]}]' "${TMPDIR:-/tmp}/PROJ-metadados.json"
jq '{transitions, unknown}' "${TMPDIR:-/tmp}/PROJ-transicoes.json"
```

| Resultado | O que fazer |
|---|---|
| `44` | O projeto não existe ou a conta não pode vê-lo. O Jira não diz qual dos dois: confira a chave com o usuário |
| `14`, com `incomplete` | Use o que veio e diga o que faltou. Não grave como "não existe" o que não pôde ser lido |
| `boards: null` | A listagem foi recusada. Pergunte o número do board, se houver |
| `boards: []` | A conta não vê board neste projeto. Configure sem board |
| `board: null`, com vários em `boards` | Pergunte qual é o padrão e só então leia o detalhe dele |

```bash
jira_project_metadata PROJ 7 > "${TMPDIR:-/tmp}/PROJ-metadados.json"
```

`boards` traz os boards cujo filtro cita o projeto, inclusive os que ficam em outro. `board` detalha o escolhido: `columns`, com os status de cada coluna, `unmapped`, com os status que não aparecem no board, `sprints` e `backlog`.

As transições vêm de uma amostra de até 12 issues, em status diferentes. O workflow completo exige permissão de administrador e não é consultado. Por isso, **a memória não nasce com todas as transições**: `unknown` lista o que ficou sem transição conhecida.

## 3. Perguntar

Faça todas as perguntas em uma só mensagem, curtas e com a sugestão que a leitura permite. Pule o que o pedido já respondeu.

1. **Board padrão.** Só se houver mais de um. Liste número, nome e tipo.
2. **Como o time trabalha:** Scrum, Kanban ou sem board.
3. **Onde uma issue nova deve ficar.** Sugira conforme a tabela.
4. **Opcionais:** labels padrão, e se as issues novas devem ser atribuídas a quem configurou.

| Board | O que muda | Destino sugerido |
|---|---|---|
| Scrum | A issue só aparece no board dentro de um sprint ativo | `active_sprint` se o time põe trabalho novo no sprint em andamento, ou `backlog` se ele é planejado antes. Pergunte, sem presumir |
| Kanban com backlog | A issue nova nasce no backlog e só aparece no board depois de movida | `board` |
| Kanban sem backlog | A issue nova já aparece no board, se o status tiver coluna | `backlog`, que significa só criar, sem mover |
| Sem board | Não há o que mover | Nenhum |

Exemplo de mensagem:

```text
Li o projeto PROJ: 2 tipos de issue, 4 status e o board 7 (Board, Kanban com backlog).
1. O time trabalha em Kanban nesse board, certo?
2. Issues novas devem ir para o board ou ficar no backlog? Sugiro o board.
3. Opcional: alguma label padrão? Atribuo as issues novas a você?
```

Em um board Scrum, troque a segunda pergunta por: "Issues novas devem entrar no sprint ativo ou esperar no backlog até o planejamento?"

O tipo do board vem da API. Se a resposta divergir dele, como "usamos Scrum" em um board `kanban`, mostre a diferença e pergunte se há outro board. Não grave um tipo que a API não informou.

**Board `simple`.** É o de projeto gerenciado pela equipe, e o tipo não diz se há sprints. Combine a resposta do usuário com `board.sprints.enabled`: `true` se há sprint ativo ou futuro, `false` se o board recusou a leitura de sprints e `null` se a lista veio vazia. Com `null`, vale a resposta do usuário. Com sprints, valem as opções de destino do Scrum. Se os dois divergirem, mostre e pergunte. `board.backlog` segue a mesma regra.

## 4. Montar e gravar

Monte o arquivo no formato de [memory.md](memory.md), só com o que a API confirmou e com as respostas. Escreva entre aspas duplas os nomes e IDs vindos do Jira, para que um `:` ou um `#` não mude o YAML.

```yaml
site: https://empresa.atlassian.net
validated_at: "2026-01-15"
auto_update: true

project:
  key: PROJ
  id: "1"
  name: "Projeto Exemplo"
  default_labels:
    - minha-tag
  default_assignee: me

board:
  id: 7
  type: kanban
  sprints: false
  default_destination: board
  columns:
    - name: "To Do"
      statuses: ["To Do"]
    - name: "In Progress"
      statuses: ["In Progress", "Code Review"]
    - name: "Done"
      statuses: ["Done"]

issue_types:
  task:
    id: "10"
    name: "Task"
    statuses: ["To Do", "In Progress", "Code Review", "Done"]
  bug:
    id: "11"
    name: "Bug"
    statuses: ["To Do", "In Progress", "Done"]

task_statuses:
  todo:
    id: "10000"
    name: "To Do"
    category: new
  in_progress:
    id: "10001"
    name: "In Progress"
    category: indeterminate
  review:
    id: "10002"
    name: "Code Review"
    category: indeterminate
  done:
    id: "10003"
    name: "Done"
    category: done

transitions:
  "Task":
    "In Progress":
      send_to_review:
        id: "31"
        name: "Send to review"
        to: "Code Review"
      finish:
        id: "41"
        name: "Finish"
        to: "Done"
```

- `site` é o da saída, e `validated_at` é a data de hoje.
- Havendo outros boards, liste-os em `other_boards`, com `id`, `name` e `type`.
- Se dois tipos tiverem status de mesmo nome e IDs diferentes, crie uma entrada para cada um em `task_statuses`, como `bug_done`.
- Nunca grave nome de pessoa, email, `accountId`, sprint, nem chave ou conteúdo de issue.

Mostre ao usuário o conteúdo proposto. O pedido de configuração já autoriza criar o arquivo, então grave sem nova pergunta. Escreva primeiro em um temporário e copie com a proteção que impede sobrescrever:

```bash
proposta="${TMPDIR:-/tmp}/PROJ-memories.yaml"
cat > "$proposta" <<'YAML'
site: https://empresa.atlassian.net
validated_at: "2026-01-15"
auto_update: true
project:
  key: PROJ
YAML
(set -C; cat "$proposta" > "$(jira_memories_path)")
```

`.jira-memories` é pessoal: cada pessoa tem o seu, com as próprias preferências, e ele não é versionado. Em um repositório Git, deixe-o fora do controle de versão sem perguntar, e avise:

```bash
git check-ignore -q .jira-memories || printf '%s\n' '.jira-memories' >> .gitignore
```

Se o arquivo já estiver versionado, o `.gitignore` não basta. Avise o usuário e sugira `git rm --cached .jira-memories`, sem executar por conta própria. Não faça commit.

### Arquivo que já existe

Nunca o sobrescreva. Leia as entradas atuais, monte a versão nova preservando as que não mudaram, os comentários e a ordem, e mostre a diferença:

```bash
diff -u "$(jira_memories_path)" "${TMPDIR:-/tmp}/PROJ-memories.yaml" || true
```

Grave só depois da concordância do usuário. Uma entrada que a leitura não trouxe não está necessariamente errada: mantenha-a e avise. Se o arquivo for de outro site ou projeto, não misture os dados. Mostre os dois e pergunte qual deve ficar.

## 5. Encerrar

Diga, em poucas linhas:

- o que foi gravado e onde, e que o arquivo é pessoal e ficou fora do Git;
- que issues novas seguirão as labels, o responsável e o destino escolhidos, sem nova pergunta a cada criação;
- quais status ficaram sem transição conhecida, por tipo, e quais não aparecem no board;
- como a memória cresce, com suas palavras: "Daqui em diante, registro sozinho neste arquivo o que o Jira confirmar, como um status ou uma transição nova, e aviso em uma linha. Para mudar suas preferências ou remover algo, pergunto antes. Isso não me autoriza a alterar nada no Jira."

Se o usuário não quiser a atualização automática, grave `auto_update: false`.

Para completar uma transição que faltou, o usuário pode indicar uma issue que esteja naquele status:

```bash
jira_transition_options PROJ-123
```

Sem ninguém para responder, não escolha projeto nem preferências. Termine com a leitura pronta e diga quais respostas faltam.
