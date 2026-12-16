"""Carregar e usar o helper não altera o estado do shell chamador."""
from harness import Case
from test_assign import issue as assigned
from test_transport import ISSUE

OPTION = {'id': '21', 'name': 'Concluir', 'to': {'id': '5', 'name': 'Feito', 'statusCategory': {'key': 'done'}}}

LISTED, EMPTY = (200, {'issues': [ISSUE]}), (200, {'issues': []})
MOVE = ((200, {'id': 7, 'type': 'kanban'}), LISTED, LISTED, LISTED, (204, None), LISTED, EMPTY)

TYPES = (200, [{'id': '10', 'name': 'Task', 'statuses': [{'id': '1', 'name': 'A fazer'}]}])
FOUND = (200, {'issues': [{'key': 'DEMO-1', 'fields': {'issuetype': {'id': '10'}, 'status': {'id': '1'}}}], 'isLast': True})
PROJECT = (TYPES, (200, {'id': '1', 'key': 'DEMO', 'name': 'Demo'}),
           (200, {'values': [{'id': 7, 'name': 'B', 'type': 'simple'}], 'isLast': True}),
           (200, {'columnConfig': {'columns': []}}), (200, {'values': [], 'isLast': True}), EMPTY,
           TYPES, FOUND, (200, {'transitions': [OPTION]}))
SCRUM = (200, {'id': 7, 'type': 'scrum'}), (200, {'values': [{'id': 4, 'name': 'S', 'state': 'active'}], 'isLast': True})
IN_SPRINT = (200, {'issues': [{**ISSUE, 'fields': {**ISSUE['fields'], 'sprint': {'id': 4, 'name': 'S', 'state': 'active'}}}]})
ENTER = (LISTED, LISTED, LISTED, EMPTY, (204, None), IN_SPRINT, EMPTY, IN_SPRINT)

# Imprime variáveis, opções, traps e diretório em formato comparável. As variáveis
# voláteis do próprio shell e o contexto público do helper ficam de fora.
SNAPSHOT = r'''
snapshot() {
  {
    if [ -n "${ZSH_VERSION:-}" ]; then typeset; else ( set -o posix; set ); fi |
      LC_ALL=C grep -Ev '^(integer |readonly |array |tied |undefined |float |local |[0-9]+ )*(_|[?!#$*@0-9-]|RANDOM|SRANDOM|SECONDS|LINENO|BASH_.*|PIPESTATUS|pipestatus|status|FUNCNAME|EPOCH.*|TTYIDLE|ERRNO|zsh_.*|ZSH_EVAL_CONTEXT|ZSH_SUBSHELL|PPID|JIRA_(URL|EMAIL|API_TOKEN)|_JIRA_CTX_[A-Z]+)='
    set +o
    trap
    pwd
    printf '%s\n' "$PATH" "$#" "$@"
  }
}
'''

# Nomes comuns em scripts e nomes especiais do Zsh.
CALLER_VARS = ('key', 'config_path', 'root', 'issue_key', 'expand', 'jql', 'max_results', 'summary',
               'comment_text', 'transition_id', 'project_key', 'issue_type', 'description', 'body', 'url',
               'payload_file', 'inward_issue', 'outward_issue', 'link_type', 'endpoint', 'line', 'code')

ALL_CALLS = r'''
jira_api_url issue/DEMO-1; jira_agile_url board/7; jira_software_url board/7/issue a=b
jira_project_root; jira_config_path; jira_memories_path
jira_adf_text texto
jira_adf_text texto | jira_adf_to_text
jira_get_issue DEMO-1
jira_issue_summary DEMO-1
jira_issue_fields DEMO-1 summary
jira_issue_state DEMO-1 labels
jira_search "project = DEMO"
jira_search_all "project = DEMO"
jira_get_comments DEMO-1
jira_recent_comments DEMO-1
jira_issue_context DEMO-1 1 labels
jira_issues_context "DEMO-1 DEMO-2" 1
jira_comments_all DEMO-1
jira_add_comment DEMO-1 texto
jira_transition_names DEMO-1
jira_transition_issue DEMO-1 21
jira_create_issue DEMO resumo
jira_edit_issue_file DEMO-1 payload.json
jira_link_issues DEMO-1 DEMO-2
jira_fields
jira_myself
jira_assign DEMO-1 me
jira_transition_options DEMO-1 fields
jira_transition_to DEMO-1 Feito
jira_comment_mark DEMO-1
jira_find_comment DEMO-1 texto
jira_advance_issue DEMO-1 --to "A fazer" --comment texto
jira_create_issue_file nova.json; jira_create_issue_file --plan nova.json
jira_board_places 7 DEMO-1
jira_move_to_board 7 DEMO-1
jira_move_to_backlog 7 DEMO-1
jira_create_and_place nova.json --backlog
jira_create_fields DEMO Task
jira_edit_fields DEMO-1
jira_project_metadata DEMO
jira_project_transitions DEMO
jira_board_sprints 7
jira_move_to_sprint 7 active DEMO-1
jira_create_and_place nova.json --active-sprint 7
'''


class Scope(Case):
    def prepare_all(self):
        (self.project / 'payload.json').write_text('{"fields":{"summary":"novo"}}')
        (self.project / 'nova.json').write_text(
            '{"fields":{"summary":"nova","project":{"key":"D"},"issuetype":{"name":"Task"}}}')
        for status, body in ((200, ISSUE), (200, ISSUE), (200, ISSUE), (200, ISSUE), (200, {'issues': []}), (200, {'issues': []}),
                             (200, {'comments': []}), (200, {'comments': [], 'total': 0}),
                             (200, ISSUE), (200, {'comments': [], 'total': 0}),
                             (200, {'issues': [ISSUE]}), (200, {'comments': [], 'total': 0}),
                             (200, {**ISSUE, 'id': '2', 'key': 'DEMO-2'}), (200, {'comments': [], 'total': 0}),
                             (200, {'comments': [], 'total': 0}),
                             (201, {'id': '1'}), (200, {'transitions': []}), (204, None),
                             (201, {'id': '1', 'key': 'DEMO-3'}), (204, None), (201, None), (200, []),
                             (200, {'accountId': 'conta-1'}),
                             (200, ISSUE), (204, None), (200, assigned('conta-1')),
                             (200, {'transitions': []}),
                             (200, ISSUE), (200, {'transitions': [OPTION]}), (204, None),
                             (200, {**ISSUE, 'fields': {**ISSUE['fields'], 'status': OPTION['to']}}),
                             (200, {'comments': [], 'total': 0}), (200, {'comments': [], 'total': 0}),
                             (200, ISSUE), (200, {'comments': [], 'total': 0}), (201, {'id': '8'}),
                             (201, {'id': '1', 'key': 'DEMO-3'}),
                             (200, {'id': 7, 'type': 'kanban'}), (200, {'issues': [ISSUE]}), (200, {'issues': [ISSUE]}),
                             (200, {'issues': []}), *MOVE, *MOVE[:4],
                             EMPTY, (201, {'id': '10001', 'key': 'DEMO-1'}),
                             (200, {'issueTypes': [{'id': '10', 'name': 'Task'}], 'total': 1}),
                             (200, {'fields': [], 'total': 0}), (200, {'fields': {}}), *PROJECT,
                             *SCRUM, *SCRUM, *ENTER, *SCRUM, EMPTY, (201, {'id': '10001', 'key': 'DEMO-1'}), *ENTER):
            self.respond(status, body)

    def check_unchanged(self, setup, calls, env=None):
        assigned = ''.join(f'{name}=original\n' for name in CALLER_VARS)
        result = self.run_shell(f'''{SNAPSHOT}
            {assigned}
            trap 'echo saida >/dev/null' EXIT
            trap 'echo term >/dev/null' TERM
            set -- um "dois três"
            {setup}
            snapshot "$@" > "$TMPDIR/antes"
            source "$HELPER"
            {{ {calls}
            }} >/dev/null
            snapshot "$@" > "$TMPDIR/depois"
            diff "$TMPDIR/antes" "$TMPDIR/depois" && command -v jq >/dev/null''', source=False, env=env)
        self.assertOk(result)
        self.assertEqual(result.out, '')

    def test_loading_has_no_side_effects(self):
        self.check_unchanged('', ':')

    def test_direct_calls_preserve_caller(self):
        self.prepare_all()
        self.check_unchanged('', 'jira_init\n' + ALL_CALLS)

    def test_direct_calls_preserve_caller_in_strict_mode(self):
        self.prepare_all()
        self.check_unchanged('set -euo pipefail', 'jira_init\n' + ALL_CALLS)

    def test_subshell_calls_preserve_caller(self):
        self.prepare_all()
        self.check_unchanged('', f'( jira_init\n{ALL_CALLS} )')

    def test_zsh_special_path_is_untouched(self):
        result = self.run_shell('before=$PATH; jira_init; jira_api_url issue/DEMO-1; [ "$PATH" = "$before" ]')
        self.assertOk(result)


class CallerOptions(Case):
    """O helper funciona sob opções que o chamador pode ter ligado, sem alterá-las."""

    FLOW = ('jira_init && jira_issue_summary DEMO-1 >/dev/null && jira_add_comment DEMO-1 "a b\n\nc" >/dev/null && '
            'jira_edit_issue_file DEMO-1 payload.json && jira_curl -sSfL -o /dev/null "$(jira_api_url field a=b)" && '
            'jira_search_all "project = D" 5 summary >/dev/null && '
            'jira_issues_context "DEMO-1, DEMO-2" 0 >/dev/null && '
            'report="$(jira_advance_issue DEMO-1 --assign me --to Feito --comment "a/b: c")" && '
            'jira_advance_issue DEMO-1 --assign me --to Feito --comment "a/b: c" --resume - <<< "$report" >/dev/null && '
            'jira_move_to_board 7 "DEMO-1, demo-1" >/dev/null && '
            'jira_create_and_place nova.json --board 7 >/dev/null 2>&1')
    SETUPS = {
        'bash': ('set -o posix', 'set -euo pipefail', 'set -f', 'set -C', 'IFS=/:-', 'shopt -s nullglob extglob',
                 'shopt -s failglob', 'set -a'),
        'zsh': ('setopt sh_word_split ksh_arrays', 'setopt extended_glob glob_subst null_glob', 'emulate sh',
                'emulate ksh', 'setopt err_return no_unset', 'setopt no_clobber no_multios octal_zeroes', 'IFS=/:-',
                'setopt posix_builtins posix_identifiers ksh_glob', 'setopt all_export warn_create_global'),
    }

    final = {**ISSUE, 'fields': {**ISSUE['fields'], 'status': OPTION['to'], 'assignee': {'accountId': 'eu'}}}
    comment = {'id': '9', 'author': {'accountId': 'eu'}, 'body': {'type': 'doc', 'version': 1, 'content': [
        {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'a/b: c'}]}]}}

    def test_flow_under_caller_options(self):
        (self.project / 'payload.json').write_text('{"fields":{"summary":"novo"}}')
        (self.project / 'nova.json').write_text(
            '{"fields":{"summary":"nova","project":{"key":"D"},"issuetype":{"name":"Task"}}}')
        for setup in self.SETUPS[self.shell]:
            self.requests.clear()
            for status, body in ((200, ISSUE), (201, {'id': '1'}), (204, None), (200, []),
                                 (200, {'issues': [ISSUE], 'nextPageToken': 'a/b:c'}), (200, {'issues': []}),
                                 (200, {'issues': [ISSUE]}), (200, {**ISSUE, 'id': '2', 'key': 'DEMO-2'}),
                                 (200, {'accountId': 'eu'}), (200, ISSUE), (200, {'comments': [], 'total': 0}), (204, None),
                                 (200, self.final), (200, {'transitions': [OPTION]}), (204, None), (200, self.final),
                                 (201, {'id': '9'}), (200, {'accountId': 'eu'}), (200, self.final), (200, self.comment), *MOVE,
                                 MOVE[0], EMPTY, (201, {'id': '10001', 'key': 'DEMO-1'}), *MOVE[1:]):
                self.respond(status, body)
            result = self.run_shell(f'{setup}\nsource "$HELPER"\n{self.FLOW}', source=False)
            self.assertEqual((result.code, result.err), (0, ''), setup)
            self.assertEqual(len(self.requests), 36, setup)
            self.assertEqual(self.requests[5].query['nextPageToken'], 'a/b:c', setup)
            self.assertEqual(len(self.requests[1].json['body']['content']), 2, setup)
            self.assertEqual(self.requests[3].query, {'a': 'b'}, setup)
