"""Busca JQL pelo endpoint /rest/api/3/search/jql."""
from harness import Case

PATH = '/rest/api/3/search/jql'
DEFAULT_FIELDS = 'summary,status,issuetype,priority,assignee,labels,updated'


def issues(*numbers):
    return [{'id': str(1000 + n), 'key': f'D-{n}', 'fields': {'summary': f'Título {n}'}} for n in numbers]


class Search(Case):
    def search(self, jql, args='', **kwargs):
        return self.run_shell(f'jira_search "$JQL" {args}', env={'JQL': jql}, **kwargs)

    def test_request_and_original_response(self):
        page = {'issues': issues(1, 2), 'nextPageToken': 'abc', 'isLast': False}
        self.respond(200, page)
        result = self.search('project = D', 2)
        self.assertOk(result)
        self.assertEqual((result.json, result.err), (page, ''))
        request = self.requests[0]
        self.assertEqual((request.method, request.path), ('GET', PATH))
        self.assertEqual(request.query, {'jql': 'project = D', 'fields': DEFAULT_FIELDS, 'maxResults': '2'})

    def test_selected_fields(self):
        for given, sent in (('summary,status', 'summary,status'), ('summary, customfield_10010', 'summary,customfield_10010'),
                            ('*all,-comment', '*all,-comment')):
            self.respond(200, {'issues': [], 'isLast': True})
            self.assertOk(self.search('project = D', f'5 "{given}"'))
            self.assertEqual(self.requests[-1].query['fields'], sent)

    def test_special_characters(self):
        jql = 'project = D AND text ~ "ação \\"citada\\" & 50%+1 #x" AND status = \'Em análise\'\nORDER BY updated'
        self.respond(200, {'issues': []})
        self.assertOk(self.search(jql))
        self.assertEqual(self.requests[0].query['jql'], jql)

    def test_empty_search_is_not_an_error(self):
        for page in ({'issues': []}, {'issues': [], 'isLast': True}, {'issues': [], 'nextPageToken': None}):
            self.respond(200, page)
            result = self.search('project = D')
            self.assertOk(result)
            self.assertEqual(result.json, page)

    def test_response_without_issues_is_an_error(self):
        for page in ({}, {'issues': None}, {'isLast': True, 'total': 0}, {'issues': [], 'nextPageToken': 7}):
            self.respond(200, page)
            result = self.search('project = D')
            self.assertFailed(result, 13)
            self.assertEqual(result.out, '')

    def test_jql_error_has_no_fallback(self):
        self.respond(400, {'errorMessages': ["Field 'statu' does not exist."]})
        result = self.search('statu = x')
        self.assertFailed(result, 40)
        self.assertIn("Field 'statu' does not exist", result.err)
        self.respond(410, {'errorMessages': ['removido']})
        self.assertFailed(self.search('project = D'), 50)
        self.assertEqual([r.path for r in self.requests], [PATH, PATH])

    def test_method_changes_exactly_at_the_threshold(self):
        base = len(f'{self.url}{PATH}?jql=&fields=summary&maxResults=20')
        for extra, method in ((0, 'GET'), (1, 'POST')):
            jql = 'x' * (2000 - base + extra)
            self.respond(200, {'issues': []})
            self.assertOk(self.search(jql, '20 summary'))
            self.assertEqual(self.requests[-1].method, method)
        self.assertEqual(self.requests[-1].raw_query, '')
        self.assertEqual(self.requests[-1].json, {'jql': jql, 'fields': ['summary'], 'maxResults': 20})

    def test_threshold_uses_the_encoded_size(self):
        jql = 'text ~ "' + 'ã' * 400 + '"'  # 408 caracteres, mais de 2400 codificados
        self.respond(200, {'issues': []})
        self.assertOk(self.search(jql))
        self.assertEqual((self.requests[0].method, self.requests[0].json['jql']), ('POST', jql))

    def test_very_long_query(self):
        # Maior que o limite de um argumento de processo no Linux (128 KiB).
        jql = 'key in (' + ','.join(f'D-{n}' for n in range(30000)) + ') AND text ~ "ação \\"x\\""\n'
        self.assertGreater(len(jql), 200000)
        self.respond(200, {'issues': issues(1), 'isLast': True})
        result = self.run_shell('jira_search "$(cat)"$\'\\n\' 5 "summary,status"', stdin=jql.encode())
        self.assertOk(result)
        self.assertEqual(self.requests[0].json, {'jql': jql, 'fields': ['summary', 'status'], 'maxResults': 5})
        self.assertLess(max(len(a) for a in self.curl_args[0]), 2000)

    def test_long_query_is_retried_as_a_read(self):
        self.respond(429, {}, {'Retry-After': '1'})
        self.respond(200, {'issues': []})
        self.assertOk(self.search('x' * 3000))
        self.assertEqual([r.method for r in self.requests], ['POST', 'POST'])

    def test_page_cut_by_the_server(self):
        more = ({'nextPageToken': 'abc'}, {'isLast': False}, {'nextPageToken': 'abc', 'isLast': False})
        for extra in (*more, {'isLast': True, 'warnings': [{'type': 'LIMIT', 'message': 'x'}]}):
            page = {'issues': issues(1), **extra}
            self.respond(200, page)
            result = self.search('project = D', 5)
            self.assertFailed(result, 14)
            self.assertEqual(result.json, page)
            self.assertIn('Resultado parcial', result.err)

    def test_invalid_arguments_send_nothing(self):
        for args in ('0', '-1', '1.5', '08', '1000000', '5 "a b"', '5 ",a"', '5 "a,,b"', '5 "a,"', '5 "a&b=c"'):
            result = self.search('project = D', args)
            self.assertFailed(result, 10)
            self.assertEqual(result.out, '')
        self.assertEqual(self.curl_args, [])


class SearchAll(Case):
    def search(self, args='', jql='project = D', setup='', **kwargs):
        return self.run_shell(f'{setup}\njira_search_all "$JQL" {args}', env={'JQL': jql}, **kwargs)

    def pages(self, *pages):
        for numbers, extra in pages:
            self.respond(200, {'issues': issues(*numbers), **extra})

    def check(self, result, code, numbers, complete, stopped, **extra):
        self.assertFailed(result, code)
        data = result.json
        self.assertEqual([i['key'] for i in data['issues']], [f'D-{n}' for n in numbers])
        expected = {'complete': complete, 'stoppedBy': stopped, 'count': len(numbers), **extra}
        self.assertEqual({k: data[k] for k in expected}, expected)
        self.assertNotIn('total', data)
        self.assertEqual('Resultado parcial' in result.err, code == 14, result)

    def test_pages_are_joined(self):
        self.pages(((1, 2), {'nextPageToken': 'a+b/c=='}), ((3, 4), {'nextPageToken': 'd', 'isLast': False}),
                   ((5,), {'isLast': True}))
        result = self.search('10 "summary" 2', setup='set -euo pipefail')
        self.check(result, 0, (1, 2, 3, 4, 5), True, 'end', pages=3, limit=10)
        self.assertEqual(result.json['issues'], issues(1, 2, 3, 4, 5))
        self.assertEqual(result.err, '')
        common = {'jql': 'project = D', 'fields': 'summary', 'maxResults': '2'}
        self.assertEqual([r.query for r in self.requests],
                         [common, {**common, 'nextPageToken': 'a+b/c=='}, {**common, 'nextPageToken': 'd'}])

    def test_defaults(self):
        self.pages(((), {}))
        self.check(self.search(), 0, (), True, 'end', pages=1, limit=1000)
        self.assertEqual(self.requests[0].query,
                         {'jql': 'project = D', 'fields': DEFAULT_FIELDS, 'maxResults': '100'})

    def test_limit_in_the_middle_of_a_page(self):
        self.pages(((1, 2), {'nextPageToken': 'a'}), ((3, 4), {'isLast': True}))
        self.check(self.search('3 summary 2'), 0, (1, 2, 3), False, 'limit', pages=2)
        self.assertEqual([r.query['maxResults'] for r in self.requests], ['2', '2'])

    def test_limit_at_the_end_of_a_page(self):
        self.pages(((1, 2), {'nextPageToken': 'a'}))
        self.check(self.search('2'), 0, (1, 2), False, 'limit', pages=1)
        self.assertEqual(self.requests[0].query['maxResults'], '2')
        # Exatamente o limite, sem mais nada no servidor, é um conjunto completo.
        self.pages(((1, 2), {'isLast': True}))
        self.check(self.search('2'), 0, (1, 2), True, 'end')

    def test_default_limit_is_a_partial_result(self):
        self.respond(200, {'issues': issues(*range(1000)), 'nextPageToken': 'a'})
        self.check(self.search(), 14, tuple(range(1000)), False, 'limit')

    def test_repeated_token_stops(self):
        self.pages(((1,), {'nextPageToken': 'a'}), ((2,), {'nextPageToken': 'a'}))
        self.check(self.search(), 14, (1, 2), False, 'server', pages=2)
        self.requests.clear()
        self.pages(((1,), {'nextPageToken': 'a'}), ((2,), {'nextPageToken': 'b'}), ((3,), {'nextPageToken': 'a'}))
        self.check(self.search(), 14, (1, 2, 3), False, 'server', pages=3)

    def test_empty_page_with_a_new_token(self):
        self.pages(((1,), {'nextPageToken': 'a'}), ((), {'nextPageToken': 'b'}), ((2,), {}))
        self.check(self.search(), 0, (1, 2), True, 'end', pages=3)

    def test_pages_without_progress_stop(self):
        self.pages(((1,), {'nextPageToken': 'a'}), ((), {'nextPageToken': 'b'}), ((1,), {'nextPageToken': 'c'}),
                   ((), {'nextPageToken': 'd'}))
        self.check(self.search(), 14, (1,), False, 'server', pages=4)

    def test_more_results_without_a_token(self):
        self.pages(((1,), {'isLast': False}))
        self.check(self.search(), 14, (1,), False, 'server')

    def test_duplicates_are_removed(self):
        self.pages(((1, 2, 2), {'nextPageToken': 'a'}), ((2, 3), {}))
        self.check(self.search('3'), 0, (1, 2, 3), True, 'end')

    def test_server_warnings(self):
        warning = {'type': 'CLAUSE_LIMIT_EXCEEDED', 'message': 'truncado'}
        self.pages(((1,), {'nextPageToken': 'a', 'warnings': [warning]}), ((2,), {'warnings': [warning]}))
        result = self.search()
        self.check(result, 14, (1, 2), False, 'server', warnings=[warning])
        self.pages(((), {'warnings': [warning]}))
        self.check(self.search(), 14, (), False, 'server', warnings=[warning])
        # Texto de issue parecido com um aviso não muda o resultado.
        self.respond(200, {'issues': [{'id': '1', 'key': 'D-1', 'fields': {'summary': '\n{"warnings":[1]}'}}]})
        self.check(self.search(), 0, (1,), True, 'end')

    def test_failure_in_the_middle(self):
        failures = (((500, {}), 100), ((400, {}), 40), ((200, '{"x":1}'), 13), ((200, {'issues': [1]}), 13))
        for reply, code in failures:
            self.pages(((1, 2), {'nextPageToken': 'a'}))
            self.respond(*reply)
            result = self.search()
            self.assertFailed(result, code)
            self.assertEqual(result.out, '')
        self.pages(((1, 2), {'nextPageToken': 'a'}))
        self.respond(drop=True)
        result = self.search()
        self.assertFailed(result, 11)
        self.assertEqual(result.out, '')
        self.assertIn('depois de 1 página', result.err)
        self.respond(401, {})
        self.assertNotIn('página', self.search().err)

    def test_rate_limit_in_the_middle_is_retried(self):
        self.pages(((1,), {'nextPageToken': 'a'}))
        self.respond(429, {}, {'Retry-After': '1'})
        self.pages(((2,), {}))
        self.check(self.search(), 0, (1, 2), True, 'end')

    def test_long_query_pages_by_post(self):
        jql = 'text ~ "' + 'ã' * 600 + '"'
        self.pages(((1,), {'nextPageToken': 'a'}), ((2,), {}))
        self.check(self.search(jql=jql), 0, (1, 2), True, 'end')
        self.assertEqual([r.method for r in self.requests], ['POST', 'POST'])
        self.assertNotIn('nextPageToken', self.requests[0].json)
        self.assertEqual(self.requests[1].json['nextPageToken'], 'a')
        self.assertEqual(self.requests[1].json['jql'], jql)

    def test_volume(self):
        # Cerca de 6 MB, bem acima do limite de argumentos de processo do macOS (1 MB).
        total, size = 2000, 200
        for start in range(0, total, size):
            page = [{'id': str(n), 'key': f'D-{n}', 'fields': {'description': 'ação "x"\n' * 300}}
                    for n in range(start, start + size)]
            self.respond(200, {'issues': page, **({'nextPageToken': f't{start}'} if start + size < total else {})})
        result = self.search(f'{total} description {size}')
        self.assertGreater(len(result.out.encode()), 5_000_000)
        self.check(result, 0, tuple(range(total)), True, 'end', pages=10)
        self.assertEqual(result.json['issues'][-1]['fields']['description'], 'ação "x"\n' * 300)

    def test_invalid_arguments_send_nothing(self):
        for args in ('0', 'x', '5 "a b"', '5 a 0', '5 a x'):
            self.assertFailed(self.search(args), 10)
        self.assertFailed(self.run_shell('jira_search_all " "'), 10)
        self.assertEqual(self.curl_args, [])
