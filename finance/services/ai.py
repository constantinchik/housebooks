"""The finance-ai service: Codex on the owner's ChatGPT plan, isolated from the ledger (ai/server.mjs)."""
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from finance.household import settings

ROOT = Path(__file__).resolve().parents[2]
# Card numbers in their printed groups, bank account numbers with transit and institution, and any run of 11+ digits.
# Never single spaced digits in general: columns of dates and amounts look like that.
LONG_NUMBER = re.compile(r'(?<!\d)(?:\d{4}([ -])\d{4}\1\d{4}\1\d{3,4}|\d{4}([ -])\d{6}\2\d{5}|\d{5}-\d{3}-\d{5,12}|\d{11,})(?!\d)')


class AiError(Exception):
    """code: not_connected (wait for the admin), limit (try later) or failed."""

    def __init__(self, code, message=''):
        super().__init__(message or code)
        self.code = code


def configured():
    return bool(os.environ.get('FINANCE_AI_URL', '').strip() and os.environ.get('FINANCE_AI_TOKEN_FILE', '').strip())


def call(method, route, body=None, *, timeout=30):
    if not configured():
        raise AiError('not_connected', 'The AI service is not set up on the server')
    try:
        token = Path(os.environ['FINANCE_AI_TOKEN_FILE']).read_text(encoding='utf-8').strip()
        request = Request(os.environ['FINANCE_AI_URL'].rstrip('/') + route, data=json.dumps(body).encode() if body is not None else (b'{}' if method == 'POST' else None),
                          headers={'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}, method=method)
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except (HTTPError, URLError, OSError, ValueError):
        raise AiError('failed', "The AI service can't be reached") from None


def ask(prompt, schema, images=(), *, small=False, effort=None):
    model = settings.value('ai_small_model' if small else 'ai_model')  # None: what finance-ai was started with
    answer = call('POST', '/ask', {'prompt': prompt, 'schema': schema, 'images': list(images), 'small': small, 'model': model, **({'effort': effort} if effort else {})}, timeout=640)
    if 'result' not in answer:
        raise AiError(answer.get('error') if answer.get('error') in ('not_connected', 'limit') else 'failed', str(answer.get('message') or '')[:200])
    return answer['result']


def ask_small(prompt, schema):
    """The faster, cheaper model, for easy text work."""
    return ask(prompt, schema, small=True)


def check():
    """A tiny question to both models: the sign-in works, the plan includes them and there is some use left."""
    from concurrent.futures import ThreadPoolExecutor
    schema = {'type': 'object', 'properties': {'ok': {'type': 'boolean'}}, 'required': ['ok'], 'additionalProperties': False}
    problems = {'not_connected': 'ChatGPT needs a new sign-in: disconnect it, then connect again.', 'limit': 'Your ChatGPT plan has no use left right now; try again later.'}
    with ThreadPoolExecutor(2) as pool:
        for small, answer in [(small, pool.submit(ask, 'Answer with ok set to true.', schema, small=small)) for small in (False, True)]:
            try:
                answer.result()
            except AiError as error:
                name = settings.value('ai_small_model' if small else 'ai_model')
                raise AiError(error.code, problems.get(error.code) or (f'ChatGPT gave no answer with the model {name}. Check its name.' if name else 'ChatGPT gave no answer; try again.')) from None


def status():
    try:
        return {'available': True, **call('GET', '/status')}
    except AiError as error:
        return {'available': False, 'connected': False, 'login': None, 'message': str(error)}


def mask(text):
    """Card and account numbers keep only their last digits before anything leaves this server."""
    return LONG_NUMBER.sub(lambda m: '••••' + re.sub(r'\D', '', m.group())[-4:], text)


def fence(name, text):
    """Outside text between markers it can't close itself."""
    return f'\n<<<{name}\n{text.replace("<<<", "‹‹‹").replace(name, name.title())}\n{name}\n'


def instructions(name):
    return (ROOT / 'prompts' / f'{name}.md').read_text(encoding='utf-8')
