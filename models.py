"""Queue item model shared by the batch window and settings dialog."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import os

from i18n import tr
from print_options import PrintOptions


def parse_page_range(spec: str, count: int) -> list[int]:
    """1-based page range such as '1-3,5' -> [0,1,2,4]."""
    text = spec.translate(str.maketrans({"，": ",", "；": ",", ";": ",", "\u3000": " "})).strip()
    if not text:
        raise ValueError(tr("请输入页码范围，例如 1-3,5"))
    if count < 1:
        raise ValueError(tr("文档没有页面"))
    result: list[int] = []
    for raw in text.split(","):
        part = raw.strip()
        if not part:
            continue
        try:
            if "-" in part:
                start_text, stop_text = part.split("-", 1)
                start, stop = int(start_text.strip()), int(stop_text.strip())
            else:
                start = stop = int(part)
        except ValueError as exc:
            raise ValueError(tr("无法识别页码「{p0}」", p0=part)) from exc
        if start < 1 or stop < 1 or start > count or stop > count:
            raise ValueError(tr("页码 {p0}-{p1} 超出当前 1～{p2} 页", p0=start, p1=stop, p2=count))
        if start > stop:
            raise ValueError(tr("页码范围 {p0}-{p1} 无效", p0=start, p1=stop))
        result.extend(range(start - 1, stop))
    if not result:
        raise ValueError(tr("请输入页码范围，例如 1-3,5"))
    return result


STATUS_TEXT = {
    "pending": "待打印",
    "waiting": "等待打印",
    "printing": "正在打印",
    "done": "已发送",
    "failed": "失败",
    "cancelled": "已取消",
    "restricted": "打印受限",
    "invalid": "页码无效",
}


@dataclass
class DocumentItem:
    path: str
    kind: str
    pdf_path: str
    page_count: int
    page_sizes: list[tuple[float, float]]
    range_text: str
    copies: int = 1
    options: PrintOptions = field(default_factory=PrintOptions)
    selected: bool = True
    state: str = "pending"
    indices: list[int] = field(default_factory=list)
    range_error: str = ""
    restriction: str = ""
    converted: bool = False
    password: str = ""
    profile_name: str = ""

    def __post_init__(self) -> None:
        self.apply_range(self.range_text)
        self.options = replace(self.options, page_indices=list(self.indices), copies=self.copies)

    @property
    def name(self) -> str:
        return os.path.basename(self.path)

    @property
    def status_text(self) -> str:
        return tr(STATUS_TEXT.get(self.state, "待打印"))

    def apply_range(self, text: str) -> bool:
        self.range_text = text
        try:
            self.indices = parse_page_range(text, self.page_count) if self.page_count else []
            self.range_error = ""
        except ValueError as exc:
            self.indices = []
            self.range_error = str(exc)
        return not self.range_error

    def reset_for_retry(self) -> None:
        if self.restriction:
            self.state = "restricted"
        elif self.range_error:
            self.state = "invalid"
        elif self.state in ("done", "failed", "cancelled", "waiting"):
            self.state = "pending"
