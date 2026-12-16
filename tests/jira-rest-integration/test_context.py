"""Origem das credenciais e troca de projeto."""
from harness import Case, EMAIL, TOKEN

INHERITED = {'JIRA_URL': 'https://localhost:1/herdado', 'JIRA_EMAIL': 'herdado', 'JIRA_API_TOKEN': 'herdado'}
GET = 'jira_get_issue DEMO-1'
ISSUE = {'id': '1', 'key': 'DEMO-1', 'fields': {}}


class Context(Case):
    def setUp(self):
        super().setUp()
        self.a = self.make_project('A', self.config(token='token-a'))
        self.b = self.make_project('B', self.config(token='token-b'))
        self.c = self.make_project('C', config=False)

    def test_switching_project_uses_new_credentials(self):
        self.respond(200, ISSUE)
        self.respond(200, ISSUE)
        self.assertOk(self.run_shell(f'jira_init && {GET} && cd ../B && {GET}', cwd=self.a))
        self.assertEqual([r.auth for r in self.requests], [f'{EMAIL}:token-a', f'{EMAIL}:token-b'])

    def test_switching_to_project_without_file_blocks(self):
        for call in (GET, 'jira_api_url', 'jira_curl "$JIRA_URL/x"'):
            self.assertFailed(self.run_shell(f'jira_init && cd ../C && {call}', cwd=self.a))
        self.assertEqual(self.requests, [])

    def test_failed_init_discards_previous_context(self):
        result = self.run_shell(
            f'jira_init; cd ../C; jira_init; echo "url=${{JIRA_URL:-}}${{JIRA_EMAIL:-}}${{JIRA_API_TOKEN:-}}"; {GET}',
            cwd=self.a)
        self.assertFailed(result)
        self.assertEqual(result.out, 'url=\n')
        self.assertIn('não encontrado', result.err)

    def test_invalid_file_discards_previous_context(self):
        (self.c / '.jira-integration').write_text('JIRA_URL=https://localhost\n')
        result = self.run_shell(f'jira_init; cd ../C; jira_init; echo "[${{JIRA_API_TOKEN:-}}]"; {GET}', cwd=self.a)
        self.assertFailed(result)
        self.assertEqual(result.out, '[]\n')

    def test_environment_is_never_accepted(self):
        result = self.run_shell(GET, cwd=self.c, env=INHERITED)
        self.assertFailed(result)
        self.respond(200, ISSUE)
        self.assertOk(self.run_shell(GET, cwd=self.a, env=INHERITED))
        self.assertEqual(self.requests[0].auth, f'{EMAIL}:token-a')

    def test_exported_context_is_not_valid_in_child_shell(self):
        child = f'"$0" -c \'source "$HELPER"; {GET}\''
        shell = '/bin/bash' if self.shell == 'bash' else '/bin/zsh'
        self.respond(200, ISSUE)
        result = self.run_shell(
            'jira_init; export JIRA_URL JIRA_EMAIL _JIRA_CTX_ROOT _JIRA_CTX_URL _JIRA_CTX_PID; '
            f'export JIRA_API_TOKEN=adulterado; {child.replace("$0", shell)}', cwd=self.a)
        self.assertOk(result)
        self.assertEqual(self.requests[0].auth, f'{EMAIL}:token-a')

    def test_git_root_is_used_from_subdirectory(self):
        repo = self.make_project('repo', self.config(token='token-raiz'), git=True)
        (repo / 'src').mkdir()
        (repo / 'src' / '.jira-integration').write_text(self.config(token='token-errado'))
        self.respond(200, ISSUE)
        self.assertOk(self.run_shell(GET, cwd=repo / 'src'))
        self.assertEqual(self.requests[0].auth, f'{EMAIL}:token-raiz')

    def test_worktree_without_file_does_not_search_other_checkout(self):
        repo = self.make_project('repo', git=True)
        self.git(repo, 'add', '.gitignore')
        self.git(repo, 'commit', '-qm', 'base')
        self.git(repo, 'worktree', 'add', '-q', '../arvore')
        result = self.run_shell(f'cd ../repo && jira_init && cd ../arvore && {GET}')
        self.assertFailed(result)
        self.assertIn('arvore', result.err)
        result = self.run_shell(GET, cwd=self.tmp / 'arvore',
                                env={'GIT_DIR': str(repo / '.git'), 'GIT_WORK_TREE': str(repo)})
        self.assertFailed(result)

    def test_outside_git_uses_only_current_directory(self):
        (self.a / 'sub').mkdir()
        self.assertFailed(self.run_shell(GET, cwd=self.a / 'sub'))


class ConfigFile(Case):
    def load(self, text):
        project = self.tmp / 'config'
        project.mkdir(exist_ok=True)
        (project / '.jira-integration').write_bytes(text if isinstance(text, bytes) else text.encode())
        return self.run_shell('jira_init && printf "%s\\n" "$JIRA_URL" "$JIRA_EMAIL" "$JIRA_API_TOKEN"', cwd=project)

    def test_accepted_formats(self):
        token = r'a=b==c\d"e$(touch invadido)`id`%s'
        base = f'JIRA_URL={self.url}/\nJIRA_EMAIL={EMAIL}\nJIRA_API_TOKEN={token}\n'
        for text in (base, base.replace('\n', '\r\n'), base.rstrip('\n'),
                     b'\xef\xbb\xbf' + base.encode(), '# nota\n\n' + base + 'OUTRA=1\n',
                     base + f'JIRA_EMAIL={EMAIL}\n'):
            result = self.load(text)
            self.assertOk(result)
            self.assertEqual(result.out, f'{self.url}\n{EMAIL}\n{token}\n')
        self.assertFalse((self.tmp / 'config' / 'invadido').exists())

    def test_rejected_formats(self):
        url, email, token = f'JIRA_URL={self.url}\n', f'JIRA_EMAIL={EMAIL}\n', f'JIRA_API_TOKEN={TOKEN}\n'
        cases = {
            'falta JIRA_API_TOKEN': url + email,
            'JIRA_EMAIL está vazia': url + 'JIRA_EMAIL=\n' + token,
            'valores diferentes': url + email + token + 'JIRA_API_TOKEN=outro\n',
            'linha 1 não está': TOKEN + '\n' + url + email + token,
            'linha 3 não está': url + email + 'export ' + token,
            'sem aspas': url + email + f'JIRA_API_TOKEN="{TOKEN}"\n',
            'espaço no início ou no fim': url + email + f'JIRA_API_TOKEN={TOKEN} \n',
            'caractere de controle': url + email + f'JIRA_API_TOKEN=a\x01{TOKEN}\n',
            'falta JIRA_URL': '',
        }
        for message, text in cases.items():
            result = self.load(text)
            self.assertFailed(result)
            self.assertIn(message, result.err)
            self.assertEqual(result.out, '')
            self.assertNoSecret(result)

    def test_config_value_reads_one_key(self):
        result = self.run_shell('jira_config_value JIRA_EMAIL')
        self.assertOk(result)
        self.assertEqual(result.out, f'{EMAIL}\n')
        self.assertFailed(self.run_shell('jira_config_value INEXISTENTE'))

    def test_config_value_without_key_does_not_end_the_shell(self):
        for setup in ('', 'set -u'):
            result = self.run_shell(f'{setup}; jira_config_value; echo "vivo $?"')
            self.assertEqual(result.out, 'vivo 1\n')
            self.assertIn('Informe a chave', result.err)
