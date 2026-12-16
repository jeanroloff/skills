#!/usr/bin/env bash

# Helper functions for Jira Cloud REST API v3.
# Usage from a project directory:
#   source /path/to/references/jira-rest-integration.sh
#   jira_init
#   jira_get_issue PROJ-123
#
# Variáveis temporárias são locais e usam o prefixo _jira_, porque o Zsh reserva
# nomes como path e status. Só JIRA_URL, JIRA_EMAIL e JIRA_API_TOKEN são publicadas.
# As variáveis _JIRA_CTX_* registram de qual raiz e processo veio esse contexto.
# Carregar este arquivo só define funções e descarta um _JIRA_CTX_* herdado do
# ambiente, porque um shell iniciado com exec mantém o mesmo PID.
# A barra em \jq ignora aliases interativos, como jq='jq -C'.

unset _JIRA_CTX_ROOT _JIRA_CTX_URL _JIRA_CTX_PID

# GIT_DIR e GIT_WORK_TREE herdados são ignorados: podem apontar para outro checkout.
_jira_git() {
  env -u GIT_DIR -u GIT_WORK_TREE git "$@"
}

# Raiz do checkout atual, ou o diretório atual fora do Git.
jira_project_root() {
  _jira_git rev-parse --show-toplevel 2>/dev/null || pwd
}

jira_config_path() {
  printf '%s/.jira-integration\n' "$(jira_project_root)"
}

jira_memories_path() {
  printf '%s/.jira-memories\n' "$(jira_project_root)"
}

# _jira_config_scan ARQUIVO [CHAVE]
# Valida o arquivo inteiro sem executá-lo. Com CHAVE, imprime o valor dela.
# As mensagens citam linha e chave, nunca o conteúdo.
_jira_config_scan() {
  LC_ALL=C awk -v wanted="${2:-}" '
    function fail(message) {
      print "Erro em .jira-integration: " message > "/dev/stderr"
      failed = 1
      exit 1
    }
    NR == 1 { sub(/^\357\273\277/, "") }
    { sub(/\r$/, "") }
    /^[ \t]*(#|$)/ { next }
    {
      split_at = index($0, "=")
      key = substr($0, 1, split_at - 1)
      value = substr($0, split_at + 1)
      if (!split_at || key !~ /^[A-Za-z_][A-Za-z0-9_]*$/)
        fail("linha " NR " não está no formato CHAVE=valor.")
      if (key != "JIRA_URL" && key != "JIRA_EMAIL" && key != "JIRA_API_TOKEN") next
      if (value == "") fail(key " está vazia (linha " NR ").")
      if (value ~ /^[ \t]|[ \t]$/) fail(key " tem espaço no início ou no fim (linha " NR ").")
      if (value ~ /[[:cntrl:]]/) fail(key " contém caractere de controle (linha " NR ").")
      if (value ~ /^".*"$/ || value ~ /^\047.*\047$/) fail(key " deve ser informada sem aspas (linha " NR ").")
      if (key == "JIRA_URL" &&
          value !~ /^[Hh][Tt][Tt][Pp][Ss]:\/\/[A-Za-z0-9.-]+(:[0-9]+)?(\/[A-Za-z0-9._~%\/-]*)?$/)
        fail("JIRA_URL deve ter o formato https://empresa.atlassian.net, sem usuário, senha, ? ou # (linha " NR ").")
      if (key == "JIRA_EMAIL" && value ~ /:/) fail("JIRA_EMAIL não pode conter dois-pontos (linha " NR ").")
      if ((key in values) && values[key] != value)
        fail(key " aparece com valores diferentes nas linhas " lines[key] " e " NR ".")
      values[key] = value
      lines[key] = NR
    }
    END {
      if (failed) exit 1
      count = split("JIRA_URL JIRA_EMAIL JIRA_API_TOKEN", required, " ")
      for (i = 1; i <= count; i++)
        if (!(required[i] in values)) {
          print "Erro em .jira-integration: falta " required[i] "." > "/dev/stderr"
          exit 1
        }
      if (wanted == "") exit 0
      if (!(wanted in values)) exit 1
      print values[wanted]
    }
  ' "$1"
}

# jira_config_value CHAVE [ARQUIVO]
jira_config_value() {
  _jira_config_scan "${2:-$(jira_config_path)}" "${1:?informe a chave}"
}

# Situação de .jira-integration na raiz atual: missing, tracked, ignored ou
# not-ignored. Rastreado vem antes de ignorado porque .gitignore não tem efeito
# sobre arquivos que o Git já acompanha.
_jira_config_git_state() {
  local _jira_root
  _jira_root="$(jira_project_root)" || return 1

  if [ ! -f "$_jira_root/.jira-integration" ]; then
    printf 'missing\n'
  elif _jira_git -C "$_jira_root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    if _jira_git -C "$_jira_root" ls-files --error-unmatch -- .jira-integration >/dev/null 2>&1; then
      printf 'tracked\n'
    elif _jira_git -C "$_jira_root" check-ignore -q -- .jira-integration 2>/dev/null; then
      printf 'ignored\n'
    else
      printf 'not-ignored\n'
    fi
  elif [ -f "$_jira_root/.gitignore" ] &&
    grep -Eq '^/?\.jira-integration[[:space:]]*$|^\*$|^\.\*$' "$_jira_root/.gitignore"; then
    printf 'ignored\n'
  else
    printf 'not-ignored\n'
  fi
}

jira_gitignore_covers_config() {
  [ "$(_jira_config_git_state)" = ignored ]
}

# Só orienta. Nunca altera o .gitignore, o índice do Git ou o arquivo privado.
jira_warn_if_config_not_ignored() {
  case "$(_jira_config_git_state)" in
    ignored) ;;
    missing)
      printf '%s\n' "Aviso: não há .jira-integration na raiz do projeto." >&2
      ;;
    tracked)
      printf '%s\n' \
        "Aviso: .jira-integration está rastreado pelo Git, e incluí-lo no .gitignore não resolve." \
        "Remova-o do índice com 'git rm --cached .jira-integration', adicione-o ao .gitignore e," \
        "se ele já entrou em algum commit, revogue o token e gere outro." >&2
      ;;
    *)
      printf '%s\n' \
        "Aviso: .jira-integration não está coberto por .gitignore. Adicione-o antes do próximo commit." >&2
      ;;
  esac
}

_jira_context_clear() {
  unset JIRA_URL JIRA_EMAIL JIRA_API_TOKEN _JIRA_CTX_ROOT _JIRA_CTX_URL _JIRA_CTX_PID
}

# Tira o atributo de exportação, que pode vir do ambiente ou de set -a, para que
# nenhum subprocesso receba as credenciais.
_jira_context_unexport() {
  if [ -n "${ZSH_VERSION:-}" ]; then
    typeset -g +x JIRA_URL JIRA_EMAIL JIRA_API_TOKEN _JIRA_CTX_ROOT _JIRA_CTX_URL _JIRA_CTX_PID
  else
    export -n JIRA_URL JIRA_EMAIL JIRA_API_TOKEN _JIRA_CTX_ROOT _JIRA_CTX_URL _JIRA_CTX_PID
  fi
}

# Carrega as credenciais da raiz atual. O contexto anterior é descartado antes de
# qualquer validação e o novo só é publicado quando o arquivo inteiro é válido.
jira_init() {
  local _jira_root _jira_file _jira_url
  _jira_context_clear || return 1
  _jira_root="$(jira_project_root)" || return 1
  _jira_file="$_jira_root/.jira-integration"

  [ -f "$_jira_file" ] || {
    printf '%s\n' "Arquivo .jira-integration não encontrado na raiz do projeto: $_jira_root" \
      "Credenciais do ambiente ou de outro checkout não são usadas." >&2
    return 1
  }
  [ -r "$_jira_file" ] || {
    printf '%s\n' "Sem permissão de leitura em $_jira_file" >&2
    return 1
  }
  _jira_config_scan "$_jira_file" || return 1
  _jira_url="$(jira_config_value JIRA_URL "$_jira_file")" || return 1
  while [ "${_jira_url%/}" != "$_jira_url" ]; do
    _jira_url="${_jira_url%/}"
  done

  # read com heredoc não expõe o valor em xtrace, ao contrário de uma atribuição.
  IFS= read -r JIRA_EMAIL <<JIRA_VALUE
$(jira_config_value JIRA_EMAIL "$_jira_file")
JIRA_VALUE
  IFS= read -r JIRA_API_TOKEN <<JIRA_VALUE
$(jira_config_value JIRA_API_TOKEN "$_jira_file")
JIRA_VALUE
  JIRA_URL="$_jira_url"
  [ -n "${JIRA_URL:+x}" ] && [ -n "${JIRA_EMAIL:+x}" ] && [ -n "${JIRA_API_TOKEN:+x}" ] || {
    _jira_context_clear
    printf '%s\n' "Não foi possível ler as credenciais de .jira-integration." >&2
    return 1
  }
  _JIRA_CTX_ROOT="$_jira_root"
  _JIRA_CTX_URL="$JIRA_URL"
  _JIRA_CTX_PID="$$"
  _jira_context_unexport

  jira_warn_if_config_not_ignored
}

# O contexto só vale para a raiz e o processo em que foi carregado. Variáveis
# JIRA_* herdadas do ambiente nunca contam como inicialização.
jira_require_init() {
  local _jira_root
  # Antes de qualquer subprocesso: o ambiente herdado pode conter credenciais.
  if [ "${_JIRA_CTX_PID:-}" = "$$" ]; then
    _jira_context_unexport
  else
    _jira_context_clear || return 1
  fi
  _jira_root="$(jira_project_root)" || return 1
  if [ "${_JIRA_CTX_ROOT:-}" = "$_jira_root" ] &&
    [ -n "${JIRA_URL:-}" ] && [ "${_JIRA_CTX_URL:-}" = "$JIRA_URL" ] &&
    [ -n "${JIRA_EMAIL:+x}" ] && [ -n "${JIRA_API_TOKEN:+x}" ] &&
    [ -f "$_jira_root/.jira-integration" ]; then
    return 0
  fi
  jira_init
}

# Imprime a origem normalizada (https://host[:porta]) ou falha. Endereço sem
# esquema, com http, com usuário ou com barra invertida não tem origem válida.
_jira_url_origin() {
  local _jira_authority
  case "$1" in
    [Hh][Tt][Tt][Pp][Ss]://*) ;;
    *) return 1 ;;
  esac
  _jira_authority="${1#*://}"
  _jira_authority="${_jira_authority%%[/?#]*}"
  case "$_jira_authority" in
    '' | *[![:alnum:].:-]* | *:*:* | *:*[!0-9]*) return 1 ;;
    *[[:upper:]]*)
      _jira_authority="$(printf '%s' "$_jira_authority" | tr '[:upper:]' '[:lower:]')" || return 1
      ;;
  esac
  printf 'https://%s\n' "${_jira_authority%:443}"
}

# Confere os argumentos de jira_curl antes de anexar a autenticação. É uma lista
# de permissões: opção desconhecida é recusada, porque sem saber se ela consome o
# próximo argumento não dá para saber quais argumentos são endereços.
# Ficam de fora as opções que trocam ou expõem a credencial (-u, -K, -n, -v,
# --trace, --location-trusted, --next) e as que enfraquecem o TLS (-k).
_jira_curl_check_args() {
  local _jira_origin _jira_arg _jira_flags _jira_flag _jira_target _jira_refused
  local _jira_targets=0
  _jira_origin="$(_jira_url_origin "$JIRA_URL")" || return 1

  while [ "$#" -gt 0 ]; do
    _jira_arg="$1"
    shift
    _jira_target=''
    _jira_refused=''
    case "$_jira_arg" in
      --url)
        _jira_target="${1:-}"
        [ "$#" -eq 0 ] || shift
        ;;
      --request | --header | --data | --data-ascii | --data-binary | --data-raw | \
        --data-urlencode | --json | --form | --form-string | --url-query | --upload-file | \
        --output | --output-dir | --create-file-mode | --write-out | --dump-header | --stderr | \
        --connect-timeout | --max-time | --speed-limit | --speed-time | --limit-rate | \
        --max-filesize | --max-redirs | --retry | --retry-delay | --retry-max-time | \
        --expect100-timeout | --keepalive-time | --range | --continue-at | --time-cond | \
        --etag-save | --etag-compare | --user-agent | --referer | --cookie | --cookie-jar | \
        --proxy | --noproxy | --cacert | --capath)
        [ "$#" -eq 0 ] || shift
        continue
        ;;
      --get | --head | --include | --fail | --fail-with-body | --silent | --show-error | \
        --location | --compressed | --globoff | --remote-name | --remote-header-name | \
        --remote-time | --create-dirs | --no-buffer | --progress-bar | --no-progress-meter | \
        --retry-connrefused | --retry-all-errors | --http1.0 | --http1.1 | --http2 | \
        --tlsv1.2 | --tlsv1.3 | --ipv4 | --ipv6 | --path-as-is | --post301 | --post302 | \
        --post303 | --form-escape | --remove-on-error | --clobber | --no-clobber | --raw)
        continue
        ;;
      --*)
        _jira_refused="${_jira_arg%%=*}"
        ;;
      -?*)
        # Opções curtas podem vir agrupadas (-sSfL) ou com valor colado (-XPOST).
        _jira_flags="${_jira_arg#-}"
        while [ -n "$_jira_flags" ]; do
          _jira_flag="${_jira_flags%"${_jira_flags#?}"}"
          _jira_flags="${_jira_flags#?}"
          case "$_jira_flag" in
            [046fgGiIJLNORsS] | '#') ;;
            [AbcCdDeFHmorTwxXyYz])
              [ -n "$_jira_flags" ] || [ "$#" -eq 0 ] || shift
              _jira_flags=''
              ;;
            *)
              _jira_refused="-$_jira_flag"
              _jira_flags=''
              ;;
          esac
        done
        [ -n "$_jira_refused" ] || continue
        ;;
      *)
        _jira_target="$_jira_arg"
        ;;
    esac

    if [ -n "$_jira_refused" ]; then
      printf '%s\n' "Opção do curl não permitida em jira_curl: $_jira_refused" >&2
      return 1
    fi
    if [ "$(_jira_url_origin "$_jira_target")" != "$_jira_origin" ]; then
      printf '%s\n' "Endereço recusado: jira_curl só envia credenciais para $_jira_origin" >&2
      return 1
    fi
    _jira_targets=$((_jira_targets + 1))
  done

  [ "$_jira_targets" -gt 0 ] || {
    printf '%s\n' "jira_curl precisa de um endereço do Jira." >&2
    return 1
  }
}

# Roda sempre em subshell: desligar xtrace aqui não afeta o chamador.
_jira_curl_credentials() {
  { set +x; } 2>/dev/null
  local _jira_user="${JIRA_EMAIL//\\/\\\\}:${JIRA_API_TOKEN//\\/\\\\}"
  printf 'user = "%s"\n' "${_jira_user//\"/\\\"}"
}

# Transporte bruto: aceita as opções usuais do curl e devolve corpo e código dele.
# Devolve 1 quando a chamada é recusada localmente, sem envio.
jira_curl() {
  jira_require_init || return 1
  _jira_curl_check_args "$@" || return 1

  # As credenciais vão pelo descritor 3: ficam fora dos argumentos do processo e
  # deixam a entrada padrão livre para corpos enviados com --data @-.
  # -q precisa ser o primeiro argumento para ignorar o .curlrc. Com -L, o curl
  # não repassa a credencial de -K quando o redirecionamento muda de origem.
  command curl -q -sS --proto '=https' --proto-redir '=https' -K /dev/fd/3 "$@" 3<<JIRA_CURL_CONFIG
$(_jira_curl_credentials)
JIRA_CURL_CONFIG
}

# _jira_build_url PREFIXO_DA_API [CAMINHO] [nome=valor ...]
# Une JIRA_URL, prefixo e caminho com uma única barra e codifica os parâmetros.
# No caminho, só são codificados os caracteres que nunca são válidos em uma URL,
# então sequências %XX, ? e & já presentes são mantidas.
_jira_build_url() {
  local _jira_base="$JIRA_URL"
  local _jira_prefix="${1:-}"
  local _jira_path="${2:-}"
  local _jira_param _jira_suffix
  [ "$#" -lt 2 ] || shift
  [ "$#" -eq 0 ] || shift

  for _jira_param in "$@"; do
    case "$_jira_param" in
      [[:alnum:]_]*=*) ;;
      *)
        printf '%s\n' "Parâmetro de URL inválido: use nome=valor." >&2
        return 1
        ;;
    esac
  done

  _jira_suffix="$(\jq -rn --arg path "$_jira_path" '
    ($path | sub("^/+"; "") | explode | map(. as $code |
      if . < 33 or . > 126 or ([34, 35, 60, 62, 91, 92, 93, 94, 96, 123, 124, 125] | index($code))
      then [.] | implode | @uri
      else [.] | implode
      end) | join("")) as $endpoint |
    ($ARGS.positional | map(split("=") | (.[0] | @uri) + "=" + (.[1:] | join("=") | @uri))
      | join("&")) as $query |
    (if $endpoint == "" then "" else "/" + $endpoint end) +
    (if $query == "" then ""
     elif ($endpoint | contains("?")) then "&" + $query
     else "?" + $query
     end)
  ' --args "$@")" || {
    printf '%s\n' "Não foi possível montar a URL do Jira." >&2
    return 1
  }

  while [ "${_jira_base%/}" != "$_jira_base" ]; do
    _jira_base="${_jira_base%/}"
  done
  printf '%s%s%s\n' "$_jira_base" "$_jira_prefix" "$_jira_suffix"
}

# jira_api_url [CAMINHO] [nome=valor ...]
# Sem argumentos, devolve a base da API core sem barra final.
jira_api_url() {
  jira_require_init || return 1

  _jira_build_url /rest/api/3 "$@"
}

jira_adf_text() {
  \jq -n --arg text "$1" '{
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
    "$(jira_api_url "issue/$_jira_issue_key" "expand=$_jira_expand")"
}

jira_issue_summary() {
  local _jira_issue_key="$1"

  jira_get_issue "$_jira_issue_key" |
    \jq '{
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

  jira_curl \
    -H "Accept: application/json" \
    "$(jira_api_url search "jql=$_jira_jql" "maxResults=$_jira_max_results")"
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

  \jq -n --argjson body "$(jira_adf_text "$_jira_comment_text")" '{body: $body}' |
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
    \jq '.transitions[] | {id, name}'
}

jira_transition_issue() {
  local _jira_issue_key="$1"
  local _jira_transition_id="$2"

  \jq -n --arg id "$_jira_transition_id" '{transition: {id: $id}}' |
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

  \jq -n \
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

  \jq -n \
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
