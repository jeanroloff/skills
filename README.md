# Skills

Repositório pessoal de skills para instalar e compartilhar via `npx skill`.

## Skills disponíveis

- `jira-rest-integration`: consulta e altera issues do Jira Cloud pelas APIs REST oficiais, com credenciais do arquivo `.jira-integration` do projeto atual.

## Instalação

Instalação a partir do GitHub, depois de publicar o repositório:

```bash
SKILL_BASE_URL=https://github.com/jeanroloff/skills/tree/main npx skill skills/jira-rest-integration
```

O pacote npm `skill` atual instala pacotes no formato `skills/<nome>`. Se você estiver usando uma CLI que expõe o subcomando `add`, o pacote desta skill continua sendo:

```bash
npx skill add skills/jira-rest-integration
```

## jira-rest-integration

### Cobertura

| API | Usada para |
|---|---|
| Core, `/rest/api/3` | Ler, buscar, criar, editar, atribuir, comentar, vincular e transicionar issues, baixar anexos e consultar campos |
| Agile, `/rest/agile/1.0` | Ler boards e sprints e mover issues entre backlog, board e sprint |
| Software, `/rest/software/1.0` | Ler as issues de um board, do backlog e de um sprint |

Só atende Jira Cloud. Põe issues em um sprint ativo ou futuro, mas não cria, inicia nem encerra sprints, não altera rank, não remove issues, vínculos ou responsáveis e não envia anexos. Operações sem função própria podem ser feitas com `jira_curl`.

### Requisitos

- Bash 3.2 ou superior, ou Zsh. O helper foi testado no macOS.
- `curl`, `jq` 1.6 ou superior, `git` e `awk`. A repetição automática de leituras exige curl 7.84 ou superior.
- Um arquivo `.jira-integration` na raiz do projeto, fora do Git:

```env
JIRA_URL=https://empresa.atlassian.net
JIRA_EMAIL=email@empresa.com
JIRA_API_TOKEN=token
```

### Uso mínimo

```bash
source "<skill-dir>/references/jira-rest-integration.sh"
jira_init
jira_issue_context PROJ-123
jira_search "project = PROJ AND statusCategory != Done ORDER BY updated DESC" 10
jira_advance_issue PROJ-123 --plan --to "Code Review" --comment "Pronto para revisão."
```

`--plan` mostra o que seria feito, sem alterar o Jira. O helper não pede confirmação: a autorização é conferida por quem o chama.

### Documentação

- [SKILL.md](skills/jira-rest-integration/SKILL.md): guia principal, com exemplos, autorização, códigos de saída e recuperação.
- [references](skills/jira-rest-integration/references): detalhes por assunto.
- [memory.md](skills/jira-rest-integration/references/memory.md): formato do arquivo opcional `.jira-memories`.
- [migration.md](skills/jira-rest-integration/references/migration.md): contratos que mudaram em relação à primeira versão e como adaptar scripts.

## Testes

A suíte é offline, usa apenas dados fictícios e roda os mesmos casos em `/bin/bash` e `/bin/zsh`:

```bash
python3 tests/jira-rest-integration/run.py
```

Use `-k TEXTO` para filtrar, `--shell bash|zsh` para limitar o shell e `-v` para listar os casos. Requer Python 3.9 ou superior, `curl`, `jq`, `git`, `awk` e `openssl`. O ShellCheck e o Ruby, que lê os arquivos YAML, são usados quando instalados. O simulador é um servidor HTTPS em loopback com certificado temporário, e a forma de acrescentar casos está no cabeçalho de `harness.py`.

Os exemplos de shell da documentação da skill também são executados, contra um Jira fictício definido em `docs.py`. Ao mudar uma função, um código de saída ou um exemplo, atualize o guia correspondente: `test_docs.py` acusa as divergências. A simulação não substitui um teste em um site real, onde permissões e workflows variam.

## Estrutura

```text
skills/
|-- README.md
|-- LICENSE
|-- skills/
|   `-- jira-rest-integration/
|       |-- SKILL.md
|       |-- agents/
|       |   `-- openai.yaml
|       `-- references/
|           |-- jira-rest-integration.sh
|           `-- *.md
`-- tests/
    `-- jira-rest-integration/
        |-- run.py
        |-- harness.py
        |-- docs.py
        `-- test_*.py
```
