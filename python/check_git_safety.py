"""Scan a revision's reachable history for private artifacts and likely secrets.

Standard library only. Findings expose paths and rule names, never matched values.
Heuristics supplement review; they cannot certify the absence of every secret.
"""
import argparse
import ast
from pathlib import PurePosixPath
import re
import subprocess
import sys

BLOCKED_EXTENSIONS = {'.csv', '.tsv', '.parquet', '.feather', '.sqlite', '.sqlite3',
    '.db', '.xlsx', '.xls', '.ipynb', '.twb', '.twbx', '.hyper', '.tde', '.pdf',
    '.pptx', '.docx', '.zip', '.pem', '.key', '.p12', '.pfx'}
PATTERNS = {
    'private key': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'GitHub token': re.compile(r'\b(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}'),
    'AWS access identifier': re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
    'bearer credential': re.compile(r'Bearer\s+[A-Za-z0-9._~+/-]{20,}'),
    'JWT': re.compile(r'\beyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}'),
    'URL credential': re.compile(r'https?://[^\s/:]+:[^\s/@]+@'),
}


def blocked_path(name):
    path = PurePosixPath(name.lower())
    if path.name == '.env.example':
        return False
    return (path.suffix in BLOCKED_EXTENSIONS or path.name == '.env' or
            path.name.startswith('.env.') or any(p in {'csv', 'reports', '.venv'} for p in path.parts))


def content_findings(name, source):
    findings = [rule for rule, pattern in PATTERNS.items() if pattern.search(source)]
    emails = re.findall(r'\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b', source)
    if any(domain.lower() not in {'example.com', 'example.org', 'example.net', 'example.invalid', 'example.test'} for domain in emails):
        findings.append('non-example email requires review')
    if name.endswith('.py'):
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return findings + ['Python source could not be inspected']
        literals = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                literals.extend((target.id, node.value) for target in node.targets if isinstance(target, ast.Name))
            elif isinstance(node, ast.Dict):
                literals.extend((key.value, value) for key, value in zip(node.keys, node.values)
                                if isinstance(key, ast.Constant) and isinstance(key.value, str))
        for key, value in literals:
            if (re.fullmatch(r'(?:api_?key|auth_?key|access_token|password|secret|client_secret|token)', key, re.I)
                    and isinstance(value, ast.Constant) and isinstance(value.value, str)
                    and len(value.value) >= 12
                    and not any(word in value.value.lower() for word in ['example', 'placeholder', 'replace-with', 'dummy'])):
                findings.append('credential-named literal')
    return sorted(set(findings))


def git(*args):
    return subprocess.check_output(['git', *args])


def scan(revision):
    failures = []
    objects = git('rev-list', '--objects', revision).decode().splitlines()
    checked = 0
    for entry in objects:
        if ' ' not in entry:
            continue
        oid, name = entry.split(' ', 1)
        if blocked_path(name):
            failures.append((name, 'private artifact in reachable history'))
        elif git('cat-file', '-t', oid).strip() == b'blob':
            checked += 1
            source = git('cat-file', 'blob', oid).decode('utf-8-sig', errors='replace')
            failures.extend((name, rule) for rule in content_findings(name, source))
    for name, rule in sorted(set(failures)):
        print(f'BLOCKED: {name}: {rule}', file=sys.stderr)
    print(f'History scan: {checked} blobs checked; {len(set(failures))} findings.')
    return bool(failures)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--revision', default='HEAD')
    sys.exit(scan(parser.parse_args().revision))
