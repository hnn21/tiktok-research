import time
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

import httpx
import httpx2
from apify_client import ApifyClient
from google import genai
from google.genai import errors, types
from pydantic import BaseModel


@dataclass(frozen=True)
class ActorResult:
    status: str
    items: list[dict]
    usage_usd: float
    events: dict[str, int]


def save_mp4(url: str, target: Path, headers: dict[str, str]) -> None:
    if urlparse(url).scheme != "https":
        raise ValueError("Link tải video phải dùng https")
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    try:
        with httpx.stream(
            "GET", url, headers=headers, follow_redirects=True, timeout=120
        ) as response:
            response.raise_for_status()
            with part.open("wb") as f:
                for chunk in response.iter_bytes():
                    f.write(chunk)
        with part.open("rb") as f:
            if f.read(12)[4:8] != b"ftyp":
                raise ValueError("File tải về không phải MP4")
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)


class ApifyGateway:
    def __init__(self, token: str):
        self._client = ApifyClient(token)
        self._token = token

    def run(self, actor: str, run_input: dict, max_charge_usd: float) -> ActorResult:
        run = self._client.actor(actor).call(
            run_input=run_input,
            max_total_charge_usd=Decimal(str(round(max_charge_usd, 4))),
            logger=None,
        )
        if run is None:
            raise RuntimeError(f"Apify không trả về kết quả chạy của {actor}")
        items = list(self._client.dataset(run.default_dataset_id).iterate_items())
        return ActorResult(
            status=str(run.status),
            items=items,
            usage_usd=run.usage_total_usd or 0.0,
            events=dict(run.charged_event_counts or {}),
        )

    def fetch_file(self, url: str, target: Path) -> None:
        parsed = urlparse(url)
        # Chỉ gửi token cho đúng máy chủ Apify, không gửi cho CDN khác.
        headers = (
            {"Authorization": f"Bearer {self._token}"}
            if parsed.hostname == "api.apify.com"
            else {}
        )
        save_mp4(url, target, headers)


@dataclass(frozen=True)
class Generation:
    text: str
    input_tokens: int
    output_tokens: int


class TemporaryAIError(RuntimeError):
    """Gemini quá tải sau khi đã thử lại; để lần chạy sau."""


class GeminiGateway:
    def __init__(
        self,
        api_key: str,
        model: str,
        client=None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        # Thư viện mặc định chờ vô hạn, làm treo cả lượt quét.
        self._client = client or genai.Client(
            api_key=api_key, http_options=types.HttpOptions(timeout=180_000)
        )
        self._model = model
        self._sleep = sleep

    def _retry(self, call):
        for attempt in range(4):
            try:
                return call()
            except httpx2.TimeoutException as exc:
                # Không gọi lại ngay: Google có thể đã tính phí lần này.
                raise TemporaryAIError("Gemini trả lời quá lâu") from exc
            except errors.APIError as exc:
                if exc.code != 429 and exc.code < 500:
                    raise
                if attempt == 3:
                    raise TemporaryAIError(f"Gemini lỗi {exc.code}") from exc
                self._sleep(5 * 2**attempt)

    def generate(
        self, prompt: str, schema: type[BaseModel], video: Path | None = None
    ) -> Generation:
        uploaded = None
        try:
            contents: list = [prompt]
            if video is not None:
                uploaded = self._retry(
                    lambda: self._client.files.upload(
                        file=video, config={"mime_type": "video/mp4"}
                    )
                )
                contents = [self._wait_active(uploaded), prompt]
            response = self._retry(
                lambda: self._client.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json", response_schema=schema
                    ),
                )
            )
        finally:
            if uploaded is not None:
                try:
                    self._client.files.delete(name=uploaded.name)
                except (errors.APIError, httpx2.TimeoutException):
                    pass  # Kết quả vẫn dùng được; file tự hết hạn ở phía Google.
        usage = response.usage_metadata
        return Generation(
            text=response.text or "",
            input_tokens=(usage.prompt_token_count or 0) if usage else 0,
            output_tokens=(
                (usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0)
                if usage
                else 0
            ),
        )

    def _wait_active(self, uploaded):
        for _ in range(60):
            if uploaded.state == types.FileState.ACTIVE:
                return uploaded
            if uploaded.state == types.FileState.FAILED:
                raise ValueError("Gemini không xử lý được file video")
            self._sleep(2)
            name = uploaded.name
            uploaded = self._retry(lambda: self._client.files.get(name=name))
        raise TemporaryAIError("Gemini xử lý video quá lâu")
