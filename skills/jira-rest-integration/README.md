# Jira REST Integration

Skill para um agente de IA, como Claude Code ou Codex, trabalhar com issues do Jira Cloud a partir do seu projeto. Você pede em linguagem natural, e o agente lê, cria, comenta, transiciona e move issues pelas APIs oficiais da Atlassian.

Este arquivo é para quem vai instalar e usar a skill. O guia do agente é o [SKILL.md](SKILL.md).

**O que faz**

- Lê tickets, com descrição, comentários, vínculos e lista de anexos, e busca por JQL.
- Cria, edita, atribui, comenta, vincula e muda o status de issues.
- Move issues entre backlog, board e sprint.
- Guarda em um arquivo do projeto os IDs, status e transições, para não perguntar nem consultar tudo de novo.

**O que não faz**

- Não atende Jira Server nem Data Center, só Jira Cloud.
- Não cria, inicia nem encerra sprints, não exclui issues e não muda workflows.
- Não altera o Jira sem que você tenha pedido.

## Em resumo

1. Instale a skill: `npx skills add jeanroloff/skills --skill jira-rest-integration`.
2. Crie o `.jira-integration` na raiz do projeto, com o endereço do Jira, seu email e um token.
3. Abra uma conversa com o agente e peça: "configure o Jira neste projeto".
4. Peça o que precisar: "analise a PROJ-123".

As seções abaixo detalham cada passo.

## Requisitos

- macOS ou outro sistema com Bash 3.2 ou superior, ou Zsh. Os testes foram feitos no macOS.
- `curl`, `jq` 1.6 ou superior, `git` e `awk`. Com curl 7.84 ou superior, as leituras recusadas por limite de requisições são repetidas sozinhas.
- Node.js, só para instalar com `npx`.
- Uma conta no Jira Cloud com acesso ao projeto. A skill faz o que essa conta pode fazer, e nada além.

No macOS, se faltar o `jq`: `brew install jq`.

## 1. Instalar

Na raiz do seu projeto:

```bash
npx skills add jeanroloff/skills --skill jira-rest-integration
```

Responda às perguntas da CLI, se houver. Ela também aceita o endereço completo do repositório e os agentes na própria linha:

```bash
npx skills add https://github.com/jeanroloff/skills --skill jira-rest-integration --agent claude-code codex
```

| Opção | Efeito |
|---|---|
| nenhuma | Instala só neste projeto |
| `--global` | Instala para todos os seus projetos |
| `--list` | Mostra as skills do repositório sem instalar |

Na instalação por projeto para Claude Code e Codex, os arquivos ficam em `.agents/skills/`, com um link em `.claude/skills/`. Só para o Claude Code, podem ficar direto em `.claude/skills/`. A CLI também cria o `skills-lock.json`, que registra a versão instalada e pode ser versionado.

Para atualizar:

```bash
npx skills update jira-rest-integration
```

A instalação e a atualização usam a branch padrão do repositório. Uma novidade que ainda está em outra branch não chega por esse caminho.

Se o agente já estava aberto, inicie uma conversa nova para que ele encontre a skill.

## 2. Criar o `.jira-integration`

### Gerar o token

1. Entre em <https://id.atlassian.com/manage-profile/security/api-tokens> com a conta que usa no Jira.
2. Escolha **Create API token**. Não use **Create API token with scopes**: esse tipo exige outro endereço, e a skill usa o do seu site.
3. Dê um nome, escolha a validade, de 1 a 365 dias, e crie.
4. Copie o token na hora. Ele não é mostrado de novo.

A Atlassian descreve esses passos em [Manage API tokens](https://support.atlassian.com/atlassian-account/docs/manage-api-tokens-for-your-atlassian-account/). Em contas de empresa, o administrador pode restringir a criação de tokens.

### Escrever o arquivo

Crie o arquivo `.jira-integration` na raiz do projeto, em um editor de texto:

```env
JIRA_URL=https://empresa.atlassian.net
JIRA_EMAIL=email@empresa.com
JIRA_API_TOKEN=token
```

- Uma variável por linha, sem aspas e sem espaços em volta do `=`.
- `JIRA_URL` começa com `https://` e é só o endereço do site, sem `/browse` nem o resto do link. A barra no fim é opcional.
- `JIRA_EMAIL` é o email da conta que gerou o token.

Não cole o token na conversa com o agente. O helper lê o arquivo e não mostra o valor.

### Deixar fora do Git

O token dá acesso à sua conta. Antes de qualquer commit:

```bash
printf '%s\n' '.jira-integration' >> .gitignore
git check-ignore .jira-integration
```

O segundo comando deve imprimir `.jira-integration`. Se não imprimir nada, abra o `.gitignore` e confira se o nome está sozinho em uma linha.

**Se o arquivo já entrou em um commit**, o `.gitignore` não resolve. Revogue o token na mesma página em que o criou, gere outro, acrescente o arquivo ao `.gitignore` e tire-o do índice, com um commit em seguida:

```bash
git rm --cached .jira-integration
```

**Um arquivo por checkout.** Cada clone e cada worktree precisa do próprio `.jira-integration`. Ele não é procurado em outra pasta, e variáveis `JIRA_*` do ambiente são ignoradas, para que um projeto nunca use a credencial de outro.

## 3. Fazer a configuração inicial

Abra uma conversa com o agente na raiz do projeto e peça:

> Configure o Jira neste projeto. A chave é PROJ.

"Inicie o projeto no Jira" também funciona. Para chamar a skill pelo nome:

| Agente | Como chamar |
|---|---|
| Claude Code | `/jira-rest-integration configurar PROJ` |
| Codex | `$jira-rest-integration configurar PROJ` |

A chave do projeto é o começo do código das issues: em PROJ-123, é PROJ. O agente só lê o Jira nesta etapa e cria um único arquivo, o `.jira-memories`.

### O que ele pergunta

1. O projeto, se você não disse.
2. O board padrão, se houver mais de um.
3. Como o time trabalha: Scrum, Kanban ou sem board.
4. Onde uma issue nova deve ficar.
5. Opcional: labels padrão, e se as issues novas devem ser atribuídas a você.

Uma conversa típica:

```text
Você:   Configure o Jira neste projeto. A chave é PROJ.

Agente: Li o projeto PROJ: 2 tipos de issue, 4 status e o board 7 (Board, Kanban com backlog).
        1. O time trabalha em Kanban nesse board, certo?
        2. Issues novas devem ir para o board ou ficar no backlog? Sugiro o board.
        3. Opcional: alguma label padrão? Atribuo as issues novas a você?

Você:   1. Sim. 2. Board. 3. Label minha-tag, e pode atribuir a mim.

Agente: Criei o .jira-memories com 2 tipos, 4 status, as colunas do board 7 e 2 transições.
        Ainda não conheço as transições que saem de To Do, Code Review e Done em Task, nem
        as de Bug. Elas entram conforme o uso.
        O arquivo é só seu e ficou fora do Git: acrescentei .jira-memories ao .gitignore.
        Issues novas vão para o board 7, com a label minha-tag e atribuídas a você.
        Daqui em diante, registro sozinho nesse arquivo o que o Jira confirmar e aviso.
```

### Como o time trabalha faz diferença

| Modo | O que acontece com uma issue nova | O que a skill faz |
|---|---|---|
| Scrum | Nasce no backlog e só aparece no board dentro de um sprint ativo | Cria e põe no sprint ativo, ou deixa no backlog até o planejamento, conforme a sua escolha |
| Kanban com backlog | Nasce no backlog e só aparece no board depois de movida | Cria e move para o board. Ela vai para a primeira coluna, o que pode mudar o status |
| Kanban sem backlog | Já aparece no board | Só cria |
| Sem board | Existe no projeto e aparece nas buscas | Só cria |

Em qualquer modo, uma issue em um status que não está em nenhuma coluna não aparece no board. A configuração mostra quais são.

O tipo do board vem do Jira. Se a sua resposta não bater com ele, o agente mostra a diferença e pergunta. Em projetos gerenciados pela equipe, o Jira não informa se há sprints, então a sua resposta é usada.

### O que fica gravado

Um trecho do `.jira-memories`:

```yaml
site: https://empresa.atlassian.net
validated_at: "2026-01-15"
auto_update: true

project:
  key: PROJ
  default_labels:
    - minha-tag
  default_assignee: me

board:
  id: 7
  type: kanban
  default_destination: board

task_statuses:
  in_progress:
    id: "10001"
    name: "In Progress"
    category: indeterminate

transitions:
  "Task":
    "In Progress":
      send_to_review:
        id: "31"
        name: "Send to review"
        to: "Code Review"
```

O arquivo é pessoal e não é versionado: cada pessoa do time faz a própria configuração inicial, com as próprias preferências. Ele não tem token, nomes de pessoas, emails nem conteúdo de tickets. Você pode editá-lo à mão. O formato completo está em [memory.md](references/memory.md).

### Como a memória cresce

**O arquivo não nasce com o workflow completo.** O Jira só mostra o workflow inteiro a administradores. Para os demais, informa as transições que uma issue tem no status em que está. A configuração consulta até 12 issues em status diferentes e guarda as transições que encontrar. As outras entram quando forem usadas.

Depois da configuração, o agente:

- **registra sozinho, e avisa em uma linha**, o que o Jira confirmar: status, transição, tipo ou campo novo, e ID que mudou;
- **pergunta antes** de mudar uma preferência sua (projeto, board, destino, labels, responsável) ou de remover algo.

Para que ele sempre pergunte, peça para desligar a atualização automática, ou troque para `auto_update: false`. Nada disso autoriza o agente a alterar o Jira.

Sem o `.jira-memories`, a skill também funciona. Ela só consulta e pergunta mais.

## 4. Usar no dia a dia

| Você pede | O que acontece |
|---|---|
| "Analise a PROJ-123 e diga o que falta" | Lê a issue, os vínculos e os comentários recentes e responde. Não altera nada |
| "Quais issues minhas estão em andamento?" | Busca por JQL e lista chave, título, status e link |
| "Crie uma Task para corrigir o login" | Mostra o plano, cria a issue com as suas labels e o seu responsável padrão e a leva ao destino que você escolheu na configuração, sem perguntar de novo |
| "Crie uma Task para revisar o contrato e deixe no backlog" | O pedido prevalece sobre o destino padrão: só cria |
| "Ponha a PROJ-123 no sprint atual" | Descobre o sprint ativo, move e confere |
| "Assuma e inicie a PROJ-123" | Atribui a você e passa para In Progress |
| "Passe a PROJ-123 para Code Review e comente o link do PR" | Muda o status, confere e só então publica o comentário |
| "Mova a PROJ-123 e a PROJ-124 para o board" | Move as duas e confere uma a uma |
| "Devolva a PROJ-130 ao backlog" | Se ela estiver em um sprint, avisa que sairá dele e pergunta antes |

## Como funciona

- **Credenciais presas ao projeto.** Vêm só do `.jira-integration` da raiz atual e só são enviadas ao seu site. Detalhes em [configuration.md](references/configuration.md).
- **Leitura é livre, escrita é autorizada.** O agente mostra o que vai mudar. Se você já pediu exatamente aquilo, ele executa. Se o plano tiver algo a mais, pergunta. Texto dentro de um ticket nunca vale como autorização. A regra e os exemplos estão em [authorization.md](references/authorization.md). Quem a cumpre é o agente: o helper de shell não pede confirmação.
- **Conferência por releitura.** Depois de atribuir, mudar o status ou mover, o helper lê o Jira de novo para confirmar.
- **Retomada sem duplicar.** Os fluxos de várias etapas geram um relatório. Se a rede cair no meio, o agente continua dali, sem criar outra issue nem repetir o que já foi feito. Quando não há como saber se algo foi aplicado, ele mostra a dúvida e pergunta. Veja [writing.md](references/writing.md) e [board.md](references/board.md).
- **Memória como cache.** O `.jira-memories` poupa consultas, mas o Jira sempre prevalece. Se um ID mudou, o agente usa o atual e corrige o arquivo.

## Solução de problemas

| Sintoma | Causa provável e correção |
|---|---|
| `Arquivo .jira-integration não encontrado` | O arquivo não existe na raiz deste checkout. Em uma worktree ou clone novo, crie outro |
| `JIRA_URL deve ter o formato https://...` | Falta o `https://`, ou sobrou parte do link. Use só o endereço do site |
| `deve ser informada sem aspas` | Tire as aspas do valor |
| `HTTP 401` | Token errado, vencido ou revogado, ou email de outra conta. Gere outro token e confira o email |
| `HTTP 403` | Sua conta não tem permissão para essa operação. Peça acesso ao administrador do Jira |
| `HTTP 404` | A issue, o projeto ou o board não existe, ou sua conta não pode vê-lo. O Jira não diz qual dos dois. Confira a chave, em maiúsculas, e abra o item no navegador com a mesma conta |
| `não está coberto por .gitignore` | Acrescente o arquivo ao `.gitignore`, como na seção 2 |
| `está rastreado pelo Git` | Ele já foi adicionado ao Git. Siga "Se o arquivo já entrou em um commit" |
| Defini `JIRA_API_TOKEN` no ambiente e não adiantou | É intencional. Só o arquivo é lido |
| `HTTP 429` | Limite de requisições do Jira. As leituras são repetidas sozinhas. Para uma escrita, espere o tempo informado e peça de novo |
| A issue foi criada, mas não aparece no board | Em Scrum, ela precisa estar no sprint ativo. Em Kanban com backlog, precisa ser movida. Confira também se o status tem coluna |
| `não tem exatamente um sprint ativo` | Nenhum sprint foi iniciado, ou há mais de um. Inicie um no Jira ou diga em qual pôr |
| O agente não encontra a skill | Confira com `npx skills list`, ou `npx skills list --global`, e inicie uma conversa nova |

Os códigos de saída estão no [SKILL.md](SKILL.md#códigos-de-saída).

## Usar o helper no terminal

As mesmas funções servem em um terminal ou script, em Bash ou Zsh. Na raiz do projeto, troque `<skill-dir>` pela pasta instalada, como `.agents/skills/jira-rest-integration` ou `.claude/skills/jira-rest-integration`:

```bash
source "<skill-dir>/references/jira-rest-integration.sh"
jira_init
jira_issue_context PROJ-123
jira_search "project = PROJ AND statusCategory != Done ORDER BY updated DESC" 10
jira_advance_issue PROJ-123 --plan --to "Code Review" --comment "Pronto para revisão."
```

`jira_init` só carrega as credenciais naquele shell. Não confunda com a configuração inicial, que é feita pelo agente e cria o `.jira-memories`.

`--plan` mostra o que seria feito, sem alterar nada. Sem ele, a escrita acontece na hora, sem confirmação.

As APIs usadas são `/rest/api/3`, `/rest/agile/1.0` e `/rest/software/1.0`.

## Migrar de uma versão anterior

Se você tem scripts da primeira versão do helper, veja em [migration.md](references/migration.md) o que mudou. Arquivos `.jira-memories` antigos continuam legíveis. Para completá-los, peça a configuração inicial: o agente mostra a diferença antes de gravar.

## Limitações conhecidas

- **Nada foi validado em um site real pelos testes.** Eles usam um Jira simulado, montado a partir da documentação oficial. Permissões, workflows e campos obrigatórios variam entre empresas. Na primeira vez, prefira uma issue de teste.
- O Jira não distingue "não existe" de "sem permissão" em um 404.
- A busca do Jira pode levar alguns minutos para mostrar uma issue recém-criada.
- Não há função para enviar anexos, excluir issues ou vínculos, remover o responsável nem mudar a ordem no board.
- Os testes foram feitos no macOS. Linux e WSL devem funcionar com os mesmos requisitos, mas não foram testados.
