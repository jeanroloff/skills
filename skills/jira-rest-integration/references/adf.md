# Conteúdo formatado em ADF

A API v3 recebe descrições, comentários e campos de texto longo em ADF (Atlassian Document Format). `jira_create_issue` e `jira_add_comment` convertem texto simples. Para listas, links, menções ou código, envie o documento pronto em `fields` de `jira_create_issue_file` ou `jira_edit_issue_file`, que não é convertido.

```bash
cat > "${TMPDIR:-/tmp}/descricao.json" <<'JSON'
{"fields": {"description": {"version": 1, "type": "doc", "content": [
  {"type": "heading", "attrs": {"level": 3}, "content": [{"type": "text", "text": "Contexto"}]},
  {"type": "paragraph", "content": [
    {"type": "text", "text": "A importação falha com "},
    {"type": "text", "text": "acentos", "marks": [{"type": "strong"}]},
    {"type": "text", "text": ". Ver o "},
    {"type": "text", "text": "PR 123", "marks": [{"type": "link", "attrs": {"href": "https://github.com/org/repo/pull/123"}}]},
    {"type": "text", "text": "."}
  ]},
  {"type": "bulletList", "content": [
    {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Aceitar UTF-8"}]}]},
    {"type": "listItem", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Cobrir com teste"}]}]}
  ]},
  {"type": "codeBlock", "attrs": {"language": "bash"}, "content": [{"type": "text", "text": "make import"}]}
]}}}
JSON
jira_edit_issue_file PROJ-123 "${TMPDIR:-/tmp}/descricao.json"
jira_issue_fields PROJ-123 description | jq .fields.description | jira_adf_to_text
```

Outros nós de linha, dentro de `paragraph`:

```json
[
  {"type": "hardBreak"},
  {"type": "mention", "attrs": {"id": "ACCOUNT_ID", "text": "@Nome"}},
  {"type": "text", "text": "comando", "marks": [{"type": "code"}]}
]
```

- Nenhum nó `text` pode ter `text` vazio. O helper recusa o arquivo com `10`.
- Uma edição de `description` substitui o documento inteiro. Para mudar um trecho, leia o ADF atual com `jira_issue_fields`, altere esse JSON e reenvie. Nunca parta do texto de `jira_adf_to_text`, que perde formatação e menções.
- Uma menção notifica a pessoa: ela faz parte do plano a autorizar.

Para montar um parágrafo com texto que tem aspas ou quebras de linha, `jira_adf_text` devolve o documento:

```bash
jq -n --argjson descricao "$(jira_adf_text 'Texto com "aspas".')" '{fields: {description: $descricao}}' \
  > "${TMPDIR:-/tmp}/descricao.json"
jira_edit_issue_file PROJ-123 "${TMPDIR:-/tmp}/descricao.json"
```

Para publicar um comentário formatado, não há função: o envio é por `jira_curl`, é uma escrita e não tem conferência. Prefira texto simples.
