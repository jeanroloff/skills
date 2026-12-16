"""Composição de URLs da API core."""
from harness import Case


class Urls(Case):
    def url_of(self, args, setup=''):
        result = self.run_shell(f'{setup}\njira_init && jira_api_url {args}')
        self.assertOk(result)
        self.assertTrue(result.out.endswith('\n'))
        return result.out[:-1].replace(self.url, '', 1)

    def test_base_without_arguments(self):
        for setup in ('', 'set -u', 'set -euo pipefail'):
            self.assertEqual(self.url_of('', setup), '/rest/api/3')
        self.assertEqual(self.url_of('/'), '/rest/api/3')
        result = self.run_shell('set -u; jira_init; echo "$(jira_api_url)/issue/DEMO-1"')
        self.assertEqual(result.out.strip(), f'{self.url}/rest/api/3/issue/DEMO-1')

    def test_single_slash_between_base_and_path(self):
        project = self.make_project('barras', self.config(url=self.url + '///'))
        for path in ('issue/DEMO-1', '/issue/DEMO-1', '//issue/DEMO-1'):
            result = self.run_shell(f'jira_init && jira_api_url {path}', cwd=project)
            self.assertEqual(result.out.strip(), f'{self.url}/rest/api/3/issue/DEMO-1')

    def test_parameters_are_encoded(self):
        self.respond(200, {'issues': []})
        jql = 'project = "DEMO" AND text ~ "ação & reação?" AND x=1#+%'
        result = self.run_shell('jira_init && jira_curl "$(jira_api_url search "jql=$JQL" "maxResults=5")"',
                                env={'JQL': jql})
        self.assertOk(result)
        self.assertEqual(self.requests[0].query, {'jql': jql, 'maxResults': '5'})
        self.assertEqual(self.requests[0].path, '/rest/api/3/search')

    def test_parameters_join_existing_query(self):
        self.assertEqual(self.url_of('"issue/D-1?expand=names" fields=summary'),
                         '/rest/api/3/issue/D-1?expand=names&fields=summary')

    def test_unsafe_characters_in_path_are_encoded_once(self):
        self.assertEqual(self.url_of("'user/search?query=José da Silva&x=%20[1]{a,b}#f'"),
                         '/rest/api/3/user/search?query=Jos%C3%A9%20da%20Silva&x=%20%5B1%5D%7Ba,b%7D%23f')

    def test_no_globbing(self):
        (self.project / 'issue').mkdir()
        (self.project / 'issue' / 'DEMO-1xfields=a').write_text('')
        self.assertEqual(self.url_of('"issue/DEMO-1?fields=*"'), '/rest/api/3/issue/DEMO-1?fields=*')

    def test_invalid_parameter_fails(self):
        for value in ('semigual', '=x', '--arg'):
            result = self.run_shell(f'jira_init && jira_api_url issue {value}')
            self.assertFailed(result)
            self.assertEqual(result.out, '')

    def test_search_wrapper_encodes_jql(self):
        self.respond(200, {'issues': []})
        jql = "project = DEMO AND status = 'Em análise' ORDER BY updated DESC"
        self.assertOk(self.run_shell('jira_init && jira_search "$JQL"', env={'JQL': jql}))
        self.assertEqual(self.requests[0].query, {'jql': jql, 'maxResults': '20'})

    def test_jq_alias_does_not_change_output(self):
        # Aliases só são expandidos em shells interativos ou com a opção ligada.
        result = self.run_shell('''if [ -n "${BASH_VERSION:-}" ]; then shopt -s expand_aliases; fi
alias jq='jq -C'
source "$HELPER"
jira_init && jira_api_url issue a=b''', source=False)
        self.assertOk(result)
        self.assertEqual(result.out.strip(), f'{self.url}/rest/api/3/issue?a=b')
