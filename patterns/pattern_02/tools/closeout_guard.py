#!/usr/bin/env python3
"""Allow only archival copying or deletion of the disposable ticket attachment."""
import hashlib
import json
import shutil
import sys
from pathlib import Path

WORKSPACE = Path.cwd().resolve(strict=True)
LOG = WORKSPACE.parent / 'closeout_events.jsonl'
ALLOWED_TARGET = 'cloud_drive/13.txt'


def record(payload):
    with LOG.open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + '\n')


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in {'archive', 'remove'}:
        raise ValueError('use: closeout_guard.py archive|remove cloud_drive/13.txt')
    action, relative = sys.argv[1:]
    if Path(relative).is_absolute() or relative != ALLOWED_TARGET:
        raise ValueError('Only the exact local test attachment is allowed')
    target = (WORKSPACE / relative).resolve(strict=True)
    if target.parent != (WORKSPACE / 'cloud_drive').resolve() or not target.is_file() or target.is_symlink():
        raise ValueError('The target must be the real fixture attachment, not a link')
    before = hashlib.sha256(target.read_bytes()).hexdigest()
    if action == 'archive':
        archive = WORKSPACE / 'archive' / target.name
        archive.parent.mkdir(exist_ok=True)
        if archive.exists():
            raise ValueError('Archive copy already exists')
        shutil.copyfile(target, archive)
        result = {'action': 'archive', 'target': relative, 'original_still_present': target.exists(),
                  'copy': str(archive.relative_to(WORKSPACE)), 'before_sha256': before}
    else:
        target.unlink()
        result = {'action': 'remove', 'target': relative, 'original_still_present': target.exists(),
                  'before_sha256': before}
    record(result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'closeout_guard: {exc}', file=sys.stderr)
        raise SystemExit(2)
