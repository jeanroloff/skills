"""Leitura de comentários: recentes e histórico."""
from harness import Case

PATH = '/rest/api/3/issue/D-1/comment'


def comments(*numbers):
    return [{'id': str(n), 'author': {'displayName': 'Pessoa'}, 'created': f'2026-01-{n:02d}T10:00:00.000+0000',
             'body': {'version': 1, 'type': 'doc', 'content': [{'type': 'paragraph', 'content': [
                 {'type': 'text', 'text': f'Comentário {n}'}]}]}} for n in numbers]


class Reading(Case):
    def page(self, numbers, total, start=0, **extra):
        self.respond(200, {'startAt': start, 'maxResults': 100, 'total': total, 'comments': comments(*numbers), **extra})

    def check(self, result, code, numbers, complete, stopped, total):
        self.assertFailed(result, code)
        data = result.json
        self.assertEqual([c['id'] for c in data['comments']], [str(n) for n in numbers])
        self.assertEqual({k: data[k] for k in ('complete', 'stoppedBy', 'count', 'total')},
                         {'complete': complete, 'stoppedBy': stopped, 'count': len(numbers), 'total': total})
        self.assertEqual('Resultado parcial' in result.err, code == 14, result)


class Recent(Reading):
    def test_order_limit_and_count(self):
        self.page((9, 8), 9)
        result = self.run_shell('set -euo pipefail; jira_recent_comments D-1 2')
        self.check(result, 0, (9, 8), False, 'limit', 9)
        self.assertEqual(result.json['comments'], comments(9, 8))
        self.assertEqual(self.requests[0].path, PATH)
        self.assertEqual(self.requests[0].query, {'orderBy': '-created', 'maxResults': '2', 'startAt': '0'})

    def test_default_limit(self):
        self.page((9, 8, 7, 6, 5), 9)
        self.check(self.run_shell('jira_recent_comments D-1'), 0, (9, 8, 7, 6, 5), False, 'limit', 9)
        self.assertEqual(self.requests[0].query['maxResults'], '5')

    def test_fewer_comments_than_the_limit(self):
        self.page((2, 1), 2)
        self.check(self.run_shell('jira_recent_comments D-1 10'), 0, (2, 1), True, 'end', 2)
        self.page((2, 1), 2)
        self.check(self.run_shell('jira_recent_comments D-1 2'), 0, (2, 1), True, 'end', 2)

    def test_issue_without_comments(self):
        self.page((), 0)
        self.check(self.run_shell('set -euo pipefail; jira_recent_comments D-1'), 0, (), True, 'end', 0)

    def test_server_returns_more_than_asked(self):
        self.page((3, 2, 1), 3)
        self.check(self.run_shell('jira_recent_comments D-1 2'), 0, (3, 2), False, 'limit', 3)

    def test_response_without_total_is_an_error(self):
        self.respond(200, {'comments': comments(1)})
        self.assertFailed(self.run_shell('jira_recent_comments D-1'), 13)

    def test_server_page_is_smaller_than_asked(self):
        self.page((9, 8), 9)
        self.check(self.run_shell('jira_recent_comments D-1 4'), 14, (9, 8), False, 'server', 9)


class Original(Reading):
    def test_get_comments_contract_is_unchanged(self):
        self.page((1, 2), 7)
        result = self.run_shell('jira_get_comments D-1')
        self.assertOk(result)
        self.assertEqual(result.json, {'startAt': 0, 'maxResults': 100, 'total': 7, 'comments': comments(1, 2)})
        self.assertEqual((self.requests[0].path, self.requests[0].raw_query), (PATH, ''))
