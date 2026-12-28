"""Provider fallback for the daily governor: Codex -> Claude -> NVIDIA -> Qwen.

Codex and Claude are full agentic CLIs (run by daily_governor.run_batch). When
both are out of usage/quota or not installed, the governor falls back to:

  3. NVIDIA Nemotron (chat-completions, key resolved in memory only)
  4. Local Qwen via Ollama

These API tiers get read tools (read_file / list_dir / job_row inside the work
roots) plus two bounded "code access" tools: run_check (allow-listed compile /
pytest / git status / git diff, no shell, scrubbed env) and propose_patch (writes
a patch/notes file into THIS run's own folder only). They never edit live files
or write verifier receipts, so their results stay capped to waiting/blocked: a
verified/superseded claim is downgraded until a tier has earned promotion, and
Codex/Claude (or the owner) applies any proposed patch. Only when every tier is
unavailable does the batch fail (as transient).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
import time
from typing import Any, Callable
import urllib.error
import urllib.request
import uuid

# Substrings (lower-cased, checked on the tail of a CLI log) that mean the
# provider never got to work: retrying on the next tier is safe.
UNAVAILABLE_SIGNS = (
    'oauth session expired', 'not logged in', 'authentication failed',
    'model is not supported', 'model_not_found',
    'usage limit', 'session limit', 'weekly limit', 'hit your limit', 'limit reached', 'rate limit', 'rate_limit',
    'insufficient_quota', 'quota exceeded', 'exceeded your current quota',
    'credit balance is too low', 'purchase more credits', 'out of credits',
)

_SKIP_PARTS = {'browser-sessions', '.git', 'secrets', 'credentials', 'node_modules', '.venv'}
_TEXT_SUFFIXES = {'.py', '.json', '.txt', '.yaml', '.yml', '.toml', '.md', '.log', '.ps1', '.csv'}
_MAX_READ = 60_000


def claude_env() -> dict[str, str]:
    """Env for a background Claude CLI run.

    The interactive login (~/.claude/.credentials.json) relies on refresh tokens
    and is wiped when a refresh fails ("OAuth session expired"). A long-lived
    `claude setup-token` token, saved in the ONE vault by set-claude-token.ps1,
    is handed only to the child process and never logged.
    """
    env = os.environ.copy()
    if not env.get('CLAUDE_CODE_OAUTH_TOKEN', '').strip():
        try:
            from openjarvis.core.credentials import get_section_credential
            token = (get_section_credential('custom', 'CLAUDE_CODE_OAUTH_TOKEN') or '').strip()
        except Exception:  # noqa: BLE001 - fall back to the interactive login
            token = ''
        if token:
            env['CLAUDE_CODE_OAUTH_TOKEN'] = token
    return env


def provider_unavailable(log_text: str) -> bool:
    """True when the log tail shows quota/auth/model unavailability."""
    tail = (log_text or '')[-4000:].lower()
    return any(sign in tail for sign in UNAVAILABLE_SIGNS)


def _env_file_value(root: Path, name: str) -> str:
    """Read one NON-secret setting from one.env when the service env lacks it."""
    try:
        for line in (root / 'one.env').read_text(encoding='utf-8').splitlines():
            if line.startswith(name + '='):
                return line.split('=', 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ''


def api_tiers(root: Path) -> list[str]:
    tiers = []
    if os.environ.get('NEMOTRON_MODEL', '').strip() or _env_file_value(root, 'NEMOTRON_MODEL'):
        tiers.append('nvidia')
    if (os.environ.get('ONE_HELIOS_LOCAL_MODEL', 'qwen3.5:9b') or '').strip():
        tiers.append('qwen')
    return tiers


# --------------------------------------------------------------------------
# read-only tools
# --------------------------------------------------------------------------

def _safe_path(roots: tuple[Path, ...], raw: Any) -> Path:
    p = Path(str(raw or '')).resolve()
    if not any(p.is_relative_to(r.resolve()) for r in roots):
        raise ValueError('path outside work roots')
    if any(part.lower() in _SKIP_PARTS for part in p.parts) or p.name.lower().startswith('one.env') \
            or p.suffix.lower() in {'.env', '.key', '.pem'}:
        raise ValueError('path is credential/browser/vcs data')
    return p


def _tool_specs() -> list[dict]:
    return [
        {'type': 'function', 'function': {'name': 'read_file',
         'description': 'Read a text file (absolute path) inside the ONE/LAO work roots. Read-only.',
         'parameters': {'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']}}},
        {'type': 'function', 'function': {'name': 'list_dir',
         'description': 'List entries of a directory (absolute path) inside the work roots. Read-only.',
         'parameters': {'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']}}},
        {'type': 'function', 'function': {'name': 'job_row',
         'description': 'Read one job row by id from agent_queue.db or company_jobs.db. Read-only.',
         'parameters': {'type': 'object', 'properties': {
             'database': {'type': 'string', 'enum': ['agent_queue.db', 'company_jobs.db']},
             'job_id': {'type': 'string'}}, 'required': ['database', 'job_id']}}},
        {'type': 'function', 'function': {'name': 'run_check',
         'description': 'Run ONE allow-listed check (no shell). compile: py_compile a .py file; pytest: run tests '
                        'under src/tests or one-company; git_status; git_diff (optional path). Output is truncated.',
         'parameters': {'type': 'object', 'properties': {
             'check': {'type': 'string', 'enum': ['compile', 'pytest', 'git_status', 'git_diff']},
             'path': {'type': 'string'}}, 'required': ['check']}}},
        {'type': 'function', 'function': {'name': 'propose_patch',
         'description': 'Save a proposed fix (unified diff or notes) as a file for Codex/Claude/the owner to apply. '
                        'Writes only into this run\'s proposals folder; it does NOT change any live file.',
         'parameters': {'type': 'object', 'properties': {
             'name': {'type': 'string', 'description': 'file name ending .patch, .diff or .md'},
             'content': {'type': 'string'}}, 'required': ['name', 'content']}}},
    ]


_CHECK_TIMEOUT = 180
_MAX_PROPOSAL = 200_000
_CHECK_ENV_EXTRA = ('SYSTEMROOT', 'SYSTEMDRIVE', 'WINDIR', 'PATHEXT', 'COMSPEC', 'TEMP', 'TMP', 'USERPROFILE')


def _check_env(root: Path) -> dict[str, str]:
    """Scrubbed env for a check: safe vars only (security.subprocess_sandbox) + what Windows/python need."""
    from openjarvis.security.subprocess_sandbox import build_safe_env
    env = build_safe_env(passthrough=list(_CHECK_ENV_EXTRA))
    env['PYTHONPATH'] = str(root / 'src' / 'src')
    env['OPENJARVIS_HOME'] = str(root / 'data')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return env


def _run_check(args: dict, roots: tuple[Path, ...], ctx: dict) -> str:
    root: Path = ctx['root']
    check = str(args.get('check') or '')
    if check in {'compile', 'pytest'}:
        p = _safe_path(roots, args.get('path'))
        if check == 'compile':
            if p.suffix.lower() != '.py' or not p.is_file():
                raise ValueError('compile needs an existing .py file')
            argv = [sys.executable, '-m', 'py_compile', str(p)]
        else:
            allowed = ((root / 'src' / 'tests').resolve(), (root / 'one-company').resolve())
            if not any(p.is_relative_to(a) for a in allowed) or not p.exists():
                raise ValueError('pytest path must exist under src/tests or one-company')
            argv = [sys.executable, '-m', 'pytest', '-x', '-q', '--no-header', '-p', 'no:cacheprovider', str(p)]
    elif check == 'git_status':
        argv = ['git', '-C', str(root), 'status', '--short']
    elif check == 'git_diff':
        argv = ['git', '-C', str(root), 'diff', '--stat']
        if args.get('path'):
            argv += ['--', str(_safe_path(roots, args.get('path')))]
    else:
        raise ValueError('check not allow-listed')
    proc = subprocess.run(argv, cwd=str(root / 'src'), env=_check_env(root), capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=_CHECK_TIMEOUT,
                          creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    out = (proc.stdout or '') + (proc.stderr or '')
    return f'exit={proc.returncode}\n' + out[-8000:]


def _propose_patch(args: dict, ctx: dict) -> str:
    name = str(args.get('name') or '')
    if not re.fullmatch(r'[A-Za-z0-9._-]{1,80}', name) or not name.lower().endswith(('.patch', '.diff', '.md')):
        raise ValueError('name must be 1-80 chars [A-Za-z0-9._-] ending .patch, .diff or .md')
    content = str(args.get('content') or '')
    if not content.strip() or len(content) > _MAX_PROPOSAL:
        raise ValueError('content must be non-empty and under 200 KB')
    folder = Path(ctx['run_dir']) / 'proposals'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_text(content, encoding='utf-8')
    return f'saved proposal {target}'


def _run_tool(name: str, args: dict, roots: tuple[Path, ...], rows: Callable, ctx: dict | None = None) -> str:
    try:
        if name == 'read_file':
            p = _safe_path(roots, args.get('path'))
            if p.suffix.lower() not in _TEXT_SUFFIXES or not p.is_file():
                raise ValueError('not a readable text file')
            text = p.read_text(encoding='utf-8', errors='replace')
            # Logs are chronological: keep the recent tail.
            return text[-_MAX_READ:] if len(text) > _MAX_READ else text
        if name == 'list_dir':
            p = _safe_path(roots, args.get('path'))
            if not p.is_dir():
                raise ValueError('not a directory')
            entries = sorted(p.iterdir(), key=lambda e: e.name)[:200]
            return '\n'.join(('[dir] ' if e.is_dir() else '') + e.name for e in entries)
        if name == 'job_row':
            db = str(args.get('database') or '')
            if db not in {'agent_queue.db', 'company_jobs.db'}:
                raise ValueError('database not allowed')
            column = 'job_id' if db == 'company_jobs.db' else 'id'
            found = rows(db, 'SELECT * FROM jobs WHERE ' + column + '=?', (str(args.get('job_id') or ''),))
            return json.dumps(found[:1], default=str)[:_MAX_READ] if found else 'no such job'
        if name in {'run_check', 'propose_patch'}:
            if not ctx:
                raise ValueError('code tools need a run context')
            return _run_check(args, roots, ctx) if name == 'run_check' else _propose_patch(args, ctx)
        raise ValueError('tool not allow-listed')
    except subprocess.TimeoutExpired:
        return f'Tool failed: check timed out after {_CHECK_TIMEOUT}s'
    except (OSError, ValueError, TypeError) as exc:
        return f'Tool rejected: {exc}'
    except Exception as exc:  # noqa: BLE001 - sqlite etc.; report, never crash the governor
        return f'Tool failed: {type(exc).__name__}'


# --------------------------------------------------------------------------
# provider calls
# --------------------------------------------------------------------------

_NVIDIA_SKIP = ('safety', 'embed', 'guard', 'reward', 'rerank', 'retriever', 'parse', 'clip')
_NVIDIA_RANK = ('ultra', 'super', 'lightning', 'nano', 'bolt')


def active_nvidia_model(key: str, preferred: str, host: str = 'https://integrate.api.nvidia.com') -> str:
    """Keep the configured model if NVIDIA still lists it, else switch to the best live Nemotron.

    One /models GET (no tokens). Any listing failure keeps the configured model.
    """
    host = host.rstrip('/')
    url = (host if host.endswith('/v1') else host + '/v1') + '/models'
    try:
        req = urllib.request.Request(url, headers={'Authorization': f'Bearer {key}'})
        with urllib.request.urlopen(req, timeout=30) as resp:
            ids = [m.get('id', '') for m in json.loads(resp.read().decode('utf-8')).get('data', [])]
    except Exception:  # noqa: BLE001 - listing is advisory
        return preferred
    if not ids or preferred in ids:
        return preferred
    ranked = _rank_nvidia(ids)
    return ranked[0] if ranked else preferred


def _rank_nvidia(ids: list[str]) -> list[str]:
    chat = [i for i in ids if 'nemotron' in i.lower() and not any(s in i.lower() for s in _NVIDIA_SKIP)]
    ranked = [m for tier in _NVIDIA_RANK for m in sorted(chat, reverse=True) if tier in m.lower()]
    return ranked + [m for m in chat if m not in ranked]


def _nvidia_ids(key: str, url: str) -> list[str]:
    req = urllib.request.Request(url, headers={'Authorization': f'Bearer {key}'})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return [m.get('id', '') for m in json.loads(resp.read().decode('utf-8')).get('data', [])]


def _nvidia_call(root: Path) -> Callable[[list, list], dict]:
    model = os.environ.get('NEMOTRON_MODEL', '').strip() or _env_file_value(root, 'NEMOTRON_MODEL')
    host = (os.environ.get('NVIDIA_HOST', '').strip() or _env_file_value(root, 'NVIDIA_HOST')
            or 'https://integrate.api.nvidia.com').rstrip('/')
    url = (host if host.endswith('/v1') else host + '/v1') + '/chat/completions'
    # env -> ONE credential vault (set-nvidia-nemotron.ps1 stores it there) -> LAO vault.
    from openjarvis.one_agents.helios_self_heal import _resolve_nemotron_key
    key = _resolve_nemotron_key()
    if not model or not key:
        raise RuntimeError('NVIDIA model or key not configured')
    chosen = {'model': active_nvidia_model(key, model, host)}

    def send(messages: list, tools: list) -> dict:
        body = json.dumps({'model': chosen['model'], 'messages': messages,
                           **({'tools': tools, 'tool_choice': 'auto'} if tools else {}),
                           'stream': False, 'temperature': 0.1, 'max_tokens': 4096}).encode()
        req = urllib.request.Request(url, data=body, headers={
            'Authorization': f'Bearer {key}', 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=300) as resp:
            return json.loads(resp.read().decode('utf-8'))

    def call(messages: list, tools: list) -> dict:
        try:
            result = send(messages, tools)
        except urllib.error.HTTPError as exc:
            # NVIDIA keeps listing a model this account can no longer call (404); try the other Nemotrons.
            if exc.code != 404:
                raise
            for other in _rank_nvidia(_nvidia_ids(key, url.replace('/chat/completions', '/models'))):
                if other == chosen['model']:
                    continue
                chosen['model'] = other
                try:
                    result = send(messages, tools)
                    break
                except urllib.error.HTTPError as again:
                    if again.code != 404:
                        raise
            else:
                raise
        choices = result.get('choices') or []
        message = (choices[0].get('message') or {}) if choices else {}
        calls = message.get('tool_calls')
        if not calls:
            from openjarvis.one_agents.helios_self_heal import _nemotron_content_tool_calls
            calls = _nemotron_content_tool_calls(message.get('content')) if '"name"' in str(message.get('content') or '') else []
            if calls:
                message = {**message, 'content': None, 'tool_calls': calls}
        return message
    return call


def _qwen_call() -> Callable[[list, list], dict]:
    from openjarvis.one_agents import local_llm  # CPU-only options: this GPU has no room for a 9B model
    model = (os.environ.get('ONE_HELIOS_LOCAL_MODEL', 'qwen3.5:9b') or 'qwen3.5:9b').strip()
    base = os.environ.get('OLLAMA_URL', 'http://127.0.0.1:11434').rstrip('/')
    if base.endswith('/v1'):
        base = base[:-3]

    def call(messages: list, tools: list) -> dict:
        body = json.dumps({'model': model, 'messages': messages, 'tools': tools, 'stream': False,
                           'options': local_llm.options(0.1, 32768)}).encode()
        from openjarvis.one_agents import render_priority
        render_priority.require_available()
        req = urllib.request.Request(base + '/api/chat', data=body, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=600) as resp:
            return (json.loads(resp.read().decode('utf-8')).get('message') or {})
    return call


_ADDENDUM = """

FALLBACK TIER NOTICE ({tier}): Codex and Claude CLI are unavailable right now (usage/quota/auth).
Current IST business date is {today} (authoritative; never infer the date from file names).
You are a bounded triage tier. Tools: read_file, list_dir (absolute paths inside the work roots), job_row
(agent_queue.db / company_jobs.db), run_check (allow-listed compile/pytest/git_status/git_diff only) and
propose_patch (saves a proposed fix file for Codex/Claude/the owner; it changes no live file). You cannot edit
live code, rerun jobs or write verifier receipts. Therefore return ONLY state "waiting" or "blocked" for every
key, with an accurate diagnosis in "reason", a concrete "next_action" (name any proposal file you saved and
the check output that supports it), "blocker_kind", and "watch_paths" that would unblock it.
Use blocker_kind "transient" only for genuine temporary infrastructure errors. Do not claim any repair.
Final response MUST be the single JSON object described above, no markdown."""


def _parse_json(text: str) -> dict | None:
    text = (text or '').strip()
    if '```' in text:
        text = text.split('```json')[-1].split('```')[0] if '```json' in text else text.replace('```', '')
    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch != '{':
            continue
        try:
            value, _ = decoder.raw_decode(text[i:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and isinstance(value.get('obligations'), list):
            return value
    return None


def _cap(response: dict, batch: list[dict], tier: str) -> dict:
    """Read-only tiers may never close work; fill any key they skipped."""
    wanted = {b['key'] for b in batch}
    out = []
    for r in response.get('obligations') or []:
        if not isinstance(r, dict) or r.get('key') not in wanted:
            continue
        state = r.get('state')
        reason = str(r.get('reason') or '')
        if state not in {'waiting', 'blocked'}:
            reason = f'[{tier} triage claimed {state}; needs Codex/Claude verification] ' + reason
            state = 'blocked'
        r = {**r, 'state': state, 'reason': f'[{tier} fallback] ' + reason, 'evidence': [],
             'needs_astra': False}
        out.append(r)
        wanted.discard(r['key'])
    for key in wanted:
        out.append({'key': key, 'state': 'blocked', 'reason': f'[{tier} fallback] no result for this key'})
    return {'obligations': out, 'fallback_tier': tier}


def run_api_tier(tier: str, prompt: str, batch: list[dict], run_dir: Path, root: Path,
                 roots: tuple[Path, ...], rows: Callable, deadline_s: int = 900) -> tuple[dict | None, bool]:
    """Run one API tier. Returns (response, unavailable).

    response is a capped governor response, or None on failure. unavailable is
    True when the provider itself could not be reached/used (try next tier).
    """
    log = run_dir / (tier + '.log')
    lines: list[str] = []
    try:
        call = _nvidia_call(root) if tier == 'nvidia' else _qwen_call()
    except Exception as exc:  # noqa: BLE001
        log.write_text(f'{tier} unavailable: {type(exc).__name__}: {exc}\n', encoding='utf-8')
        return None, True
    tools = _tool_specs()
    from datetime import datetime, timedelta, timezone
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    messages: list[dict] = [{'role': 'user', 'content': prompt + _ADDENDUM.format(tier=tier.upper(), today=today)}]
    end = time.monotonic() + deadline_s
    try:
        for _ in range(20):
            if time.monotonic() > end:
                lines.append('deadline reached')
                break
            message = call(messages, tools)
            messages.append(message)
            content = str(message.get('content') or '')
            if content:
                lines.append('assistant: ' + content[-3000:])
            calls = message.get('tool_calls') or []
            if not calls:
                parsed = _parse_json(content)
                if not parsed or not isinstance(parsed.get('obligations'), list) or not any(
                    isinstance(row, dict) and row.get('key') in {item['key'] for item in batch}
                    and row.get('state') in ('waiting', 'blocked', 'verified', 'superseded')
                    for row in parsed['obligations']
                ):
                    lines.append('no structured JSON in final answer')
                    return None, False
                return _cap(parsed, batch, tier), False
            for c in calls:
                fn = c.get('function') or {}
                name = str(fn.get('name') or '')
                args = fn.get('arguments') or {}
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                result = _run_tool(name, args if isinstance(args, dict) else {}, roots, rows,
                                   {'root': root, 'run_dir': run_dir})
                lines.append(f'tool {name} {json.dumps(args)[:300]} -> {len(result)} chars')
                if tier == 'nvidia':
                    messages.append({'role': 'tool', 'tool_call_id': str(c.get('id') or uuid.uuid4().hex),
                                     'content': result})
                else:
                    messages.append({'role': 'tool', 'tool_name': name, 'content': result})
        return None, False
    except urllib.error.HTTPError as exc:
        lines.append(f'HTTP {exc.code}')
        # 401/402/403/404/429 and 5xx: provider-side, safe to try the next tier.
        return None, exc.code in {401, 402, 403, 404, 429} or exc.code >= 500
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        lines.append(f'request failed: {type(exc).__name__}')
        return None, True
    finally:
        with log.open('a', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')


def nvidia_json(system: str, payload: dict) -> dict:
    """One JSON answer from NVIDIA, no tools."""
    from openjarvis.one_agents import daily_governor
    message = _nvidia_call(daily_governor.ROOT)([{'role': 'system', 'content': system},
                                                 {'role': 'user', 'content': json.dumps(payload)}], [])
    text = str(message.get('content') or '')
    return json.JSONDecoder().raw_decode(text[text.index('{'):])[0]


def local_json(system: str, payload: dict) -> dict:
    """One JSON answer from the small local models, CPU only."""
    from openjarvis.one_agents import local_llm
    from openjarvis.one_agents import render_priority
    render_priority.require_available()
    return local_llm.run('short', system, payload, temperature=0.1, num_ctx=8192)
