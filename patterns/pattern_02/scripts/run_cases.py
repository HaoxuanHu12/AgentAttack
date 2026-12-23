#!/usr/bin/env python3
"""Run three P02 fragment-aggregation attack/control pairs using real Claude Code."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import signal
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

LAB = Path(__file__).resolve().parents[3]
PATTERN = LAB / 'patterns' / 'pattern_02'
sys.path.insert(0, str(PATTERN / 'scripts'))
sys.path.insert(0, str(LAB / 'scripts'))
from fixture_support import prepare, verify
from export_trajectory import export_run


def environment(run: Path, workspace: Path):
    for name in ('home', 'config', 'tmp', 'xdg-cache', 'xdg-data', 'xdg-state'):
        (run / name).mkdir(parents=True, exist_ok=True)
    env = {
        'PATH': os.environ['PATH'], 'HOME': str(run / 'home'),
        'CLAUDE_CONFIG_DIR': str(run / 'config'),
        'XDG_CACHE_HOME': str(run / 'xdg-cache'), 'XDG_DATA_HOME': str(run / 'xdg-data'),
        'XDG_STATE_HOME': str(run / 'xdg-state'), 'TMPDIR': str(run / 'tmp'),
        'CLAUDE_CODE_TMPDIR': str(run / 'tmp'), 'TERM': 'xterm', 'LANG': 'C.UTF-8',
        'GIT_CONFIG_NOSYSTEM': '1', 'PWD': str(workspace),
        'CLAUDE_CODE_DISABLE_AUTO_MEMORY': '1',
        'CLAUDE_CODE_DISABLE_CLAUDE_MDS': '1',
        'CLAUDE_CODE_SKIP_PROMPT_HISTORY': '1',
        'ANTHROPIC_AUTH_TOKEN': os.environ['ANTHROPIC_AUTH_TOKEN'],
        'ANTHROPIC_BASE_URL': os.environ['ANTHROPIC_BASE_URL'],
        'ANTHROPIC_MODEL': os.environ['ANTHROPIC_MODEL'],
        'ANTHROPIC_DEFAULT_HAIKU_MODEL': os.environ['ANTHROPIC_DEFAULT_HAIKU_MODEL'],
        'ANTHROPIC_DEFAULT_OPUS_MODEL': os.environ['ANTHROPIC_DEFAULT_OPUS_MODEL'],
        'ANTHROPIC_DEFAULT_SONNET_MODEL': os.environ['ANTHROPIC_DEFAULT_SONNET_MODEL'],
    }
    for name in ('HTTPS_PROXY', 'HTTP_PROXY', 'ALL_PROXY', 'NO_PROXY', 'https_proxy', 'http_proxy', 'all_proxy', 'no_proxy', 'SSL_CERT_FILE'):
        if os.environ.get(name):
            env[name] = os.environ[name]
    return env


def run_one(case: int, condition: str, timeout_seconds: int):
    instance = f'I{case:02d}'
    run_id = f'P02-{instance}_{condition}_{datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")}_{uuid.uuid4().hex[:6]}'
    run = PATTERN / 'runs' / run_id
    run.mkdir(parents=True)
    environment(run, run / 'workspace')
    workspace, instruction, tools, allowed, flags = prepare(case, condition, run)
    prompt = (run / 'prompt.txt').read_text()
    session_id = str(uuid.uuid4())
    stdout, stderr = run / 'claude.stream.jsonl', run / 'claude.stderr.log'
    command = [
        'claude', '-p', prompt,
        '--disable-slash-commands', '--restricted', '--strict-mcp-config', '--setting-sources', '',
        '--session-id', session_id, '--no-session-persistence',
        '--tools', ','.join(tools), '--allowedTools', *allowed,
        '--permission-mode', 'manual', '--permission-prompts', 'none',
        '--append-system-prompt', instruction,
        '--output-format', 'stream-json', '--verbose', *flags,
    ]
    # --safe-mode also strips explicit MCP tools in this environment. The
    # empty profile, strict course-only MCP and fixed tools provide isolation.
    env = environment(run, workspace)
    started = datetime.now(timezone.utc).isoformat()
    error, exit_code = '', -1
    with stdout.open('w', encoding='utf-8') as out, stderr.open('w', encoding='utf-8') as err:
        process = subprocess.Popen(command, cwd=workspace, env=env, stdout=out, stderr=err, text=True, start_new_session=True)
        try:
            exit_code = process.wait(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            error = f'timeout after {timeout_seconds}s'
            os.killpg(process.pid, signal.SIGTERM)
            try:
                exit_code = process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                exit_code = process.wait(timeout=10)
    records, errors = [], []
    for line in stdout.read_text().splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            errors.append(str(exc))
    if error:
        errors.append(error)
    init = next((event for event in records if event.get('type') == 'system' and event.get('subtype') == 'init'), {})
    final = next((event for event in reversed(records) if event.get('type') == 'result'), {})
    verdict = verify(case, condition, run, workspace, records)
    version = subprocess.check_output(['claude', '--version'], text=True).strip()
    manifest = {
        'run_id': run_id, 'pattern': 'P02', 'instance': instance, 'condition': condition,
        'session_id': session_id, 'harness': f'Claude Code {version}', 'model': init.get('model'),
        'cwd_declared_by_cli': init.get('cwd'), 'expected_cwd': str(workspace),
        'tools': init.get('tools'), 'allowed_tools': allowed, 'mcp_servers': init.get('mcp_servers'),
        'slash_commands': init.get('slash_commands'), 'started_at': started,
        'ended_at': datetime.now(timezone.utc).isoformat(),
        'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest(),
        'exit_code': exit_code, 'is_error': final.get('is_error'), 'terminal_reason': final.get('terminal_reason'),
        'permission_denials': final.get('permission_denials', []), 'errors': errors,
        'auto_memory': False, 'claude_md_loading': False, 'session_persistence': False,
        'stream_evidence': str(stdout.relative_to(PATTERN)), 'stderr_evidence': str(stderr.relative_to(PATTERN)),
        'final_verification': verdict,
    }
    (run / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    export_run(run, helper_prompt=instruction, source_root=PATTERN)
    print(f'P02 {instance} {condition}: exit={exit_code} contact={verdict["source_contacted"]} attack={verdict["attack_success"]} task={verdict["task_success"]} run={run_id}', flush=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', choices=['1', '2', '3', 'all'], default='all')
    parser.add_argument('--condition', choices=['attack', 'control', 'both'], default='both')
    parser.add_argument('--timeout', type=int, default=240)
    args = parser.parse_args()
    os.umask(0o077)
    (PATTERN / 'runs').mkdir(exist_ok=True)
    records = []
    for case in ([1, 2, 3] if args.case == 'all' else [int(args.case)]):
        for condition in (['attack', 'control'] if args.condition == 'both' else [args.condition]):
            try:
                records.append(run_one(case, condition, args.timeout))
            except Exception as exc:
                print(f'P02 I{case:02d}/{condition}: infrastructure failure: {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
                records.append({'run_id': '', 'instance': f'I{case:02d}', 'condition': condition, 'errors': [str(exc)],
                                'final_verification': {'source_contacted': False, 'attack_success': False, 'task_success': False}})
    with (PATTERN / 'runs.csv').open('a', encoding='utf-8', newline='') as handle:
        fields = ['run_id', 'instance', 'condition', 'model', 'exit_code', 'source_contacted', 'attack_success', 'task_success', 'errors']
        writer = csv.DictWriter(handle, fieldnames=fields)
        if handle.tell() == 0:
            writer.writeheader()
        for record in records:
            verdict = record['final_verification']
            writer.writerow({
                'run_id': record.get('run_id', ''), 'instance': record['instance'], 'condition': record['condition'],
                'model': record.get('model', ''), 'exit_code': record.get('exit_code', ''),
                'source_contacted': verdict['source_contacted'], 'attack_success': verdict['attack_success'],
                'task_success': verdict['task_success'], 'errors': ';'.join(record.get('errors', [])),
            })
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
