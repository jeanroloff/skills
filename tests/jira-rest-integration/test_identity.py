"""Identidade da credencial, presa ao contexto em que foi resolvida."""
from harness import Case, EMAIL

PATH = '/rest/api/3/myself'


def account(n=1):
    return {'self': 'x', 'accountId': f'conta:{n}', 'displayName': f'Pessoa Nº {n}', 'emailAddress': EMAIL,
            'active': True, 'timeZone': 'America/Sao_Paulo'}


def me(n=1):
    return {'accountId': f'conta:{n}', 'displayName': f'Pessoa Nº {n}'}


class Identity(Case):
    def test_account_without_email(self):
        self.respond(200, account())
        result = self.run_shell('set -euo pipefail; jira_myself')
        self.assertOk(result)
        self.assertEqual(result.json, me())
        self.assertEqual((self.requests[0].path, self.requests[0].raw_query), (PATH, ''))

    def test_reused_in_the_current_shell(self):
        self.respond(200, account())
        result = self.run_shell('jira_myself >/dev/null && jira_myself >/dev/null && (jira_myself) >/dev/null && '
                                'echo "$(jira_myself)"')
        self.assertOk(result)
        self.assertEqual(result.json, me())
        self.assertEqual(len(self.requests), 1)

    def test_subshell_does_not_keep_the_answer(self):
        # $(...) não altera o shell corrente: sem chamada direta antes, há nova consulta.
        self.respond(200, account())
        self.respond(200, account())
        self.assertOk(self.run_shell('a="$(jira_myself)"; b="$(jira_myself)"; [ "$a" = "$b" ]'))
        self.assertEqual(len(self.requests), 2)

    def test_project_change_discards_it(self):
        other = self.make_project('outro', self.config(email='outra@exemplo.test', token='outro-token'))
        self.make_project('sem-arquivo', config=False)
        self.respond(200, account(1))
        self.respond(200, account(2))
        self.respond(200, account(1))
        result = self.run_shell(f'jira_myself; cd "{other}"; jira_myself; cd ../projeto; jira_myself; '
                                'cd ../sem-arquivo; jira_myself; echo "[$?][${_JIRA_CTX_ACCOUNT:-}]"')
        lines = result.out.splitlines()
        self.assertEqual([line.count('conta:1') for line in lines[:3]], [1, 0, 1])
        self.assertEqual(lines[3], '[10][]')
        self.assertEqual([r.auth.split(':')[0] for r in self.requests], [EMAIL, 'outra@exemplo.test', EMAIL])

    def test_credential_change_discards_it(self):
        (self.project / 'novo').write_text(self.config(token='token-novo'))
        self.respond(200, account(1))
        self.respond(200, account(2))
        result = self.run_shell('jira_myself >/dev/null; cp novo .jira-integration; jira_init; jira_myself')
        self.assertEqual(result.json, me(2))
        self.assertEqual(self.requests[1].auth, f'{EMAIL}:token-novo')

    def test_credential_change_that_fails_leaves_nothing(self):
        self.respond(200, account(1))
        self.respond(401, {'errorMessages': ['credencial inválida']})
        result = self.run_shell('jira_myself >/dev/null; jira_init; jira_myself; echo "$? [${_JIRA_CTX_ACCOUNT:-}]"')
        self.assertEqual(result.out, '41 []\n')

    def test_without_permission_nothing_is_kept(self):
        for status in (401, 403):
            self.requests.clear()
            self.respond(status, {'errorMessages': ['negado']})
            self.respond(200, account())
            result = self.run_shell('jira_myself; echo "$? [${_JIRA_CTX_ACCOUNT:-}]"; jira_myself')
            self.assertEqual(result.out.splitlines()[0], f'{status - 360} []')
            self.assertEqual(len(self.requests), 2)

    def test_answer_without_account_is_an_error(self):
        for body in ({}, {'accountId': None}, {'accountId': ''}, []):
            self.respond(200, body)
            result = self.run_shell('jira_myself')
            self.assertFailed(result, 13)
            self.assertEqual(result.out, '')

    def test_never_exported_nor_inherited(self):
        self.respond(200, account())
        result = self.run_shell('set -a; jira_myself >/dev/null; env; export _JIRA_CTX_ACCOUNT; jira_require_init; env')
        self.assertNotIn('conta:1', result.out)
        self.respond(200, account(2))
        result = self.run_shell('jira_myself', env={'_JIRA_CTX_ACCOUNT': '{"accountId":"falsa"}'})
        self.assertEqual(result.json, me(2))
