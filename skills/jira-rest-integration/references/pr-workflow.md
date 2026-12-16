# Do ticket ao PR

Modelos para trabalhar em uma issue. Adapte às convenções de `workflow_notes`, em `.jira-memories`.

## 1. Entender

```bash
jira_issue_context PROJ-123
```

Extraia só o que ajuda a executar:

```text
Ticket: PROJ-123
Resumo: ...
Status: ...
Tipo/Prioridade: ...

Requisitos:
1. ...

Critérios de aceite:
- [ ] ...

Impacto técnico:
- Áreas afetadas
- APIs, telas, jobs ou integrações
- Dados ou permissões relevantes

Testes sugeridos:
- Unitários
- Integração/API
- E2E, se houver fluxo de usuário

Pendências:
- Perguntas bloqueantes ou ambiguidades
```

## 2. Começar

Se o usuário pediu para assumir e iniciar a issue:

```bash
jira_advance_issue PROJ-123 --plan --assign me --to "In Progress"
jira_advance_issue PROJ-123 --assign me --to "In Progress" > "${TMPDIR:-/tmp}/PROJ-123-inicio.json"
```

## 3. Entregar

Com o PR aberto e o pedido de atualizar a issue:

```bash
pr="https://github.com/org/repo/pull/123"
texto="${TMPDIR:-/tmp}/PROJ-123-entrega.txt"
cat > "$texto" <<'TEXTO'
Implementação concluída.
PR: https://github.com/org/repo/pull/123
Testes: passando localmente
TEXTO
jira_advance_issue PROJ-123 --plan --to "Code Review" --comment "$(cat "$texto")" --reference "$pr"
jira_advance_issue PROJ-123 --to "Code Review" --comment "$(cat "$texto")" --reference "$pr" \
  > "${TMPDIR:-/tmp}/PROJ-123-entrega.json"
```

Se a transição falhar, o comentário não sai. Se só o comentário falhar, retome com `--resume`, como em [writing.md](writing.md).

## 4. Registrar o que foi aprendido

Se a tarefa confirmou uma transição, um status ou um campo que não estava em `.jira-memories`, ou mostrou que um ID mudou, atualize o arquivo como em [memory.md](memory.md). Com `auto_update: true`, faça e avise em uma linha. Sem ele, proponha. O arquivo alterado não entra no commit do PR sem que o usuário peça.

## Comentários

Curtos, factuais e rastreáveis. Só afirme o que foi verificado.

```text
Iniciando implementação.
Branch: feat/PROJ-123-descricao-curta
```

```text
Testes adicionados:
- caminho/do/teste: cobre cenário X
- caminho/do/teste: cobre cenário Y
```
