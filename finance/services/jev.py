"""Typed, validated TypeSafe System One HTTP boundary (docs checked 2026-11-24)."""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import random
import time
from typing import Any, Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from finance.ledger.storage import digest, read_json, write_json


class Question(TypedDict):
    type: Literal["choice", "noul"]
    instructions: str
    criteria: dict[str, str]


class JevError(ValueError):
    pass


def probability(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or not 0 <= value <= 1:
        raise JevError("Invalid probability")
    return float(value)


def validate(response, questions):
    if not isinstance(response, dict) or not isinstance(response.get("model"), str):
        raise JevError("Missing response model")
    answers = response.get("answers")
    if not isinstance(answers, dict) or set(answers) != set(questions):
        raise JevError("Answer coverage must exactly match questions")
    for name, question in questions.items():
        answer = answers[name]
        if not isinstance(answer, dict) or answer.get("type") != question["type"]:
            raise JevError("Answer type mismatch")
        if question["type"] == "noul":
            probability(answer.get("noul"))
        elif question["type"] == "choice":
            criteria = question["criteria"]
            probabilities = answer.get("probabilities", {})
            if set(probabilities) != set(criteria) or answer.get("choice") not in criteria:
                raise JevError("Choice coverage mismatch")
            values = [probability(v) for v in probabilities.values()]
            if abs(sum(values) - 1) > 0.02:
                raise JevError("Choice probabilities must sum to one")
            probability(answer.get("confidence"))
            if probabilities[answer["choice"]] < max(values):
                raise JevError("Choice is not a maximum probability")
        else:
            raise JevError("Unsupported question type")
    usage = response.get("usage", {})
    for name in ("input_tokens", "output_tokens"):
        if type(usage.get(name)) is not int or usage[name] < 0:
            raise JevError("Missing/invalid token usage")
    return response


@dataclass
class Evaluation:
    answers: dict[str, Any]
    receipt: dict[str, Any]


class JevClient:
    endpoint = "https://api.typesafe.ai/v1/systemone"

    def __init__(self, cache_dir: Path, *, api_key=None, timeout=30, retries=2, transport=None, sleep=time.sleep):
        if not 0 < timeout <= 120 or not 0 <= retries <= 5:
            raise ValueError("Timeout/retries out of bounds")
        self.cache_dir = Path(cache_dir)
        self.api_key = api_key
        self.timeout, self.retries = timeout, retries
        self.transport = transport or self._http
        self.sleep = sleep

    def _http(self, payload):
        key = self.api_key or os.environ.get("TYPESAFE_API_KEY")
        if not key:
            raise JevError("TYPESAFE_API_KEY required for --live")
        request = Request(self.endpoint, json.dumps(payload).encode(), headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=self.timeout) as response:
            return json.load(response)

    def evaluate(self, state: dict, questions: dict[str, Question]) -> Evaluation:
        payload = {"model": "jev-latest", "state": state, "questions": questions}
        key = digest(payload)
        path = self.cache_dir / f"{key}.json"
        cached = path.exists()
        attempts = 0
        if cached:
            response = validate(read_json(path), questions)
        else:
            for attempt in range(self.retries + 1):
                attempts += 1
                try:
                    response = validate(self.transport(payload), questions)
                    break
                except HTTPError as exc:
                    if exc.code not in (408, 429, 500, 502, 503, 504) or attempt == self.retries:
                        raise JevError(f"TypeSafe HTTP {exc.code}; response body omitted") from None
                except (URLError, TimeoutError):
                    if attempt == self.retries:
                        raise JevError("TypeSafe transport failed; details omitted") from None
                self.sleep(min(8, 2 ** attempt) + random.random() / 4)
            write_json(path, response)
        receipt = {"request_hash": key, "prompt_hash": digest(questions), "input_hash": digest(state),
                   "model": response["model"], "usage": response["usage"], "cache_hit": cached, "attempts": attempts}
        return Evaluation(response["answers"], receipt)


def check_key(key, *, opener=urlopen):
    """Whether TypeSafe accepts the key. Asks for the list of models, which costs nothing."""
    request = Request("https://api.typesafe.ai/v1/models", headers={"Authorization": f"Bearer {key}"})
    try:
        with opener(request, timeout=20):
            return
    except HTTPError as error:
        if error.code in (401, 403):
            raise JevError("TypeSafe doesn't accept this key. Copy it again, or make a new one.") from None
        raise JevError(f"TypeSafe has a problem right now ({error.code}); try again later") from None
    except (OSError, ValueError):
        raise JevError("TypeSafe can't be reached; try again") from None


def evaluate_many(states, questions, *, client=None, responses=None, workers=2):
    """Bound concurrency across inputs; batch independent dimensions within each call."""
    from concurrent.futures import ThreadPoolExecutor
    if not 1 <= workers <= 8:
        raise ValueError("workers must be 1..8")
    if responses is not None and set(responses) != set(states):
        raise JevError("Fixture response IDs must exactly cover input IDs")

    def one(entry):
        identifier, state = entry
        if responses is not None:
            response = validate(responses[identifier], questions)
            result = Evaluation(response["answers"], {"fixture": True, "prompt_hash": digest(questions),
                                  "input_hash": digest(state), "model": response["model"], "usage": response["usage"]})
        elif client:
            result = client.evaluate(state, questions)
        else:
            result = Evaluation({}, {"dry_run": True, "prompt_hash": digest(questions), "input_hash": digest(state)})
        return identifier, result

    with ThreadPoolExecutor(max_workers=workers) as executor:
        return dict(executor.map(one, states.items()))
