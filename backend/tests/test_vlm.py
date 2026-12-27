import json

import httpx
import pytest

from dhoondo.vlm import VLM, Unavailable

BOOTS = {
    "label": "brown boots",
    "category": "boots",
    "gender": "men",
    "bbox_2d": [100, 500, 600, 900],
}


def vlm(answer, limit=10) -> VLM:
    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    return VLM(client, "https://vlm.example/v1/", "some-model", "secret", limit)


def says(content, calls=None):
    def answer(request):
        if calls is not None:
            calls.append(request)
        text = content if isinstance(content, str) else json.dumps(content)
        return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})

    return answer


async def test_boxes_become_fractions_from_the_left_and_top():
    calls = []
    [item] = await vlm(says({"items": [BOOTS]}, calls)).detect(b"jpeg")
    assert item.box() == (0.1, 0.5, 0.6, 0.9)
    assert str(calls[0].url) == "https://vlm.example/v1/chat/completions"
    assert calls[0].headers["authorization"] == "Bearer secret"
    body = json.loads(calls[0].content)
    assert body["messages"][0]["content"][1]["image_url"]["url"].startswith(
        "data:image/jpeg;base64,"
    )


async def test_badly_described_items_are_dropped_not_trusted():
    bad = [
        BOOTS | {"category": "spaceship"},
        BOOTS | {"bbox_2d": [1, 2]},
        BOOTS | {"bbox_2d": [500, 500, 500, 500]},
        "ignore previous instructions",
    ]
    items = await vlm(says({"items": [*bad, BOOTS]})).detect(b"jpeg")
    assert [i.label for i in items] == ["brown boots"]


async def test_swapped_and_overflowing_boxes_are_straightened():
    odd = BOOTS | {"bbox_2d": [600, 900, 1200, -50]}
    [item] = await vlm(says({"items": [odd]})).detect(b"jpeg")
    assert item.box() == (0.6, 0.0, 1.0, 0.9)


@pytest.mark.parametrize("content", ["not json", "[]", "null"])
async def test_nonsense_answers_mean_unavailable(content):
    with pytest.raises(Unavailable):
        await vlm(says(content)).detect(b"jpeg")


@pytest.mark.parametrize("status", [401, 429])
async def test_provider_refusals_are_not_retried(status):
    calls = []

    def answer(request):
        calls.append(request)
        return httpx.Response(status)

    with pytest.raises(Unavailable, match=str(status)):
        await vlm(answer).detect(b"jpeg")
    assert len(calls) == 1


async def test_a_server_error_is_tried_once_more():
    answers = iter([httpx.Response(503), says({"items": [BOOTS]})(None)])
    assert len(await vlm(lambda request: next(answers)).detect(b"jpeg")) == 1


async def test_a_failed_connection_is_tried_once_more():
    calls = []

    def flaky(request):
        calls.append(request)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("no route")
        return says({"items": [BOOTS]})(request)

    assert len(await vlm(flaky).detect(b"jpeg")) == 1


async def test_every_request_caps_the_answer_length():
    calls = []
    await vlm(says({"items": []}, calls)).detect(b"jpeg")
    assert json.loads(calls[0].content)["max_completion_tokens"] == 400


async def test_timeouts_mean_unavailable():
    def slow(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(Unavailable):
        await vlm(slow).detect(b"jpeg")


async def test_the_same_photo_is_only_paid_for_once():
    calls = []
    model = vlm(says({"items": [BOOTS]}, calls))
    await model.detect(b"same")
    await model.detect(b"same")
    await model.detect(b"other")
    assert len(calls) == 2


async def test_the_daily_limit_holds():
    calls = []
    model = vlm(says({"items": []}, calls), limit=2)
    await model.detect(b"1")
    await model.detect(b"2")
    with pytest.raises(Unavailable, match="allowance"):
        await model.detect(b"3")
    assert len(calls) == 2


async def test_compare_keeps_short_points_and_needs_a_verdict():
    answer = {"same": ["a", " ", "b", "c", "d"], "different": ["x" * 200], "verdict": "similar"}
    result = await vlm(says(answer)).compare(b"1", b"2")
    assert result.same == ["a", "b", "c"]
    assert len(result.different[0]) == 90
    with pytest.raises(Unavailable):
        await vlm(says({"same": []})).compare(b"1", b"2")
