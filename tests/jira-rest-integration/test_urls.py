"""Composição de URLs das APIs core, Agile e Software."""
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
        result = self.run_shell('jira_init && jira_curl "$(jira_api_url search/jql "jql=$JQL" "maxResults=5")"',
                                env={'JQL': jql})
        self.assertOk(result)
        self.assertEqual(self.requests[0].query, {'jql': jql, 'maxResults': '5'})
        self.assertEqual(self.requests[0].path, '/rest/api/3/search/jql')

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

    def test_jq_alias_does_not_change_output(self):
        # Aliases só são expandidos em shells interativos ou com a opção ligada.
        result = self.run_shell('''if [ -n "${BASH_VERSION:-}" ]; then shopt -s expand_aliases; fi
alias jq='jq -C'
source "$HELPER"
jira_init && jira_api_url issue a=b''', source=False)
        self.assertOk(result)
        self.assertEqual(result.out.strip(), f'{self.url}/rest/api/3/issue?a=b')


class SoftwareUrls(Case):
    BASES = {'jira_agile_url': '/rest/agile/1.0', 'jira_software_url': '/rest/software/1.0'}

    def test_base_path_and_parameters(self):
        for name, base in self.BASES.items():
            for setup in ('', 'set -euo pipefail'):
                result = self.run_shell(f'''{setup}
                    jira_init; {name}; {name} /; {name} board/7; {name} //board/7/issue
                    {name} board/7/issue 'jql=key in ("D-1") & ação?' reconcileIssues=1 reconcileIssues=2''')
                self.assertOk(result)
                self.assertEqual(result.out.replace(self.url, '').splitlines(), [
                    base, base, f'{base}/board/7', f'{base}/board/7/issue',
                    f'{base}/board/7/issue?jql=key%20in%20%28%22D-1%22%29%20%26%20a%C3%A7%C3%A3o%3F'
                    '&reconcileIssues=1&reconcileIssues=2'])

    def test_core_url_is_unchanged(self):
        self.assertEqual(self.run_shell('jira_init; jira_api_url board/7').out.strip(), f'{self.url}/rest/api/3/board/7')

    def test_same_origin_protection(self):
        self.respond(200, {'id': 7})
        result = self.run_shell('jira_curl "$(jira_agile_url board/7)"')
        self.assertOk(result)
        self.assertEqual((self.requests[0].path, self.requests[0].auth.split(':')[0]),
                         ('/rest/agile/1.0/board/7', 'pessoa.ficticia@exemplo.test'))
        for name in self.BASES:
            # O caminho nunca troca a origem, e um parâmetro inválido não gera URL.
            result = self.run_shell(f'{name} "{self.other_url}/x"')
            self.assertTrue(result.out.startswith(self.url + '/rest/'))
            result = self.run_shell(f'{name} board semigual')
            self.assertFailed(result, 1)
            self.assertEqual(result.out, '')

    def test_need_a_valid_context(self):
        project = self.make_project('vazio', config=False)
        for name in self.BASES:
            result = self.run_shell(f'{name} board/7', cwd=project, env={'JIRA_URL': 'https://herdado.exemplo.test'})
            self.assertFailed(result, 1)
            self.assertEqual(result.out, '')
