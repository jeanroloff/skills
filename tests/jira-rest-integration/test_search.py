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
