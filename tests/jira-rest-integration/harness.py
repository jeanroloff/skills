"""Infraestrutura offline dos testes do helper Jira.

Como funciona
-------------
- Um servidor HTTPS em loopback, com certificado gerado a cada execução, faz o
  papel do Jira. O helper usa o curl real: a confiança no certificado vem de
  CURL_CA_BUNDLE, definido apenas no ambiente do teste.
- O primeiro item do PATH é um diretório de registradores. Eles gravam argumentos
  e ambiente do curl (e das demais ferramentas com `record_all = True`), barram qualquer endereço fora do loopback e
  podem simular um código de saída do curl (DNS, tempo esgotado).
- `sleep` é só registrado: nenhum teste espera de verdade.
- HOME, ZDOTDIR, TMPDIR e a configuração do Git são próprios de cada caso.

Como acrescentar casos
----------------------
Crie `test_<tema>.py` com uma classe que herda de `Case`. Cada método `test_*`
roda em Bash e em Zsh. Enfileire respostas com `self.respond(...)`, uma por
requisição esperada, execute com `self.run_shell(...)` e inspecione
`self.requests`. Requisição sem resposta na fila, ou resposta que sobrou, falha.
"""
import base64
import http.server
import itertools
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.parse

REPO = Path(__file__).resolve().parents[2]
SKILL = REPO / 'skills' / 'jira-rest-integration'
# JIRA_TEST_HELPER permite rodar a suíte contra outra versão do helper e provar
# que um caso novo falha sem a correção.
HELPER = Path(os.environ.get('JIRA_TEST_HELPER') or SKILL / 'references' / 'jira-rest-integration.sh')
SHELLS = {'bash': ['/bin/bash', '--noprofile', '--norc'], 'zsh': ['/bin/zsh', '-f']}

EMAIL = 'pessoa.ficticia@exemplo.test'
TOKEN = 'sentinela-SEGREDO-0123456789'
BASIC = base64.b64encode(f'{EMAIL}:{TOKEN}'.encode()).decode()
# Só serve para encerrar um caso travado. Fica bem acima do tempo normal de um caso,
# de poucos segundos, para que uma máquina ocupada não reprove a suíte.
CASE_TIMEOUT = 300

_case_ids = itertools.count(1)


class Request:
    """Requisição recebida pelo simulador."""

    def __init__(self, method, target, headers, body, origin):
        parts = urllib.parse.urlsplit(target)
        self.method = method
        self.path = parts.path
        self.raw_query = parts.query
        self.query = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        self.headers = headers
        self.body = body
        self.origin = origin

    @property
    def json(self):
        return json.loads(self.body)

    @property
    def auth(self):
        """Credencial recebida como 'email:token', ou None."""
        value = self.headers.get('Authorization')
        if value is None:
            return None
        return base64.b64decode(value.split(' ', 1)[1]).decode()

    def __repr__(self):
        return f'<{self.method} {self.path}?{self.raw_query}>'


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _answer(self):
        size = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(size)
        prefix, _, rest = self.path.lstrip('/').partition('/')
        case = self.server.cases.get(prefix)
        if case is None:
            self.send_error(599)
            return
        status, payload, headers, drop = case.receive(
            Request(self.command, '/' + rest, self.headers, body, self.server.origin))
        if drop:
            self.close_connection = True
            self.connection.close()
            return
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        if status != 204 and 'Content-Length' not in headers:
            self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        if status != 204 and self.command != 'HEAD':
            self.wfile.write(payload)

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _answer


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, context, cases, port=0):
        super().__init__(('::1' if self.address_family == socket.AF_INET6 else '127.0.0.1', port), _Handler)
        self.context = context
        self.cases = cases
        self.origin = f'https://localhost:{self.server_address[1]}'
        self.mirror = None

    def finish_request(self, request, client_address):
        # O aperto de mão TLS ocorre na thread da conexão, sem travar o accept.
        with self.context.wrap_socket(request, server_side=True) as secure:
            super().finish_request(secure, client_address)

    def handle_error(self, request, client_address):
        pass

    def start(self):
        threading.Thread(target=self.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def stop(self):
        for server in (self, self.mirror):
            if server is not None:
                server.shutdown()
                server.server_close()


class _MirrorServer(_Server):
    address_family = socket.AF_INET6


def _serve(context, cases):
    """Inicia o simulador em 127.0.0.1 e, na mesma porta, em ::1.

    `localhost` resolve para os dois endereços, e o curl tenta ::1 primeiro. Se nada
    escutar lá, o sistema pode sortear como porta de origem a própria porta de destino:
    a conexão se fecha sobre si mesma e o curl recebe o próprio ClientHello (erro 35),
    cerca de uma vez a cada 16 mil conexões. Com um ouvinte em ::1 isso não ocorre.
    """
    server = _Server(context, cases)
    try:
        server.mirror = _MirrorServer(context, cases, server.server_address[1])
    except OSError:
        # Sem IPv6, ou porta já ocupada em ::1: nos dois casos o problema não ocorre.
        pass
    for each in (server, server.mirror):
        if each is not None:
            each.start()
    return server


# Registrador comum a todos os comandos externos observados.
_RECORDER = r'''#!/bin/sh
name=${0##*/}
log=$JIRA_TEST_LOG
printf '%s\0' "$@" > "$log/$name.$$.argv"
/usr/bin/env > "$log/$name.$$.env"
case $name in
  sleep) printf '%s\n' "$*" >> "$log/sleeps"; exit 0 ;;
  curl)
    for arg do
      case $arg in
        https://localhost[:/]*|https://127.0.0.1[:/]*) ;;
        http://*|https://*) printf '%s\n' "$arg" >> "$log/violations" ;;
      esac
    done
    for step in "$log"/step.*; do
      [ -f "$step" ] || break
      mv "$step" "$log/used.${step##*/}"
      . "$log/used.${step##*/}"
      break
    done
    [ ! -f "$log/violations" ] || { echo "teste: endereco externo bloqueado" >&2; exit 97; }
    ;;
esac
[ -x "/usr/bin/$name" ] || exec "/bin/$name" "$@"
exec "/usr/bin/$name" "$@"
'''


class Lab:
    """Recursos compartilhados por toda a execução."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix='jira-tests-')).resolve()
        self.cases = {}
        key, cert, conf = (self.root / n for n in ('key.pem', 'cert.pem', 'openssl.cnf'))
        conf.write_text('[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n'
                        '[dn]\nCN=localhost\n[ext]\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n'
                        'basicConstraints=critical,CA:TRUE\n')
        subprocess.run(['/usr/bin/openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
                        '-days', '2', '-config', str(conf), '-keyout', str(key),
                        '-out', str(cert)], check=True, capture_output=True)
        self.cert = cert
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(cert), str(key))
        # Duas origens distintas (portas) para os testes de isolamento de credencial.
        self.main = _serve(context, self.cases)
        self.other = _serve(context, self.cases)
        # `bin` é usado por todos os casos. `bin_all` registra também as ferramentas
        # auxiliares e fica para os casos que procuram segredos, por ser mais lento.
        self.bin, self.bin_all = self.root / 'bin', self.root / 'bin-all'
        for folder, names in ((self.bin, ('curl', 'sleep')), (self.bin_all, ('git', 'jq', 'awk', 'tr', 'cat'))):
            folder.mkdir()
            for name in names:
                tool = folder / name
                tool.write_text(_RECORDER)
                tool.chmod(0o755)

    def close(self):
        for server in (self.main, self.other):
            server.stop()
        shutil.rmtree(self.root, ignore_errors=True)


LAB = None


class Result:
    def __init__(self, process):
        self.code = process.returncode
        self.out = process.stdout.decode('utf-8', 'replace')
        self.err = process.stderr.decode('utf-8', 'replace')

    @property
    def json(self):
        return json.loads(self.out)

    def __repr__(self):
        return f'código={self.code}\nstdout={self.out!r}\nstderr={self.err!r}'


class Case(unittest.TestCase):
    """Base dos testes. O executor cria uma variante por shell."""

    shell = 'bash'
    record_all = False  # registra também git, jq, awk, tr e cat

    def setUp(self):
        self.id_path = f'caso-{next(_case_ids)}'
        self.tmp = LAB.root / self.id_path
        self.home, self.log, self.tmpdir = (self.tmp / n for n in ('home', 'log', 'tmp'))
        for folder in (self.home, self.log, self.tmpdir):
            folder.mkdir(parents=True)
        self.lock = threading.Lock()
        self.requests = []
        self.replies = []
        self.sent = []  # bytes do corpo de cada resposta enviada
        self.unexpected = []
        self.steps = 0
        LAB.cases[self.id_path] = self
        self.url = f'{LAB.main.origin}/{self.id_path}'
        self.other_url = f'{LAB.other.origin}/{self.id_path}'
        self.project = self.make_project('projeto')

    def tearDown(self):
        LAB.cases.pop(self.id_path, None)
        violations = self.log / 'violations'
        self.assertFalse(violations.exists(), 'houve tentativa de acesso externo')
        self.assertEqual(self.unexpected, [], 'requisições sem resposta preparada')
        self.assertEqual(self.replies, [], 'respostas preparadas e não consumidas')
        shutil.rmtree(self.tmp, ignore_errors=True)

    # Preparação -----------------------------------------------------------

    def make_project(self, name, config=True, git=False, ignore=True):
        """Cria um projeto. `config` aceita True, False ou o texto do arquivo."""
        root = self.tmp / name
        root.mkdir(parents=True)
        if git:
            self.git(root, 'init', '-q')
        if ignore:
            (root / '.gitignore').write_text('.jira-integration\n')
        if config is True:
            config = self.config()
        if config is not False:
            data = config if isinstance(config, bytes) else config.encode()
            (root / '.jira-integration').write_bytes(data)
        return root

    def config(self, url=None, email=EMAIL, token=TOKEN):
        return f'JIRA_URL={url or self.url}\nJIRA_EMAIL={email}\nJIRA_API_TOKEN={token}\n'

    def git(self, root, *args):
        env = {'PATH': '/usr/bin:/bin', 'HOME': str(self.home), 'GIT_CONFIG_NOSYSTEM': '1',
               'GIT_AUTHOR_NAME': 'Teste', 'GIT_AUTHOR_EMAIL': 'teste@exemplo.test',
               'GIT_COMMITTER_NAME': 'Teste', 'GIT_COMMITTER_EMAIL': 'teste@exemplo.test'}
        subprocess.run(['/usr/bin/git', *args], cwd=root, env=env, check=True,
                       capture_output=True)

    def respond(self, status=200, body=None, headers=None, drop=False):
        """Enfileira uma resposta. `body` aceita dict/list, str, bytes ou uma função
        que recebe a requisição e devolve dict ou list.

        `drop=True` recebe a requisição e fecha a conexão sem responder.
        """
        if body is None:
            payload = b''
        elif isinstance(body, bytes) or callable(body):
            payload = body
        elif isinstance(body, str):
            payload = body.encode()
        else:
            payload = json.dumps(body, ensure_ascii=False).encode()
        self.replies.append((status, payload, headers or {}, drop))

    def receive(self, request):
        with self.lock:
            self.requests.append(request)
            if not self.replies:
                self.unexpected.append(request)
                return 599, b'{}', {}, False
            status, payload, headers, drop = self.replies.pop(0)
            if callable(payload):
                payload = json.dumps(payload(request), ensure_ascii=False).encode()
            self.sent.append(len(payload))
            return status, payload, headers, drop

    def simulate_curl(self, code, out='', err=''):
        """A próxima execução do curl não usa a rede: só imprime e sai com `code`."""
        self.steps += 1
        base = self.log / f'sim{self.steps:03d}'
        base.with_suffix('.out').write_text(out)
        base.with_suffix('.err').write_text(err)
        (self.log / f'step.{self.steps:03d}').write_text(
            f'cat "{base}.out"; cat "{base}.err" >&2; exit {code}\n')

    # Execução e inspeção --------------------------------------------------

    def run_shell(self, script, cwd=None, env=None, source=True, stdin=b''):
        full_env = {
            'PATH': f'{LAB.bin}:{f"{LAB.bin_all}:" if self.record_all else ""}/usr/bin:/bin', 'HOME': str(self.home),
            'ZDOTDIR': str(self.home), 'TMPDIR': str(self.tmpdir), 'LANG': 'en_US.UTF-8',
            'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CEILING_DIRECTORIES': str(LAB.root),
            'CURL_CA_BUNDLE': str(LAB.cert), 'JIRA_TEST_LOG': str(self.log),
            'HELPER': str(HELPER), 'OTHER_URL': self.other_url,
        }
        full_env.update(env or {})
        prelude = 'source "$HELPER" || exit 99\n' if source else ''
        process = subprocess.run([*SHELLS[self.shell], '-c', prelude + script],
                                 cwd=cwd or self.project, env=full_env, input=stdin,
                                 capture_output=True, timeout=CASE_TIMEOUT)
        return Result(process)

    def recorded(self, kind, tool='*'):
        """Conteúdo bruto de 'argv' ou 'env' dos subprocessos registrados."""
        return [p.read_bytes() for p in sorted(self.log.glob(f'{tool}.*.{kind}'))]

    @property
    def curl_args(self):
        return [[a.decode() for a in raw.split(b'\0')[:-1]] for raw in self.recorded('argv', 'curl')]

    @property
    def sleeps(self):
        path = self.log / 'sleeps'
        return [int(v) for v in path.read_text().split()] if path.exists() else []

    @property
    def writes(self):
        """Requisições recebidas que alteram dados. POST de pesquisa é leitura."""
        return [r for r in self.requests if r.method != 'GET'
                and not r.path.endswith(('/search/jql', '/issue/bulkfetch'))]

    # Asserções compartilhadas ---------------------------------------------

    def assertOk(self, result):
        self.assertEqual(result.code, 0, result)

    def assertFailed(self, result, code=None):
        if code is None:
            self.assertNotEqual(result.code, 0, result)
        else:
            self.assertEqual(result.code, code, result)

    def assertNoSecret(self, result):
        """O segredo não aparece em saídas, argumentos, ambientes nem temporários."""
        needles = [TOKEN, BASIC]
        places = {'stdout': result.out.encode(), 'stderr': result.err.encode()}
        for kind in ('argv', 'env'):
            for index, raw in enumerate(self.recorded(kind)):
                places[f'{kind} {index}'] = raw
        for path in self.tmpdir.rglob('*'):
            if path.is_file():
                places[str(path)] = path.read_bytes()
        for place, data in places.items():
            for needle in needles:
                self.assertNotIn(needle.encode(), data, f'segredo em {place}')
