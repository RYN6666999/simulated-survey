"""面向設定檔（Profile）註冊表。

管理不同測試面向的提問模板、錨定句池、評估模式（single / funnel）與實測驗證狀態。
純邏輯層：不碰網路、不載入模型。
"""

from dataclasses import dataclass
from typing import Callable

from . import elicit
from .anchors_v2 import VALIDATED as OFFER_VALIDATED, all_anchor_texts as offer_anchors

AnchorTuple = tuple[str, int, str]


@dataclass
class Profile:
    """單一評估面向的設定檔。"""

    name: str
    label: str
    mode: str  # "single" 或 "funnel"
    validated: bool
    anchors: Callable[[], list[AnchorTuple]]
    build_prompt: Callable[..., str]
    build_followup_prompt: Callable[..., str]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("profile name 必須為非空字串")
        if self.mode not in ("single", "funnel"):
            raise ValueError(f"無效的 profile mode: {self.mode!r}（僅支援 'single' 或 'funnel'）")


_REGISTRY: dict[str, Profile] = {}


def register_profile(profile: Profile) -> Profile:
    """註冊一個 Profile；同名時以新註冊者覆蓋。"""
    name = getattr(profile, "name", None)
    mode = getattr(profile, "mode", None)
    if not isinstance(name, str) or not name:
        raise ValueError("profile name 必須為非空字串")
    if mode not in ("single", "funnel"):
        raise ValueError(f"無效的 profile mode: {mode!r}（僅支援 'single' 或 'funnel'）")
    _REGISTRY[name] = profile
    return profile


def get_profile(name: str = "offer") -> Profile:
    """依名稱取得已註冊的 Profile；找不到時拋出 ValueError。"""
    if not isinstance(name, str) or name not in _REGISTRY:
        available = ", ".join(sorted(_REGISTRY))
        raise ValueError(f"未知的 profile: {name!r}（可用：{available}）")
    return _REGISTRY[name]


def list_profiles() -> list[dict]:
    """列出所有已註冊 Profile 的摘要資訊（name, label, mode, validated）。"""
    return [
        {
            "name": p.name,
            "label": p.label,
            "mode": p.mode,
            "validated": p.validated,
        }
        for p in _REGISTRY.values()
    ]


def _offer_build_prompt(
    persona: dict, copy_text: str, context: str = "", **kwargs
) -> str:
    return elicit.build_prompt(persona, copy_text, context=context)


def _offer_build_followup_prompt(
    persona: dict, copy_text: str, utterance: str, context: str = "", **kwargs
) -> str:
    return elicit.build_followup_prompt(persona, copy_text, utterance, context=context)


register_profile(
    Profile(
        name="offer",
        label="商業提案／廣告文案",
        mode="single",
        validated=OFFER_VALIDATED,
        anchors=offer_anchors,
        build_prompt=_offer_build_prompt,
        build_followup_prompt=_offer_build_followup_prompt,
    )
)

# 自動載入內建面向設定檔，確保 list_profiles() / get_profile() 開箱可用
from . import profile_reels as _profile_reels  # noqa: E402, F401
from . import profile_workflow as _profile_workflow  # noqa: E402, F401
