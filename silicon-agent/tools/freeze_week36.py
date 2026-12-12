"""Freeze the actual local environment/scope evidence, not a clean-install certificate."""
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
import sys

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = ROOT / '.artifacts' / 'week03_06'


def main():
    before = json.loads((ARTIFACTS / 'environment-before.json').read_text(encoding='utf-8'))
    after = {d.metadata['Name']: d.version for d in metadata.distributions()}
    changed = {name: {'before': version, 'after': after.get(name)}
               for name, version in before.items() if after.get(name) != version}
    added = {name: version for name, version in after.items() if name not in before}
    report = dict(python=sys.version, executable=sys.executable, platform=platform.platform(),
                  packages=after, baseline_changes=changed, added_packages=added,
                  baseline_unchanged=not changed, clean_install_verified=False,
                  python311_executed=False)
    (ARTIFACTS / 'environment-after.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    lock = ['# Exact locally validated environment; Python 3.13.16 / Windows.',
            '# Not a Python 3.11 or clean-install certificate. No model call.',
            '# Install this snapshot, then install the local project with --no-deps.',
            '# Provider/model names and credentials are NOT dependency configuration.']
    lock += [f'{name}=={version}' for name, version in sorted(after.items(), key=lambda x: x[0].lower())
             if name != 'silicon-civilization-agent-scaffold']
    (ROOT / 'requirements-week03-06.lock.txt').write_text('\n'.join(lock) + '\n', encoding='utf-8')

    baseline = json.loads((ARTIFACTS / 'protected-baseline.json').read_text(encoding='utf-8'))
    differences = {}
    for relative, digest in baseline.items():
        path = ROOT.parent / relative
        actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        if actual != digest:
            differences[relative] = {'baseline': digest, 'current': actual}
    # Explicit user-approved exceptions only; preserve the original baseline.
    permitted = {'silicon-civilization-backend/backend/app/engine/full_runner.py',
                 'silicon-civilization-backend/backend/app/service.py',
                 'silicon-civilization-backend/backend/app/policy_bridge.py'}
    unauthorized = [name for name in differences if name not in permitted]
    manifest = {}
    for folder in ('src', 'tests', 'configs', 'docs', 'acceptance', 'tools'):
        for path in (ROOT / folder).rglob('*'):
            # Do not traverse/hash the pre-existing vendored Node toolchain or bytecode.
            relative = path.relative_to(ROOT)
            if (not path.is_file() or any(part in ('node-tooling', '__pycache__', 'node_modules')
                                         for part in relative.parts)):
                continue
            if path.suffix in ('.py', '.toml', '.md', '.json'):
                manifest[relative.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    for filename in ('pyproject.toml', 'README.md', 'requirements-week03-06.lock.txt'):
        path = ROOT / filename
        manifest[filename] = hashlib.sha256(path.read_bytes()).hexdigest()
    scope = dict(protected_files=len(baseline), differences=differences,
                 permitted_backend_exceptions=sorted(permitted), unauthorized_changes=unauthorized,
                 passed=not unauthorized, agent_manifest=manifest)
    (ARTIFACTS / 'scope-freeze.json').write_text(json.dumps(scope, indent=2), encoding='utf-8')
    print(json.dumps(dict(baseline_packages_unchanged=not changed, added=len(added),
                         protected_files=len(baseline), unauthorized_changes=unauthorized)))
    if changed or unauthorized:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
