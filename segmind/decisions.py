"""Decision models: typed questions in, probabilities out.

A decision model reads a `state` (text, a JSON object, or media) and answers
typed questions about it:

    noul    yes / no, answered with a probability of yes
    choice  one of a set of options, with a probability per option
    score   a point on an ordered scale, with a probability per level
    box     where something is in an image, as edges in [0, 1]

Every decision model takes the same request and returns the same answer
shape, so one body can be sent to several models and compared. Each reply
also carries the vendor's raw answer, token usage, the amount charged and
the model's latency.

Verb surface (mirrors `chat` — async is the default):

    client.decide(slug, state=..., questions=...)        -> DecisionResponse  # ASYNC (v2)
    client.decide_sync(slug, state=..., questions=...)   -> DecisionResponse  # SYNC  (v1)
    client.submit_decision(slug, state=..., questions=...) -> AsyncDecisionJob

An answer is `ok` only when the model gave one. A `refused` or `error`
answer carries no number, and the helpers here return None for it, never 0,
so a declined question is never read as a "no".
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from segmind import v2 as _v2
from segmind.exceptions import SegmindError, raise_for_status

if TYPE_CHECKING:
    from segmind.client import SegmindClient


# ---------------------------------------------------------------------------
# Question builders
# ---------------------------------------------------------------------------


def noul(
    instructions: str, *, true: str | None = None, false: str | None = None
) -> dict[str, Any]:
    """A yes/no question. `true` / `false` optionally say what each answer means."""
    question: dict[str, Any] = {"type": "noul", "instructions": instructions}
    criteria = {k: v for k, v in (("true", true), ("false", false)) if v is not None}
    if criteria:
        question["criteria"] = criteria
    return question


def choice(
    instructions: str, options: Sequence[str] | Mapping[str, str | None]
) -> dict[str, Any]:
    """Pick one option. `options` is a list of keys, or a map of key to description."""
    if isinstance(options, Mapping):
        opts: Any = dict(options)
    elif isinstance(options, str):
        raise SegmindError(status=None, detail="choice: options must be a list or a map, not a string")
    else:
        opts = list(options)
    return {"type": "choice", "instructions": instructions, "options": opts}


def score(
    instructions: str, levels: Sequence[str | Mapping[str, Any]]
) -> dict[str, Any]:
    """Place the state on an ordered scale. `levels` run lowest first.

    Each level is a label, or `{"label": ..., "description": ...}`.
    """
    if isinstance(levels, str):
        raise SegmindError(status=None, detail="score: levels must be a list, not a string")
    return {
        "type": "score",
        "instructions": instructions,
        "levels": [dict(lv) if isinstance(lv, Mapping) else lv for lv in levels],
    }


def box(instructions: str) -> dict[str, Any]:
    """Locate something in the request's image, as top/bottom/left/right in [0, 1]."""
    return {"type": "box", "instructions": instructions}


# ---------------------------------------------------------------------------
# Response
# ---------------------------------------------------------------------------


def _ok(answer: Any) -> dict[str, Any] | None:
    return answer if isinstance(answer, dict) and answer.get("status") == "ok" else None


@dataclass
class DecisionResponse:
    """A decision model's reply.

    `answers` maps each question key to its normalised answer. `raw` is the
    vendor's own answer, kept for anything the normalised shape leaves out.
    `cost` is what the call was charged, and `latency_ms` is the model's own
    time, measured inside the gateway.
    """

    model: str
    answers: dict[str, dict[str, Any]]
    raw: Any = None
    usage: dict[str, Any] | None = None
    cost: float | None = None
    latency_ms: int | None = None
    warnings: list[str] = field(default_factory=list)

    @classmethod
    def from_body(cls, body: Any) -> DecisionResponse:
        """Build from a `/v1` reply body (or the same object decoded from v2)."""
        if not isinstance(body, dict) or not isinstance(body.get("answers"), dict):
            keys = sorted(body) if isinstance(body, dict) else type(body).__name__
            raise SegmindError(
                status=None,
                detail=f"not a decision reply (top-level keys={keys}); expected an 'answers' map",
            )
        warnings = body.get("warnings")
        return cls(
            model=body.get("model") or "",
            answers=body["answers"],
            raw=body.get("raw"),
            usage=body.get("usage"),
            cost=body.get("cost"),
            latency_ms=body.get("latency_ms"),
            warnings=[w for w in warnings if isinstance(w, str)] if isinstance(warnings, list) else [],
        )

    def answer(self, key: str) -> dict[str, Any]:
        """The full answer for `key`, whatever its status.

        Raises:
            KeyError: no question was asked under `key`.
        """
        return self.answers[key]

    def status(self, key: str) -> str | None:
        """`"ok"`, `"refused"` or `"error"` for `key`."""
        return self.answer(key).get("status")

    def probability(self, key: str) -> float | None:
        """A yes/no question's probability of yes; None unless the model answered."""
        answer = _ok(self.answer(key))
        return answer.get("probability") if answer else None

    def choice(self, key: str) -> str | None:
        """A choice question's picked option; None unless the model answered."""
        answer = _ok(self.answer(key))
        return answer.get("choice") if answer else None

    def score(self, key: str) -> float | None:
        """A score question's expected level index (0 = lowest); None unless answered."""
        answer = _ok(self.answer(key))
        return answer.get("score") if answer else None

    def box(self, key: str) -> dict[str, float] | None:
        """A box question's edges; None unless the model answered."""
        answer = _ok(self.answer(key))
        return answer.get("box") if answer else None


def _decision_from_v2(body: dict[str, Any]) -> DecisionResponse:
    """The decision reply inside a v2 result.

    v2 carries the `/v1` reply as a JSON string in `output`. A body that is
    already the reply (it has `answers`) is read as is.
    """
    output = body.get("output")
    if isinstance(output, str) and output.strip():
        try:
            output = json.loads(output)
        except ValueError as exc:
            raise SegmindError(status=None, detail=f"v2 decision output is not JSON: {exc}") from exc
    if isinstance(output, dict) and "answers" in output:
        return DecisionResponse.from_body(output)
    if "answers" in body:
        return DecisionResponse.from_body(body)
    raise SegmindError(
        status=None,
        detail=(
            "the v2 result carried no decision reply (empty output). "
            "Use decide_sync() for a blocking /v1 call."
        ),
    )


# ---------------------------------------------------------------------------
# Request body
# ---------------------------------------------------------------------------


def _build_body(
    state: Any,
    questions: Mapping[str, Mapping[str, Any]],
    images: Any,
    audio: Any,
    video: Any,
    files: Any,
    options: Mapping[str, Any] | None,
    extra: dict[str, Any],
) -> dict[str, Any]:
    if state is None or (isinstance(state, str) and not state.strip()):
        raise SegmindError(status=None, detail="decide: state is required")
    if not isinstance(questions, Mapping) or not questions:
        raise SegmindError(
            status=None, detail="decide: questions must be a non-empty map of key to question"
        )
    body: dict[str, Any] = dict(extra)
    body["state"] = state
    body["questions"] = {key: dict(q) for key, q in questions.items()}
    for name, value in (("images", images), ("audio", audio), ("video", video), ("files", files)):
        if value is not None:
            body[name] = [value] if isinstance(value, str) else list(value)
    if options is not None:
        body["options"] = dict(options)
    return body


# ---------------------------------------------------------------------------
# Async handle
# ---------------------------------------------------------------------------


@dataclass
class AsyncDecisionJob:
    """Async decision handle — a `DecisionResponse`-returning wrapper over `AsyncJob`."""

    job: _v2.AsyncJob = field(repr=False)

    @property
    def request_id(self) -> str:
        return self.job.request_id

    def status(self) -> dict[str, Any]:
        """Current v2 status payload (QUEUED / PROCESSING / COMPLETED / FAILED)."""
        return self.job.status()

    def result(self) -> DecisionResponse:
        """The decision. Only meaningful once status is COMPLETED."""
        return _decision_from_v2(self.job.result())

    def wait(
        self,
        timeout: float = _v2.DEFAULT_POLL_TIMEOUT_S,
        interval: float = _v2.DEFAULT_POLL_INTERVAL_S,
    ) -> DecisionResponse:
        """Block until the task completes, then return the decision.

        Raises `InferenceFailed` / `InferenceTimeout` like `AsyncJob.wait`.
        """
        return _decision_from_v2(self.job.wait(timeout, interval))


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------


def submit_decision(
    client: SegmindClient,
    slug: str,
    *,
    state: Any,
    questions: Mapping[str, Mapping[str, Any]],
    images: Any = None,
    audio: Any = None,
    video: Any = None,
    files: Any = None,
    options: Mapping[str, Any] | None = None,
    **extra: Any,
) -> AsyncDecisionJob:
    """Submit an async (v2) decision request; return an `AsyncDecisionJob` handle."""
    body = _build_body(state, questions, images, audio, video, files, options, extra)
    return AsyncDecisionJob(job=_v2.submit(client, slug, **body))


def decide(
    client: SegmindClient,
    slug: str,
    *,
    state: Any,
    questions: Mapping[str, Mapping[str, Any]],
    images: Any = None,
    audio: Any = None,
    video: Any = None,
    files: Any = None,
    options: Mapping[str, Any] | None = None,
    **extra: Any,
) -> DecisionResponse:
    """Async decision (default): submit to `/v2`, wait, return a `DecisionResponse`.

    For a custom deadline use `submit_decision(...).wait(timeout=...)`; for a
    single blocking `/v1` call, which suits a model that answers in about a
    second, use `decide_sync(...)`.
    """
    return submit_decision(
        client, slug, state=state, questions=questions, images=images, audio=audio,
        video=video, files=files, options=options, **extra,
    ).wait()


def decide_sync(
    client: SegmindClient,
    slug: str,
    *,
    state: Any,
    questions: Mapping[str, Mapping[str, Any]],
    images: Any = None,
    audio: Any = None,
    video: Any = None,
    files: Any = None,
    options: Mapping[str, Any] | None = None,
    **extra: Any,
) -> DecisionResponse:
    """Sync decision: single blocking `POST /v1/{slug}`, return a `DecisionResponse`."""
    body = _build_body(state, questions, images, audio, video, files, options, extra)
    resp = client._client.post(f"/{slug}", json=body)
    raise_for_status(resp)
    try:
        data = resp.json()
    except ValueError as exc:
        raise SegmindError(
            status=resp.status_code, detail=f"decide_sync: response body was not JSON: {exc}"
        ) from exc
    return DecisionResponse.from_body(data)
