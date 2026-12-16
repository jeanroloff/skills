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
        self.page((9, 8, 7), 9)
        self.page((6, 5, 4), 9, start=3)
        self.check(self.run_shell('jira_recent_comments D-1 4'), 0, (9, 8, 7, 6), False, 'limit', 9)
        self.assertEqual([r.query['startAt'] for r in self.requests], ['0', '3'])

    def test_comment_added_between_pages(self):
        # A nova entrada empurra a lista: o item 8 se repete e o novo fica de fora.
        self.page((9, 8), 3)
        self.page((8, 7), 4, start=2)
        self.check(self.run_shell('jira_recent_comments D-1 10'), 14, (9, 8, 7), False, 'server', 4)


class History(Reading):
    def test_every_page_in_chronological_order(self):
        self.page((1, 2), 5)
        self.page((3, 4), 5, start=2)
        self.page((5,), 5, start=4)
        result = self.run_shell('set -euo pipefail; jira_comments_all D-1 100 2')
        self.check(result, 0, (1, 2, 3, 4, 5), True, 'end', 5)
        self.assertEqual((result.json['pages'], result.json['limit'], result.err), (3, 100, ''))
        self.assertEqual([r.query for r in self.requests],
                         [{'orderBy': 'created', 'maxResults': '2', 'startAt': s} for s in ('0', '2', '4')])

    def test_page_size_imposed_by_the_server(self):
        self.page((1, 2, 3), 5, maxResults=3)
        self.page((4, 5), 5, start=3, maxResults=3)
        self.check(self.run_shell('jira_comments_all D-1'), 0, (1, 2, 3, 4, 5), True, 'end', 5)
        self.assertEqual([(r.query['startAt'], r.query['maxResults']) for r in self.requests],
                         [('0', '100'), ('3', '100')])

    def test_limit_is_a_cut_not_the_history(self):
        self.page((1, 2), 5)
        self.page((3, 4), 5, start=2)
        self.check(self.run_shell('jira_comments_all D-1 3 2'), 0, (1, 2, 3), False, 'limit', 5)
        self.page((1, 2, 3), 3)
        self.check(self.run_shell('jira_comments_all D-1 3'), 0, (1, 2, 3), True, 'end', 3)

    def test_unexpected_empty_page(self):
        self.page((1, 2), 5)
        self.page((), 5, start=2)
        self.check(self.run_shell('jira_comments_all D-1'), 14, (1, 2), False, 'server', 5)
        self.page((), 5)
        self.check(self.run_shell('jira_comments_all D-1'), 14, (), False, 'server', 5)

    def test_duplicates_by_id(self):
        self.page((1, 2, 2), 4)
        self.page((2, 3, 4), 4, start=3)
        self.check(self.run_shell('jira_comments_all D-1'), 0, (1, 2, 3, 4), True, 'end', 4)

    def test_server_that_ignores_the_offset(self):
        self.page((1, 2), 50)
        self.page((1, 2), 50)
        self.check(self.run_shell('jira_comments_all D-1'), 14, (1, 2), False, 'server', 50)

    def test_list_that_changes_during_the_reading(self):
        # Um comentário novo entra no fim e é lido normalmente.
        self.page((1, 2), 3)
        self.page((3, 4), 4, start=2)
        self.check(self.run_shell('jira_comments_all D-1'), 0, (1, 2, 3, 4), True, 'end', 4)
        # A exclusão do 1 puxa a lista, e o 3 é pulado sem deixar sinal na contagem.
        self.page((1, 2), 5)
        self.page((4, 5), 4, start=2)
        self.check(self.run_shell('jira_comments_all D-1'), 14, (1, 2, 4, 5), False, 'server', 4)

    def test_failure_in_the_middle(self):
        for reply, code in (((500, {}), 100), ((200, {'comments': [], 'total': None}), 13), ((200, ''), 13)):
            self.page((1, 2), 5)
            self.respond(*reply)
            result = self.run_shell('jira_comments_all D-1')
            self.assertFailed(result, code)
            self.assertEqual(result.out, '')
            self.assertIn('depois de 1 página', result.err)

    def test_volume(self):
        body = {'version': 1, 'type': 'doc', 'content': [{'type': 'paragraph', 'content': [
            {'type': 'text', 'text': 'ação "x" ' * 200}]}]}
        for start in range(0, 1000, 100):
            self.respond(200, {'total': 1000, 'comments': [{'id': str(n), 'body': body}
                                                           for n in range(start, start + 100)]})
        result = self.run_shell('jira_comments_all D-1')
        self.assertGreater(len(result.out.encode()), 2_000_000)
        self.check(result, 0, tuple(range(1000)), True, 'end', 1000)


class Original(Reading):
    def test_get_comments_contract_is_unchanged(self):
        self.page((1, 2), 7)
        result = self.run_shell('jira_get_comments D-1')
        self.assertOk(result)
        self.assertEqual(result.json, {'startAt': 0, 'maxResults': 100, 'total': 7, 'comments': comments(1, 2)})
        self.assertEqual((self.requests[0].path, self.requests[0].raw_query), (PATH, ''))
