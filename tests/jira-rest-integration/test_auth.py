"""A credencial só vai para a origem configurada e não aparece em lugar nenhum."""
from harness import Case, EMAIL, TOKEN

EXPORTED = {'JIRA_URL': 'https://localhost:1', 'JIRA_EMAIL': 'x', 'JIRA_API_TOKEN': TOKEN}


class Origin(Case):
    def test_invalid_jira_url_is_rejected(self):
        for url in (self.url.replace('https:', 'http:'), self.url.replace('https://', ''), 'https://',
                    self.url.replace('https://', f'https://pessoa:{TOKEN}@'), self.url + '?a=b',
                    self.url + '#x', 'https://localhost\\@exemplo.invalid', 'https://{a,b}.invalid',
                    'ftp://localhost', 'https://localhost:porta'):
            project = self.make_project('url', self.config(url=url))
            result = self.run_shell('jira_init; jira_get_issue DEMO-1', cwd=project)
            self.assertFailed(result)
            self.assertIn('JIRA_URL deve ter o formato', result.err)
            self.assertNoSecret(result)
            for path in (project / '.jira-integration', project / '.gitignore'):
                path.unlink()
            project.rmdir()
        self.assertEqual(self.curl_args, [])

    def test_foreign_targets_never_reach_curl(self):
        site = self.url.split('/caso')[0]
        for target in ('"$OTHER_URL/x"', '--url "$OTHER_URL/x"', '"$JIRA_URL/x" "$OTHER_URL/x"',
                       '-o "$JIRA_URL" "$OTHER_URL/x"', '-sSo saida "$OTHER_URL"', 'exemplo.invalid',
                       f'"{site}.exemplo.invalid/"', f'"{site}@exemplo.invalid/"', f'"{site}\\\\@exemplo.invalid/"',
                       '"http://${JIRA_URL#https://}/x"', f'"https://a:b@{site[8:]}/"',
                       '"https://{localhost,exemplo.invalid}/"', '""', '', '-X', '--url'):
            result = self.run_shell(f'jira_init && jira_curl {target}')
            self.assertFailed(result, 1)
        self.assertEqual(self.curl_args, [])

    def test_unsafe_options_are_refused(self):
        for option in ('-u a:b', '-ua:b', '--user=a:b', '-K cfg', '--config cfg', '-n', '--netrc', '-k', '-sSk',
                       '--insecure', '-v', '--verbose', '--trace -', '--trace-ascii -', '--location-trusted',
                       '--next', '-:', '--loc', '--proto "=http"', '--', '--oauth2-bearer x', '--opcao-nova'):
            result = self.run_shell(f'jira_init && jira_curl {option} "$(jira_api_url field)"')
            self.assertFailed(result, 1)
            self.assertIn('não permitida', result.err)
        self.assertEqual(self.curl_args, [])

    def test_case_insensitive_matching_cannot_weaken_the_option_list(self):
        # No curl, -a é booleana e -A consome um valor: confundi-las esconderia um endereço.
        if self.shell != 'bash':
            self.skipTest('nocasematch só existe no Bash')
        result = self.run_shell('jira_init; shopt -s nocasematch; '
                                'jira_curl -a "$OTHER_URL/x" "$(jira_api_url field)"; echo "$?"; shopt -q nocasematch')
        self.assertOk(result)
        self.assertEqual(result.out, '1\n')
        self.assertIn('nocasematch', result.err)
        self.assertEqual(self.curl_args, [])

    def test_usual_options_still_work(self):
        self.respond(200, 'ok')
        result = self.run_shell(
            'jira_init && jira_curl -sSfLXPOST -H "X-Teste: -k" --data-raw "-u a:b" -w"%{http_code}" '
            '--max-time 20 -o /dev/null --url "$(jira_api_url field)"')
        self.assertOk(result)
        self.assertEqual(result.out, '200')
        self.assertEqual(self.requests[0].body, b'-u a:b')
        self.assertEqual(self.requests[0].headers['X-Teste'], '-k')

    def test_equivalent_origin_is_accepted(self):
        self.respond(200, '{}')
        self.assertOk(self.run_shell('jira_init && jira_curl "HTTPS://LOCALHOST:${JIRA_URL#https://localhost:}/x"'))
        result = self.run_shell('_jira_url_origin https://Empresa.atlassian.net:443/x; _jira_url_origin "https://a.b?x"')
        self.assertEqual(result.out, 'https://empresa.atlassian.net\nhttps://a.b\n')


class Redirects(Case):
    GET = 'jira_init && jira_curl -fL "$(jira_api_url attachment/content/1)"'

    def test_download_redirect_to_other_origin_drops_credential(self):
        self.respond(303, headers={'Location': f'{self.other_url}/arquivo?token=assinado'})
        self.respond(200, b'\x00conteudo')
        result = self.run_shell(self.GET)
        self.assertOk(result)
        self.assertEqual(result.out, '\x00conteudo')
        self.assertEqual([r.auth for r in self.requests], [f'{EMAIL}:{TOKEN}', None])
        self.assertNotEqual(self.requests[0].origin, self.requests[1].origin)

    def test_download_redirect_to_other_host_drops_credential(self):
        self.respond(302, headers={'Location': f'{self.url.replace("localhost", "127.0.0.1")}/arquivo'})
        self.respond(200, 'ok')
        self.assertOk(self.run_shell(self.GET))
        self.assertEqual([r.auth for r in self.requests], [f'{EMAIL}:{TOKEN}', None])

    def test_same_origin_redirect_keeps_credential(self):
        self.respond(302, headers={'Location': f'{self.url}/outro'})
        self.respond(200, 'ok')
        self.assertOk(self.run_shell(self.GET))
        self.assertEqual(self.requests[1].auth, f'{EMAIL}:{TOKEN}')

    def test_redirect_to_http_is_blocked(self):
        self.respond(302, headers={'Location': self.url.replace('https:', 'http:') + '/arquivo'})
        self.assertFailed(self.run_shell(self.GET), 1)
        self.assertEqual(len(self.requests), 1)

    def test_user_curl_configuration_is_ignored(self):
        (self.home / '.curlrc').write_text(
            'user-agent = "do-curlrc"\nlocation-trusted\nverbose\nuser = "outro:outro"\n')
        (self.home / '.netrc').write_text('machine localhost login outro password outro\n')
        self.respond(303, headers={'Location': f'{self.other_url}/arquivo'})
        self.respond(200, 'ok')
        result = self.run_shell(self.GET)
        self.assertOk(result)
        self.assertNotIn('do-curlrc', self.requests[0].headers['User-Agent'])
        self.assertEqual([r.auth for r in self.requests], [f'{EMAIL}:{TOKEN}', None])
        self.assertEqual(result.err, '')


class Secrets(Case):
    record_all = True

    FLOW = ('jira_init; jira_issue_summary DEMO-1; jira_add_comment DEMO-1 texto; '
            'jira_curl "$(jira_api_url field)"; (cd .. && jira_get_issue DEMO-1); :')

    def check_flow(self, setup, env=None):
        for status, body in ((200, {'key': 'DEMO-1', 'fields': {}}), (201, {'id': '1'}), (200, [])):
            self.respond(status, body)
        result = self.run_shell(f'{setup}\n{self.FLOW}', env=env)
        self.assertOk(result)
        self.assertEqual(len(self.requests), 3)
        self.assertEqual({r.auth for r in self.requests}, {f'{EMAIL}:{TOKEN}'})
        self.assertTrue(self.recorded('env', 'curl') and self.recorded('env', 'jq') and self.recorded('env', 'awk'))
        self.assertNoSecret(result)
        return result

    def test_plain_run(self):
        self.check_flow('')

    def test_xtrace(self):
        self.assertIn('jira_init', self.check_flow('set -x').err)

    def test_previously_exported_variables(self):
        # O próprio registro de env prova que nenhum subprocesso recebeu o valor.
        self.check_flow('set -x', env=EXPORTED)

    def test_lazy_init_with_exported_variables(self):
        self.respond(200, {'key': 'DEMO-1', 'fields': {}})
        result = self.run_shell('jira_get_issue DEMO-1', env=EXPORTED)
        self.assertOk(result)
        self.assertNoSecret(result)

    def test_allexport(self):
        self.check_flow('set -a')

    def test_export_after_init(self):
        self.respond(200, {'key': 'DEMO-1', 'fields': {}})
        result = self.run_shell('jira_init; export JIRA_API_TOKEN; jira_get_issue DEMO-1')
        self.assertOk(result)
        self.assertNoSecret(result)

    def test_special_characters_in_token(self):
        token = r'a"b\c\\d$e`f`:g=h #i' + "'"
        project = self.make_project('especial', self.config(token=token))
        self.respond(200, {'key': 'DEMO-1', 'fields': {}})
        self.assertOk(self.run_shell('jira_get_issue DEMO-1', cwd=project))
        self.assertEqual(self.requests[0].auth, f'{EMAIL}:{token}')

    def test_context_variables_are_not_created_or_announced(self):
        result = self.run_shell('_jira_context_unexport; jira_require_init 2>/dev/null; '
                                'echo "[${JIRA_URL+x}${JIRA_EMAIL+x}${JIRA_API_TOKEN+x}${_JIRA_CTX_ROOT+x}]"',
                                cwd=self.make_project('vazio', config=False))
        self.assertEqual(result.out, '[]\n')
        if self.shell == 'zsh':
            result = self.run_shell('setopt warn_create_global; jira_init')
            self.assertEqual((result.code, result.err), (0, ''))
