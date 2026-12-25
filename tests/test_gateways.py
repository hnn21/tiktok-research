from types import SimpleNamespace

import httpx
import httpx2
import pytest
from google.genai import errors, types

from tiktok_research import gateways
from tiktok_research.gateways import ApifyGateway, GeminiGateway, TemporaryAIError
from tiktok_research.probe import ProbeAnswer, missing_fields


class FakeModels:
    def __init__(self, failures):
        self.failures = failures
        self.calls = 0

    def generate_content(self, **kwargs):
        self.calls += 1
        if self.calls <= self.failures:
            raise errors.ServerError(503, {"error": {"message": "busy"}})
        return SimpleNamespace(
            text="{}",
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=10, candidates_token_count=2, thoughts_token_count=3
            ),
        )


def test_gemini_retries_and_counts_thinking_tokens():
    models, waits = FakeModels(3), []
    gateway = GeminiGateway("x", "m", SimpleNamespace(models=models), waits.append)
    result = gateway.generate("p", ProbeAnswer)
    assert (result.input_tokens, result.output_tokens) == (10, 5)
    assert waits == [5, 10, 20]


def test_gemini_gives_up_after_three_retries():
    gateway = GeminiGateway("x", "m", SimpleNamespace(models=FakeModels(9)), lambda _: None)
    with pytest.raises(TemporaryAIError):
        gateway.generate("p", ProbeAnswer)


def fake_stream(seen, body):
    transport = httpx.MockTransport(
        lambda request: seen.append(request) or httpx.Response(200, content=body)
    )
    return lambda *args, **kwargs: httpx.Client(transport=transport).stream(
        *args, headers=kwargs["headers"]
    )


@pytest.mark.parametrize(
    ("url", "sends_token"),
    [("https://api.apify.com/a", True), ("https://api.apify.com.evil.test/a", False)],
)
def test_token_only_goes_to_apify(monkeypatch, tmp_path, url, sends_token):
    seen = []
    monkeypatch.setattr(gateways.httpx, "stream", fake_stream(seen, b"\0\0\0\x18ftypmp42"))
    ApifyGateway("secret").fetch_file(url, tmp_path / "v.mp4")
    assert ("authorization" in seen[0].headers) is sends_token
    assert (tmp_path / "v.mp4").exists()


def test_rejects_file_that_is_not_mp4(monkeypatch, tmp_path):
    monkeypatch.setattr(gateways.httpx, "stream", fake_stream([], b"<html>blocked</html>"))
    with pytest.raises(ValueError, match="MP4"):
        ApifyGateway("secret").fetch_file("https://x.test/a", tmp_path / "v.mp4")
    assert list(tmp_path.iterdir()) == []


def test_probe_reports_missing_nested_field():
    missing = missing_fields([{"id": "1", "authorMeta": {"name": "a"}}])
    assert "authorMeta.name" not in missing
    assert "videoMeta.duration" in missing


def test_gemini_client_has_a_time_limit(monkeypatch):
    seen = {}
    monkeypatch.setattr(gateways.genai, "Client", lambda **kwargs: seen.update(kwargs))
    GeminiGateway("x", "m")
    assert seen["http_options"].timeout == 180_000


def test_gemini_timeout_is_left_for_the_next_run():
    calls = []

    def hang(**kwargs):
        calls.append(1)
        raise httpx2.ReadTimeout("chậm")

    client = SimpleNamespace(models=SimpleNamespace(generate_content=hang))
    with pytest.raises(TemporaryAIError):
        GeminiGateway("x", "m", client, lambda _: None).generate("p", ProbeAnswer)
    assert len(calls) == 1


def test_slow_cleanup_does_not_lose_paid_result(tmp_path):
    def slow(**kwargs):
        raise httpx2.ReadTimeout("chậm")

    file = SimpleNamespace(state=types.FileState.ACTIVE, name="f")
    files = SimpleNamespace(upload=lambda **kwargs: file, delete=slow)
    client = SimpleNamespace(models=FakeModels(0), files=files)
    result = GeminiGateway("x", "m", client).generate("p", ProbeAnswer, tmp_path / "a.mp4")
    assert result.input_tokens == 10
