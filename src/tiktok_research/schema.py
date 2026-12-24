from typing import Literal

from pydantic import BaseModel, Field

Hook = Literal[
    "nêu vấn đề", "câu hỏi", "kết quả trước", "gây tò mò", "tranh luận",
    "ưu đãi", "kể chuyện", "demo ngay", "khác",
]
Format = Literal[
    "review", "hướng dẫn", "trước/sau", "so sánh", "kể chuyện", "hỏi đáp",
    "unbox", "hài/tình huống", "cắt từ livestream", "khác",
]
CTA = Literal[
    "giỏ hàng", "bình luận", "theo dõi", "xem livestream", "tới cửa hàng",
    "không có", "khác",
]


class Segment(BaseModel):
    start_second: float
    end_second: float
    kind: Literal["vấn đề", "giải pháp", "demo", "bằng chứng", "ưu đãi", "CTA", "khác"]
    summary: str


class RiskFlag(BaseModel):
    second: float | None
    content: str
    reason: str


class VideoAnalysis(BaseModel):
    hook_speech: str
    hook_text: str
    hook_visual: str
    hook_type: Hook
    segments: list[Segment]
    format: Format
    talking_head: bool
    estimated_scenes: int
    audio: Literal["lời nói", "nhạc", "lời nói và nhạc", "khác"]
    products: list[str]
    main_benefits: list[str]
    offer: str = Field(description="Giá hoặc ưu đãi; chuỗi rỗng nếu không có")
    objections: list[str]
    cta: CTA
    risks: list[RiskFlag]
    confidence: Literal["cao", "trung bình", "thấp"]
    unclear: str = Field(description="Phần không nghe hoặc nhìn rõ; rỗng nếu không có")


class WatchReason(BaseModel):
    video_id: str
    reason: str


class Idea(BaseModel):
    hook: str
    scene: str
    message: str
    cta: str
    reference_video_ids: list[str]


class WeeklyBrief(BaseModel):
    highlights: list[str]
    watch_reasons: list[WatchReason]
    ideas: list[Idea]
