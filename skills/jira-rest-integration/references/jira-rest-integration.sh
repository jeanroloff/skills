#!/usr/bin/env bash

# Helper functions for Jira Cloud REST API v3.
# Usage from a project directory:
#   source /path/to/references/jira-rest-integration.sh
#   jira_init
#   jira_get_issue PROJ-123
#
# Variáveis temporárias são locais e usam o prefixo _jira_, porque o Zsh reserva
# nomes como path e status. Só JIRA_URL, JIRA_EMAIL e JIRA_API_TOKEN são publicadas.

jira_project_root() {
  git rev-parse --show-toplevel 2>/dev/null || pwd
}

jira_config_path() {
  printf '%s/.jira-integration\n' "$(jira_project_root)"
}

jira_memories_path() {
  printf '%s/.jira-memories\n' "$(jira_project_root)"
}

jira_config_value() {
  local _jira_key="$1"
  local _jira_config_path="${2:-$(jira_config_path)}"

  awk -F= -v key="$_jira_key" '
    $1 == key {
      sub(/^[^=]*=/, "")
      sub(/\r$/, "")
      print
      found=1
      exit
    }
    END { if (!found) exit 1 }
  ' "$_jira_config_path"
}

jira_gitignore_covers_config() {
  local _jira_root
  _jira_root="$(jira_project_root)"
  local _jira_config_path="$_jira_root/.jira-integration"

  if git -C "$_jira_root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -C "$_jira_root" check-ignore -q "$_jira_config_path"
    return $?
  fi

  [ -f "$_jira_root/.gitignore" ] && grep -Eq '(^|/)\.jira-integration$|^\*$|^\.\*$' "$_jira_root/.gitignore"
}

jira_warn_if_config_not_ignored() {
  if ! jira_gitignore_covers_config; then
    printf '%s\n' "Aviso: .jira-integration nao parece estar coberto por .gitignore." >&2
  fi
}

jira_init() {
  local _jira_config_path
  _jira_config_path="$(jira_config_path)"

  [ -f "$_jira_config_path" ] || {
    printf '%s\n' "Arquivo .jira-integration nao encontrado na raiz do projeto." >&2
    return 1
  }

  JIRA_URL="$(jira_config_value JIRA_URL "$_jira_config_path")"
  JIRA_EMAIL="$(jira_config_value JIRA_EMAIL "$_jira_config_path")"
  JIRA_API_TOKEN="$(jira_config_value JIRA_API_TOKEN "$_jira_config_path")"
  JIRA_URL="${JIRA_URL%/}"

  [ -n "$JIRA_URL" ] && [ -n "$JIRA_EMAIL" ] && [ -n "$JIRA_API_TOKEN" ] || {
    printf '%s\n' "JIRA_URL, JIRA_EMAIL e JIRA_API_TOKEN sao obrigatorios em .jira-integration." >&2
    return 1
  }

  jira_warn_if_config_not_ignored
}

jira_require_init() {
  [ -n "${JIRA_URL:-}" ] && [ -n "${JIRA_EMAIL:-}" ] && [ -n "${JIRA_API_TOKEN:-}" ] || jira_init
}

jira_curl() {
  jira_require_init || return 1

  # Credentials go through fd 3: they stay out of the process arguments and
  # stdin stays free for request bodies sent with --data @-.
  curl -sS -K /dev/fd/3 "$@" 3<<JIRA_CURL_CONFIG
user = "$JIRA_EMAIL:$JIRA_API_TOKEN"
JIRA_CURL_CONFIG
}

jira_api_url() {
  jira_require_init || return 1

  local _jira_path="$1"
  _jira_path="${_jira_path#/}"
  printf '%s/rest/api/3/%s\n' "$JIRA_URL" "$_jira_path"
}

jira_adf_text() {
  jq -n --arg text "$1" '{
    version: 1,
    type: "doc",
    content: [{
      type: "paragraph",
      content: [{type: "text", text: $text}]
    }]
  }'
}

jira_get_issue() {
  local _jira_issue_key="$1"
  local _jira_expand="${2:-renderedFields,names,schema}"

  jira_curl \
    -H "Accept: application/json" \
    "$(jira_api_url "issue/$_jira_issue_key?expand=$_jira_expand")"
}

jira_issue_summary() {
  local _jira_issue_key="$1"

  jira_get_issue "$_jira_issue_key" |
    jq '{
      key,
      summary: .fields.summary,
      status: .fields.status.name,
      type: .fields.issuetype.name,
      priority: .fields.priority.name,
      assignee: .fields.assignee.displayName,
      labels: .fields.labels,
      description: .fields.description
    }'
}

jira_search() {
  local _jira_jql="$1"
  local _jira_max_results="${2:-20}"

  jira_curl -G \
    -H "Accept: application/json" \
    --data-urlencode "jql=$_jira_jql" \
    --data-urlencode "maxResults=$_jira_max_results" \
    "$(jira_api_url search)"
}

jira_get_comments() {
  local _jira_issue_key="$1"

  jira_curl \
    -H "Accept: application/json" \
    "$(jira_api_url "issue/$_jira_issue_key/comment")"
}

jira_add_comment() {
  local _jira_issue_key="$1"
  local _jira_comment_text="$2"

  jq -n --argjson body "$(jira_adf_text "$_jira_comment_text")" '{body: $body}' |
    jira_curl -X POST \
      -H "Accept: application/json" \
      -H "Content-Type: application/json" \
      --data @- \
      "$(jira_api_url "issue/$_jira_issue_key/comment")"
}

jira_list_transitions() {
  local _jira_issue_key="$1"

  jira_curl \
    -H "Accept: application/json" \
    "$(jira_api_url "issue/$_jira_issue_key/transitions")"
}

jira_transition_names() {
  local _jira_issue_key="$1"

  jira_list_transitions "$_jira_issue_key" |
    jq '.transitions[] | {id, name}'
}

jira_transition_issue() {
  local _jira_issue_key="$1"
  local _jira_transition_id="$2"

  jq -n --arg id "$_jira_transition_id" '{transition: {id: $id}}' |
    jira_curl -X POST \
      -H "Accept: application/json" \
      -H "Content-Type: application/json" \
      --data @- \
      "$(jira_api_url "issue/$_jira_issue_key/transitions")"
}

jira_create_issue() {
  local _jira_project_key="$1"
  local _jira_summary="$2"
  local _jira_issue_type="${3:-Task}"
  local _jira_description="${4:-}"

  jq -n \
    --arg project "$_jira_project_key" \
    --arg summary "$_jira_summary" \
    --arg issue_type "$_jira_issue_type" \
    --argjson description "$(jira_adf_text "$_jira_description")" \
    '{
      fields: {
        project: {key: $project},
        summary: $summary,
        issuetype: {name: $issue_type},
        description: $description
      }
    }' |
    jira_curl -X POST \
      -H "Accept: application/json" \
      -H "Content-Type: application/json" \
      --data @- \
      "$(jira_api_url issue)"
}

jira_edit_issue_file() {
  local _jira_issue_key="$1"
  local _jira_payload_file="$2"

  jira_curl -X PUT \
    -H "Accept: application/json" \
    -H "Content-Type: application/json" \
    --data @"$_jira_payload_file" \
    "$(jira_api_url "issue/$_jira_issue_key")"
}

jira_link_issues() {
  local _jira_inward_issue="$1"
  local _jira_outward_issue="$2"
  local _jira_link_type="${3:-Relates}"

  jq -n \
    --arg type "$_jira_link_type" \
    --arg inward "$_jira_inward_issue" \
    --arg outward "$_jira_outward_issue" \
    '{
      type: {name: $type},
      inwardIssue: {key: $inward},
      outwardIssue: {key: $outward}
    }' |
    jira_curl -X POST \
      -H "Accept: application/json" \
      -H "Content-Type: application/json" \
      --data @- \
      "$(jira_api_url issueLink)"
}

jira_fields() {
  jira_curl \
    -H "Accept: application/json" \
    "$(jira_api_url field)"
}
