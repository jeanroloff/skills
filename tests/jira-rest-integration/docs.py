"""Leitura da documentação da skill e Jira fictício em que os exemplos dela são executados."""
import json
import re
import shutil
import subprocess

import harness
from test_comment_recovery import comment
from test_create_flow import ME, Site

REFERENCES = harness.SKILL / 'references'
GUIDE = harness.SKILL / 'SKILL.md'
README = harness.SKILL / 'README.md'
REPO_README = harness.REPO / 'README.md'
AGENT = harness.SKILL / 'agents' / 'openai.yaml'
GUIDES = [GUIDE, *sorted(REFERENCES.glob('*.md'))]
# Endereço usado nos exemplos. Na execução, dá lugar ao do simulador.
SITE = 'https://empresa.atlassian.net'


class Fence:
    """Bloco de código de um guia."""

    def __init__(self, path, line, language, text):
        self.path, self.line, self.language, self.text = path, line, language, text

    def __repr__(self):
        return f'{self.path.name}:{self.line}'


def fences(path, language=None):
    found, start, lines = [], None, []
    for number, line in enumerate(path.read_text(encoding='utf-8').split('\n'), 1):
        if start is None and line.startswith('```'):
            start, name, lines = number, line[3:].strip(), []
        elif start is not None and line == '```':
            found.append(Fence(path, start, name, '\n'.join(lines) + '\n'))
            start = None
        elif start is not None:
            lines.append(line)
    assert start is None, f'bloco sem fim em {path.name}:{start}'
    return [f for f in found if language in (None, f.language)]


def yaml(text):
    """YAML como dados, ou None se não houver Ruby, que o macOS traz com um leitor de YAML."""
    ruby = shutil.which('ruby')
    if not ruby:
        return None
    done = subprocess.run([ruby, '-ryaml', '-rjson', '-e', 'puts JSON.dump(YAML.safe_load(STDIN.read))'],
                          input=text.encode(), capture_output=True)
    assert done.returncode == 0, done.stderr.decode()
    return json.loads(done.stdout)


def functions():
    """Corpo de cada função do helper."""
    source = harness.HELPER.read_text(encoding='utf-8')
    return dict(re.findall(r'(?ms)^(_?jira_\w+)\(\) \{\n(.*?)^\}$', source))


def writers():
    """Funções públicas que, direta ou indiretamente, enviam uma requisição de escrita."""
    bodies = {name: re.sub(r'(?m)^\s*#.*$', '', body) for name, body in functions().items()}
    found = {name for name, body in bodies.items() if re.search(r'_jira_request (write|idempotent)\b', body)}
    while True:
        more = {name for name, body in bodies.items() if found & set(re.findall(r'_?jira_\w+', body))} - found
        if not more:
            return {name for name in found if not name.startswith('_')}
        found |= more


def cited(text):
    """Funções do helper citadas em um texto. Um prefixo como jira_* não conta."""
    return set(re.findall(r'(?<![\w/.-])_?jira_[a-z_]*[a-z](?![\w*])', text))


def status(number, name, category):
    return {'id': str(number), 'name': name, 'statusCategory': {'key': category}}


TODO, DOING = status(10000, 'To Do', 'new'), status(10001, 'In Progress', 'indeterminate')
REVIEW, DONE = status(10002, 'Code Review', 'indeterminate'), status(10003, 'Done', 'done')
FLOW = {'10000': [(21, 'Start Progress', DOING)], '10001': [(31, 'Send to review', REVIEW), (41, 'Finish', DONE)],
        '10002': [(41, 'Finish', DONE)], '10003': []}


def meta(name, required=False, **extra):
    return {'fieldId': name, 'key': name, 'name': name, 'required': required, 'hasDefaultValue': False,
            'operations': ['set'], 'schema': {'type': 'string'}, **extra}


SCREEN = [meta('summary', True), meta('labels'), meta('customfield_10016', schema={'type': 'number'}),
          meta('customfield_10010', schema={'type': 'option'}, allowedValues=[{'id': '1', 'value': 'Opção'}])]


TYPES = [{'id': '10', 'name': 'Task', 'subtask': False, 'statuses': [TODO, DOING, REVIEW, DONE]},
         {'id': '11', 'name': 'Bug', 'subtask': False, 'statuses': [TODO, DOING, DONE]}]
COLUMNS = [{'name': name, 'statuses': [{'id': s['id']} for s in found]}
           for name, found in (('To Do', [TODO]), ('In Progress', [DOING, REVIEW]), ('Done', [DONE]))]


class Tenant(Site):
    """Projeto PROJ com board 7: PROJ-123 e PROJ-124 no backlog, PROJ-130 e PROJ-456 no board."""

    def __init__(self, case, kind='kanban'):
        super().__init__(case, kind)
        self.flow, self.comments, self.links, self.edits = dict(FLOW), {}, [], []
        for key, place in (('PROJ-123', 'backlog'), ('PROJ-124', 'backlog'), ('PROJ-130', 'board'), ('PROJ-456', 'board')):
            self.seed(key, place, {'summary': f'Exemplo {key}', 'issuetype': {'name': 'Task'}}, creator='outra-2')

    def seed(self, key, place, fields, creator=ME):
        self.hour += 1
        self.add(key, place, status=DOING)
        self.issues[key].update(summary=fields['summary'], creator=creator, type=fields['issuetype'].get('name', 'Task'),
                                created=f'2026-03-{self.hour:02d}T10:00:00.000-0300', fields=dict(fields), assignee=None)
        return self.issues[key]

    def born(self, fields, creator=ME, place='backlog'):
        return self.seed(f'PROJ-{900 + len(self.issues)}', place, fields, creator)

    def core(self, item):
        issue = super().core(item)
        person = item['assignee'] and {'accountId': item['assignee'], 'displayName': 'Pessoa Fictícia'}
        issue['fields'].update({k: v for k, v in item['fields'].items() if k not in ('project', 'issuetype', 'assignee')})
        issue['fields'].update(assignee=person, attachment=[], issuelinks=[], subtasks=[])
        return issue

    def answer(self, request):
        path, parts = request.path, request.path.split('/')
        if path == '/rest/agile/1.0/board/7':
            return 200, {'id': 7, 'name': 'Board', 'type': self.kind, 'location': {'projectKey': 'PROJ'}}, False
        if path == '/rest/api/3/search/jql':
            jql = request.query['jql']
            keys = re.findall(r'"([A-Z]+-\d+)"', jql)
            found = [i for i in self.issues.values() if (not keys or i['key'] in keys)
                     and ('currentUser()' not in jql or ME in (i['creator'], i['assignee']))]
            return 200, {'issues': [self.core(i) for i in found[::-1]], 'isLast': True}, False
        if path in ('/rest/api/3/project/PROJ', '/rest/api/3/project/1'):
            return 200, {'id': '1', 'key': 'PROJ', 'name': 'Projeto Exemplo', 'lead': {'displayName': 'Pessoa Fictícia'}}, False
        if path in ('/rest/api/3/project/PROJ/statuses', '/rest/api/3/project/1/statuses'):
            return 200, TYPES, False
        if path == '/rest/agile/1.0/board':
            assert request.query['projectKeyOrId'] == '1'
            board = {'id': 7, 'name': 'Board', 'type': self.kind, 'location': {'projectKey': 'PROJ'}}
            return 200, {'values': [board], 'total': 1, 'isLast': True}, False
        if path == '/rest/agile/1.0/board/7/configuration':
            return 200, {'id': 7, 'columnConfig': {'columns': COLUMNS}}, False
        if path == '/rest/api/3/issueLink':
            self.links.append(request.json)
            return 201, None, False
        if path == '/rest/api/3/field':
            return 200, [{'id': 'summary', 'name': 'Summary'}, {'id': 'customfield_10016', 'name': 'Story point estimate'}], False
        if path.startswith('/rest/api/3/issue/createmeta/PROJ/issuetypes'):
            if parts[-1] == 'issuetypes':
                return 200, {'issueTypes': [{'id': '10', 'name': 'Task'}, {'id': '11', 'name': 'Bug'}], 'total': 2}, False
            return 200, {'fields': SCREEN, 'total': len(SCREEN)}, False
        if path.startswith('/rest/api/3/attachment/content/'):
            return 200, 'conteúdo do anexo', False
        if path.startswith('/rest/api/3/issue/') and parts[5] in self.issues:
            return self.issue(request, self.issues[parts[5]], parts[6:])
        return super().answer(request)

    def issue(self, request, item, rest):
        kind, writing = (rest or [''])[0], request.method != 'GET'
        if kind == 'comment':
            items = self.comments.setdefault(item['key'], [])
            if writing:
                items.append({**comment(len(items) + 1, '', ME), 'body': request.json['body']})
                return 201, items[-1], False
            if rest[1:]:
                found = [c for c in items if c['id'] == rest[1]]
                return (200, found[0], False) if found else (404, {}, False)
            listed = items[::-1] if request.query.get('orderBy') == '-created' else items
            start, size = int(request.query.get('startAt', 0)), int(request.query.get('maxResults', 50))
            return 200, {'comments': listed[start:start + size], 'total': len(items)}, False
        if kind == 'transitions':
            options = self.flow[item['status']['id']]
            if writing:
                chosen = [to for number, _, to in options if str(number) == request.json['transition']['id']]
                if not chosen:
                    return 400, {'errorMessages': ['Transition id is not valid for this issue.']}, False
                item['status'] = chosen[0]
                return 204, None, False
            return 200, {'transitions': [{'id': str(n), 'name': name, 'to': to, 'hasScreen': False, 'fields': {}}
                                         for n, name, to in options]}, False
        if kind == 'editmeta':
            return 200, {'fields': {m['key']: m for m in SCREEN}}, False
        if kind == 'assignee':
            item['assignee'] = request.json['accountId']
            return 204, None, False
        if writing:
            self.edits.append(request.json)
            item['fields'].update(request.json.get('fields', {}))
            for name, changes in request.json.get('update', {}).items():
                item['fields'][name] = item['fields'].get(name, []) + [c['add'] for c in changes]
            return 204, None, False
        return 200, self.core(item), False


# Arquivos que os exemplos dão como já escritos.
NEW_ISSUE = {'fields': {'project': {'key': 'PROJ'}, 'issuetype': {'name': 'Task'}, 'summary': 'Resumo da issue'}}
