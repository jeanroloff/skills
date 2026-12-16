#!/usr/bin/env python3
"""Executa a suíte offline do helper Jira em Bash e Zsh.

    python3 tests/jira-rest-integration/run.py [-k TEXTO] [--shell bash|zsh] [-j N] [-v]
"""
import argparse
import concurrent.futures
import importlib
import os
from pathlib import Path
import sys
import time
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import harness  # noqa: E402


def collect(shells, pattern):
    loader = unittest.TestLoader()
    for path in sorted(Path(__file__).parent.glob('test_*.py')):
        module = importlib.import_module(path.stem)
        for name, base in sorted(vars(module).items()):
            if not (isinstance(base, type) and issubclass(base, unittest.TestCase)
                    and base.__module__ == module.__name__):
                continue
            # Classes que não herdam de Case não dependem de shell e rodam uma vez.
            for shell in shells if issubclass(base, harness.Case) else [None]:
                variant = type(name, (base,), {'shell': shell}) if shell else base
                for test in loader.loadTestsFromTestCase(variant):
                    label = f'{path.stem}.{name}.{test._testMethodName}'
                    if pattern in label:
                        yield shell or 'geral', label, test


def execute(item):
    shell, label, test = item
    result = unittest.TestResult()
    test.run(result)
    problems = [text for _, text in result.failures + result.errors]
    return shell, label, problems, [reason for _, reason in result.skipped]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-k', default='', metavar='TEXTO', help='filtra pelo nome')
    parser.add_argument('--shell', choices=sorted(harness.SHELLS))
    parser.add_argument('-j', type=int, default=min(8, os.cpu_count() or 2), metavar='N')
    parser.add_argument('-v', action='store_true', help='lista todos os casos')
    options = parser.parse_args()

    start = time.time()
    harness.LAB = harness.Lab()
    totals = {}
    try:
        items = list(collect([options.shell] if options.shell else list(harness.SHELLS), options.k))
        with concurrent.futures.ThreadPoolExecutor(options.j) as pool:
            for shell, label, problems, skipped in pool.map(execute, items):
                count = totals.setdefault(shell, {'ok': 0, 'falha': 0, 'ignorado': 0})
                state = 'falha' if problems else 'ignorado' if skipped else 'ok'
                count[state] += 1
                if options.v or state != 'ok':
                    print(f'{state.upper():8} [{shell}] {label}', *skipped)
                for text in problems:
                    print('    ' + text.replace('\n', '\n    '))
    finally:
        harness.LAB.close()
    for shell, count in totals.items():
        print(f'{shell}: {count["ok"]} ok, {count["falha"]} falhas, {count["ignorado"]} ignorados')
    print(f'Tempo: {time.time() - start:.1f}s')
    return 0 if items and not any(c['falha'] for c in totals.values()) else 1


if __name__ == '__main__':
    sys.exit(main())
