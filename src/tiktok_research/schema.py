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
Role = Literal[
    "hook", "vấn đề", "tình huống", "giới thiệu sản phẩm", "demo", "bằng chứng",
    "kết quả", "ưu đãi", "CTA", "khác",
]
Goal = Literal["Quảng bá", "Chuyển đổi"]
Pillar = Literal[
    "Kiến thức chăm sóc", "Review và trải nghiệm", "Giới thiệu sản phẩm", "Khuyến mãi",
    "Giải trí và bắt trend", "Câu chuyện thương hiệu", "Khác",
]
AngleGroup = Literal[
    "Nêu nỗi đau", "Sửa sai lầm", "Hướng dẫn cách làm", "Trải nghiệm thật", "So sánh lựa chọn",
    "Thành phần, kết cấu", "Kết quả trước sau", "Giá và ưu đãi", "Tình huống giải trí", "Khác",
]


class Scene(BaseModel):
    start_second: float
    end_second: float
    role: Role
    visual: str = Field(description="Người xem nhìn thấy gì")
    camera: str = Field(description="Cỡ cảnh và cách quay")
    speech: str = Field(description="Tóm ý lời nói; rỗng nếu không có")
    on_screen_text: str = Field(description="Chữ trên hình; rỗng nếu không có")
    purpose: str = Field(description="Cảnh này để làm gì với người xem")


class RiskFlag(BaseModel):
    level: Literal["không dùng", "cần đối chiếu"]
    second: float | None
    content: str
    reason: str


class VideoAnalysis(BaseModel):
    title: str = Field(description="Tên gợi nhớ, tối đa 8 từ")
    category: str
    goal: Goal
    content_pillar: Pillar
    content_angle_group: AngleGroup
    content_angle: str = Field(description="Góc khai thác riêng của video, một câu tối đa 15 từ")
    hook_type: Hook
    format: Format
    talking_head: bool
    estimated_cuts: int
    pacing: str
    audio: str
    scenes: list[Scene] = Field(min_length=1)
    products: list[str]
    main_benefits: list[str]
    offer: str = Field(description="Giá hoặc ưu đãi; chuỗi rỗng nếu không có")
    objections: list[str]
    cta: CTA
    lessons: list[str] = Field(description="2 đến 3 điều về cấu trúc nên học hoặc nên tránh")
    risks: list[RiskFlag]
    confidence: Literal["cao", "trung bình", "thấp"]
    unclear: str = Field(description="Phần không nghe hoặc nhìn rõ; rỗng nếu không có")


class ShootScene(BaseModel):
    start_second: float
    end_second: float
    role: Role
    shot: str
    speech: str
    on_screen_text: str


class ShootScript(BaseModel):
    title: str
    goal: Goal
    category: str
    why: str = Field(description="Vì sao đáng thử, dựa trên các video tham khảo")
    hook_b: str = Field(description="Câu hook thứ hai để quay bản so sánh")
    scenes: list[ShootScene] = Field(min_length=1)
    cta: str
    reference_video_ids: list[str]


class ScriptSet(BaseModel):
    scripts: list[ShootScript]
