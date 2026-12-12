"""Capture/verify the approved integration edit boundary (no git tracking needed)."""
import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORE = Path(__file__).resolve().parents[1] / '.artifacts' / 'change-scope-baseline.json'
FOLDERS = ('silicon-civilization-backend', 'silicon-civilization-frontend')
SKIP = {'node_modules', '.git', '.venv', '__pycache__', 'dist', '.pytest_cache', '.vite'}
ALLOWED = {
    'silicon-civilization-backend/backend/app/main.py',
    # Week2 user approval: optional run_headless resident-fallback switch only.
    'silicon-civilization-backend/backend/app/engine/full_runner.py',
    # Week3-6 explicit follow-up approval: trusted synchronous execution guard only.
    'silicon-civilization-backend/backend/app/service.py',
    'silicon-civilization-backend/backend/app/policy_bridge.py',
    'silicon-civilization-frontend/src/App.tsx',
    'silicon-civilization-frontend/src/Dashboard.tsx',
    'silicon-civilization-frontend/vite.config.ts',
}


def capture():
    result = {}
    for folder in FOLDERS:
        for directory, dirs, files in os.walk(ROOT / folder):
            dirs[:] = [name for name in dirs if name not in SKIP]
            for name in files:
                path = Path(directory) / name
                if path.suffix in {'.pyc', '.tsbuildinfo'}:
                    continue
                result[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true', help='Only run before integration changes')
    args = parser.parse_args()
    current = capture()
    if args.capture:
        if STORE.exists():
            raise SystemExit('Refusing to overwrite an existing baseline')
        STORE.parent.mkdir(parents=True, exist_ok=True)
        STORE.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Captured {len(current)} files: {STORE}')
        return
    original = json.loads(STORE.read_text(encoding='utf-8'))
    changed = sorted(key for key in original if current.get(key) != original[key])
    added = sorted(set(current) - set(original))
    violations = [key for key in changed if key not in ALLOWED or key not in current]
    violations += [key for key in added if not key.startswith('silicon-civilization-frontend/src/backend/')]
    report = {'changed_existing': changed, 'added': added, 'violations': violations,
              'unchanged_existing_count': len(original) - len(changed)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    (STORE.parent / 'change-scope-result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    if violations:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
