"""Unit tests for the decision surface: question builders, DecisionResponse and
the decide / decide_sync / submit_decision verbs.

The reply fixture is a real `/v1/jev-1.14` response captured from the gateway.
All HTTP traffic is mocked with respx; no network required.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx

import segmind
from segmind import AsyncDecisionJob, DecisionResponse, SegmindClient, SegmindError
from segmind.decisions import box, choice, noul, score

API_HOST = "https://api.segmind.com"
SLUG = "jev-1.14"
REQ_ID = "d18d36e245ec3b49bef8104ffc496fff"

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "decision_reply.json").read_text())
REQUEST = FIXTURE["request"]
REPLY = FIXTURE["reply"]


@pytest.fixture
def client():
    return SegmindClient(api_key="sk-test", base_url=f"{API_HOST}/v1")


# ---- question builders -------------------------------------------------------


def test_builders_produce_the_gateway_question_shapes():
    assert noul("Is it?") == {"type": "noul", "instructions": "Is it?"}
    assert noul("Is it?", true="broken", false="fine") == {
        "type": "noul",
        "instructions": "Is it?",
        "criteria": {"true": "broken", "false": "fine"},
    }
    assert noul("Is it?", true="broken")["criteria"] == {"true": "broken"}
    assert choice("Which?", ["a", "b"]) == {"type": "choice", "instructions": "Which?", "options": ["a", "b"]}
    assert choice("Which?", {"a": "first", "b": None})["options"] == {"a": "first", "b": None}
    assert score("How?", ["low", {"label": "high", "description": "now"}])["levels"] == [
        "low",
        {"label": "high", "description": "now"},
    ]
    assert box("Where is the logo?") == {"type": "box", "instructions": "Where is the logo?"}


def test_builders_refuse_a_bare_string_for_a_list():
    with pytest.raises(SegmindError):
        choice("Which?", "ab")
    with pytest.raises(SegmindError):
        score("How?", "low")


# ---- DecisionResponse --------------------------------------------------------


def test_response_reads_the_real_reply():
    d = DecisionResponse.from_body(REPLY)
    assert d.model == SLUG
    assert d.probability("is_bug") == 0.24
    assert d.choice("team") == "billing"
    assert d.score("urgency") == 1.22
    assert d.answer("urgency")["labels"] == ["low", "medium", "high"]
    assert d.cost == REPLY["cost"] and d.latency_ms == REPLY["latency_ms"]
    assert d.usage == REPLY["usage"]
    assert d.raw == REPLY["raw"]
    assert d.warnings == []


@pytest.mark.parametrize(
    "answer",
    [
        {"type": "noul", "status": "refused"},
        {"type": "noul", "status": "error", "error": "The model returned no answer for this question."},
    ],
)
def test_a_refused_or_errored_answer_is_never_a_number(answer):
    d = DecisionResponse.from_body({**REPLY, "answers": {"q": answer}})
    assert d.status("q") == answer["status"]
    assert d.probability("q") is None
    assert d.choice("q") is None
    assert d.score("q") is None
    assert d.box("q") is None


def test_an_unknown_key_raises_key_error():
    with pytest.raises(KeyError):
        DecisionResponse.from_body(REPLY).probability("nope")


def test_a_body_without_answers_is_refused():
    with pytest.raises(SegmindError):
        DecisionResponse.from_body({"choices": []})


# ---- decide_sync (v1) --------------------------------------------------------


@respx.mock
def test_decide_sync_posts_the_body_to_v1(client):
    route = respx.post(f"{API_HOST}/v1/{SLUG}").mock(return_value=httpx.Response(200, json=REPLY))
    d = client.decide_sync(SLUG, state=REQUEST["state"], questions=REQUEST["questions"])
    assert json.loads(route.calls.last.request.content) == REQUEST
    assert d.choice("team") == "billing"


@respx.mock
def test_decide_sync_sends_media_and_options(client):
    route = respx.post(f"{API_HOST}/v1/{SLUG}").mock(return_value=httpx.Response(200, json=REPLY))
    client.decide_sync(
        SLUG,
        state="look",
        questions={"q": noul("Is there a cat?")},
        images="https://example.com/a.png",
        video=["https://example.com/v.mp4"],
        options={"routing": {"prefer": "latency"}},
    )
    sent = json.loads(route.calls.last.request.content)
    assert sent["images"] == ["https://example.com/a.png"]
    assert sent["video"] == ["https://example.com/v.mp4"]
    assert sent["options"] == {"routing": {"prefer": "latency"}}
    assert "audio" not in sent and "files" not in sent


@respx.mock
def test_decide_sync_surfaces_the_gateway_400(client):
    respx.post(f"{API_HOST}/v1/{SLUG}").mock(
        return_value=httpx.Response(400, json={"error": "questions.q.type: 'box' is not supported"})
    )
    with pytest.raises(SegmindError) as err:
        client.decide_sync(SLUG, state="x", questions={"q": box("Where?")})
    assert err.value.status == 400


def test_decide_refuses_an_empty_request_before_sending(client):
    with pytest.raises(SegmindError):
        client.decide_sync(SLUG, state="", questions={"q": noul("?")})
    with pytest.raises(SegmindError):
        client.decide_sync(SLUG, state="x", questions={})


# ---- decide / submit_decision (v2) -------------------------------------------


def _mock_v2(result_body):
    respx.post(f"{API_HOST}/v2/{SLUG}").mock(
        return_value=httpx.Response(
            200,
            json={
                "request_id": REQ_ID,
                "status": "QUEUED",
                "status_url": f"{API_HOST}/v2/requests/{REQ_ID}/status",
                "response_url": f"{API_HOST}/v2/requests/{REQ_ID}",
            },
        )
    )
    respx.get(f"{API_HOST}/v2/requests/{REQ_ID}/status").mock(
        return_value=httpx.Response(200, json={"status": "COMPLETED"})
    )
    respx.get(f"{API_HOST}/v2/requests/{REQ_ID}").mock(return_value=httpx.Response(200, json=result_body))


V2_RESULT = {"status": "COMPLETED", "model": SLUG, "output": json.dumps(REPLY), "metrics": {"cost": 2.1e-05}}


@respx.mock
def test_decide_is_async_and_decodes_the_v2_output(client):
    _mock_v2(V2_RESULT)
    d = client.decide(SLUG, state=REQUEST["state"], questions=REQUEST["questions"])
    assert d.probability("is_bug") == 0.24
    assert json.loads(respx.calls[0].request.content) == REQUEST


@respx.mock
def test_submit_decision_returns_a_handle(client):
    _mock_v2(V2_RESULT)
    job = client.submit_decision(SLUG, state="x", questions={"q": noul("?")})
    assert isinstance(job, AsyncDecisionJob)
    assert job.request_id == REQ_ID
    assert job.wait(timeout=5, interval=0.01).choice("team") == "billing"


@respx.mock
def test_an_already_decoded_v2_output_is_read_too(client):
    _mock_v2({**V2_RESULT, "output": REPLY})
    assert client.decide(SLUG, state="x", questions={"q": noul("?")}).choice("team") == "billing"


@respx.mock
def test_an_empty_v2_output_raises_instead_of_returning_no_answers(client):
    _mock_v2({**V2_RESULT, "output": ""})
    with pytest.raises(SegmindError) as err:
        client.decide(SLUG, state="x", questions={"q": noul("?")})
    assert "decide_sync" in str(err.value)


# ---- module-level surface ----------------------------------------------------


def test_module_level_verbs_and_types_are_exported():
    for name in ("decide", "decide_sync", "submit_decision", "decisions", "DecisionResponse", "AsyncDecisionJob"):
        assert hasattr(segmind, name)
        assert name in segmind.__all__
