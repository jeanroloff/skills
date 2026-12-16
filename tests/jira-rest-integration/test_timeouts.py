"""Limites de tempo. As saídas simuladas reproduzem as do curl 8.7.1 real, em que
size_request é 0 mesmo depois do envio e só time_pretransfer distingue os casos."""
from harness import Case

READ = 'jira_get_issue D-1'
WRITE = 'jira_transition_issue D-1 21'
BEFORE = (28, '\n000 0.000000', 'curl: (28) SSL connection timeout\n')
AFTER = (28, '\n000 0.007884', 'curl: (28) Operation timed out\n')


class Timeouts(Case):
    def options(self, index=-1):
        """Última ocorrência de cada opção com valor, como o curl a interpreta."""
        args = self.curl_args[index]
        return {a: b for a, b in zip(args, args[1:]) if a.startswith('--')}

    def test_defaults(self):
        self.simulate_curl(0, '{"key":"D-1"}\n200 0.1')
        self.assertOk(self.run_shell(READ))
        options = self.options()
        self.assertEqual((options['--connect-timeout'], options['--max-time'], options['--speed-time']),
                         ('10', '60', '60'))

    def test_raw_transport_has_no_total_limit(self):
        self.simulate_curl(0)
        self.assertOk(self.run_shell('jira_init && jira_curl "$(jira_api_url x)"'))
        self.assertNotIn('--max-time', self.curl_args[0])
        self.assertEqual(self.options()['--connect-timeout'], '10')

    def test_caller_options_prevail(self):
        self.simulate_curl(0)
        self.assertOk(self.run_shell(
            'jira_init && jira_curl --connect-timeout 3 --speed-time 9 --max-time 900 "$(jira_api_url x)"'))
        options = self.options()
        self.assertEqual((options['--connect-timeout'], options['--max-time'], options['--speed-time']),
                         ('3', '900', '9'))

    def test_settings(self):
        self.simulate_curl(0, '{"key":"D-1"}\n200 0.1')
        self.assertOk(self.run_shell(f'JIRA_CONNECT_TIMEOUT=4; JIRA_STALL_TIMEOUT=5; {READ}',
                                     env={'JIRA_MAX_TIME': '120'}))
        options = self.options()
        self.assertEqual((options['--connect-timeout'], options['--max-time'], options['--speed-time']),
                         ('4', '120', '5'))

    def test_settings_in_credentials_file_are_ignored(self):
        project = self.make_project('misto', self.config() + 'JIRA_MAX_TIME=1\n')
        self.simulate_curl(0, '{"key":"D-1"}\n200 0.1')
        self.assertOk(self.run_shell(READ, cwd=project))
        self.assertEqual(self.options()['--max-time'], '60')

    def test_invalid_settings_send_nothing(self):
        for name in ('JIRA_CONNECT_TIMEOUT', 'JIRA_MAX_TIME', 'JIRA_STALL_TIMEOUT'):
            for value in ('0', '-1', '1.5', 'abc', '1 --insecure', '010', '1000000', '99999999999999999999'):
                result = self.run_shell(WRITE, env={name: value})
                self.assertFailed(result, 10)
                self.assertIn(name, result.err)
        self.assertEqual(self.curl_args, [])

    def test_timeout_before_sending(self):
        for call in (READ, WRITE):
            self.simulate_curl(*BEFORE)
            result = self.run_shell(call)
            self.assertFailed(result, 11)
            self.assertIn('(curl 28). Nada foi enviado', result.err)

    def test_timeout_after_sending(self):
        self.simulate_curl(*AFTER)
        self.assertFailed(self.run_shell(READ), 11)
        self.simulate_curl(*AFTER)
        result = self.run_shell(WRITE)
        self.assertFailed(result, 12)
        self.assertIn('pode ter sido aplicada', result.err)

    def test_timeout_without_evidence_is_uncertain(self):
        self.simulate_curl(28)
        self.assertFailed(self.run_shell(WRITE), 12)

    def test_refused_connection_with_real_curl(self):
        project = self.make_project('fechada', self.config(url='https://localhost:1'))
        self.assertFailed(self.run_shell(WRITE, cwd=project), 11)
