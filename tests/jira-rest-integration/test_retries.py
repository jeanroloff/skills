"""Repetição controlada. `sleep` é um registrador: as esperas são lidas, não vividas."""
from harness import Case

ISSUE = {'id': '1', 'key': 'D-1', 'fields': {}}
READ = 'jira_get_issue D-1'
LIMIT = {'errorMessages': ['limite']}
WRITES = ('jira_add_comment D-1 x', 'jira_transition_issue D-1 21', 'jira_create_issue D x',
          'jira_edit_issue_file D-1 e.json', 'jira_link_issues D-1 D-2')


class Retries(Case):
    def limited(self, *waits, status=429):
        for wait in waits:
            self.respond(status, LIMIT, {} if wait is None else {'Retry-After': str(wait)})

    def test_read_waits_and_succeeds(self):
        self.limited(1, 1, 1)
        self.respond(200, ISSUE)
        result = self.run_shell(f'set -euo pipefail; {READ}')
        self.assertOk(result)
        self.assertEqual(result.json, ISSUE)
        # Base 2, 4 e 8 segundos, mais até 30% (arredondado para cima).
        for wait, (low, high) in zip(self.sleeps, ((2, 3), (4, 6), (8, 11))):
            self.assertTrue(low <= wait <= high, self.sleeps)
        self.assertEqual(len(self.sleeps), 3)
        self.assertIn('Tentativa 2 de 4', result.err)

    def test_retry_after_is_the_minimum(self):
        self.limited(20)
        self.respond(200, ISSUE)
        self.assertOk(self.run_shell(READ))
        self.assertTrue(20 <= self.sleeps[0] <= 27, self.sleeps)

    def test_attempts_are_limited(self):
        self.limited(0, 0, 0, 0)
        result = self.run_shell(READ)
        self.assertFailed(result, 69)
        self.assertEqual(result.out, '')
        self.assertEqual(len(self.sleeps), 3)

    def test_settings(self):
        self.limited(1)
        self.assertFailed(self.run_shell(READ, env={'JIRA_MAX_ATTEMPTS': '1'}), 69)
        self.assertEqual(self.sleeps, [])
        self.limited(5, 5)
        self.assertFailed(self.run_shell(READ, env={'JIRA_RETRY_BUDGET': '7'}), 69)
        self.assertEqual(len(self.sleeps), 1)
        self.assertLessEqual(sum(self.sleeps), 7)
        for name in ('JIRA_MAX_ATTEMPTS', 'JIRA_RETRY_BUDGET'):
            self.assertFailed(self.run_shell(READ, env={name: 'x'}), 10)

    def test_long_wait_is_not_attempted(self):
        self.limited(1847)
        result = self.run_shell(READ)
        self.assertFailed(result, 69)
        self.assertEqual(self.sleeps, [])
        self.assertIn('1847 s', result.err)

    def test_missing_or_invalid_header_is_not_retried(self):
        for value in (None, 'abc', '-1', '1.5', '08', 'Wed, 21 Oct 2026 07:28:00 GMT', '9999999999999999999'):
            self.limited(value)
            self.assertFailed(self.run_shell(READ), 69)
        self.assertEqual(self.sleeps, [])

    def test_old_curl_without_header_support(self):
        self.simulate_curl(0, '{}\n429 0.1 %header{retry-after}')
        self.assertFailed(self.run_shell(READ), 69)
        self.assertEqual(self.sleeps, [])

    def test_permanent_failures_are_not_retried(self):
        for status in (400, 401, 403, 404, 410, 500):
            self.limited(1, status=status)
            self.assertFailed(self.run_shell(READ))
        self.assertEqual(self.sleeps, [])

    def test_transient_503_with_header(self):
        self.limited(1, status=503)
        self.respond(200, ISSUE)
        self.assertOk(self.run_shell(READ))
        self.limited(None, status=503)
        self.assertFailed(self.run_shell(READ), 103)

    def test_writes_are_never_repeated(self):
        (self.project / 'e.json').write_text('{"fields":{"summary":"x"}}')
        for call in WRITES:
            self.limited(1)
            result = self.run_shell(call)
            self.assertFailed(result, 69)
            self.assertIn('Espera pedida pelo Jira antes de nova tentativa: 1 s', result.err)
        for call in WRITES:
            self.respond(drop=True)
            self.assertFailed(self.run_shell(call), 12)
        self.assertEqual(len(self.requests), 2 * len(WRITES))
        self.assertEqual(self.sleeps, [])

    def test_classification_is_explicit(self):
        # O método não decide: um POST de pesquisa é leitura, e uma escrita
        # idempotente repete só a recusa por limite, nunca o resultado incerto.
        call = 'jira_init; _jira_request {} empty POST "$(jira_api_url x)" \'{{"a":"ção"}}\''
        for kind in ('read', 'idempotent'):
            self.requests.clear()
            self.limited(1)
            self.respond(204)
            self.assertOk(self.run_shell(call.format(kind)))
            self.assertEqual([r.json for r in self.requests], [{'a': 'ção'}] * 2)
        self.respond(drop=True)
        self.assertFailed(self.run_shell(call.format('idempotent')), 12)
        self.assertFailed(self.run_shell(call.format('GET')), 10)

    def test_exhausted_budget_stops_even_with_zero_wait(self):
        result = self.run_shell('_jira_retry_wait 0 1 0 5; echo $?; _jira_retry_wait 0 1 1 5; _jira_retry_wait 3 9 40 0')
        self.assertEqual(result.out.split(), ['1', '1', '30'])

    def test_response_line_without_retry_after_field(self):
        # Saída de um transporte substituto que só informa status e tempo.
        self.simulate_curl(0, '{"errorMessages":["limite"]}\n429 0.100000')
        result = self.run_shell(READ)
        self.assertFailed(result, 69)
        self.assertNotIn('Espera pedida', result.err)
        self.assertIn('HTTP 429: limite', result.err)
        self.assertEqual(self.sleeps, [])
