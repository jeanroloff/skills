# Skills

Repositório pessoal de skills para agentes de IA, instaladas com a CLI [`skills`](https://github.com/vercel-labs/skills).

## Skills disponíveis

| Skill | Para que serve |
|---|---|
| [jira-rest-integration](skills/jira-rest-integration/README.md) | Ler, criar e alterar issues do Jira Cloud e movê-las entre backlog, board e sprint, com credenciais do arquivo `.jira-integration` do projeto |

O README de cada skill traz requisitos, configuração, uso e limitações.

## Instalação

Na raiz do projeto em que a skill será usada:

```bash
npx skills add jeanroloff/skills --skill jira-rest-integration
```

Use `--list` no lugar de `--skill` e do nome para ver as disponíveis, e `--global` para instalar em todos os seus projetos.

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
|       |-- README.md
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
