from __future__ import annotations

import re

from app.ai.editorial_schemas import ClaimItem, ClaimLedger
from app.ai.schemas import BodyResult

HIGH_RISK_DOMAINS = ("医学", "医疗", "法律", "金融", "投资", "政策", "监管", "药", "诊断")
ABSOLUTE_WORDS = ("所有", "一定", "永远", "完全", "必然", "绝对", "唯一", "100%")


class ClaimLedgerBuilder:
    def build(self, body: BodyResult) -> ClaimLedger:
        items: list[ClaimItem] = []
        for section in body.sections:
            for sentence in _sentences(section.markdown):
                risk, reason = _classify_claim(sentence)
                if risk is None:
                    continue
                claim_id = f"claim_{len(items) + 1}"
                items.append(
                    ClaimItem(
                        claim_id=claim_id,
                        section_id=section.section_id,
                        text=sentence,
                        risk_level=risk,
                        reason=reason,
                        source_required=risk in {"medium", "high"},
                        status="unresolved" if risk == "high" else "handled",
                        action="needs_source" if risk == "high" else "keep",
                    )
                )
        return _ledger(items)

    def check(self, ledger: ClaimLedger) -> ClaimLedger:
        handled: list[ClaimItem] = []
        for item in ledger.items:
            if item.risk_level == "high":
                action = "downgrade" if _should_downgrade(item.text) else "needs_source"
                handled.append(item.model_copy(update={"status": "handled", "action": action}))
                continue
            handled.append(item.model_copy(update={"status": "handled"}))
        return _ledger(handled)


def _classify_claim(sentence: str) -> tuple[str, str] | tuple[None, None]:
    text = sentence.strip()
    if not text:
        return None, None
    has_number = bool(re.search(r"(\d{4}年|\d+(?:\.\d+)?%|\d+(?:\.\d+)?倍)", text))
    has_domain = any(word in text for word in HIGH_RISK_DOMAINS)
    has_absolute = any(word in text for word in ABSOLUTE_WORDS)
    if has_domain and (has_absolute or has_number):
        return "high", "敏感领域中包含数字或绝对化判断"
    if has_number and has_absolute:
        return "high", "数字结论和绝对化表达需要来源或降调"
    if has_domain:
        return "medium", "敏感领域判断需要谨慎表述"
    if has_number:
        return "medium", "数字事实需要来源支持"
    if has_absolute:
        return "medium", "绝对化判断需要降调"
    return None, None


def _should_downgrade(text: str) -> bool:
    return any(word in text for word in ABSOLUTE_WORDS) or bool(
        re.search(r"(\d+(?:\.\d+)?%|\d+(?:\.\d+)?倍)", text)
    )


def _sentences(markdown: str) -> list[str]:
    text = re.sub(r"#+\s*", "", markdown)
    return [item.strip() for item in re.split(r"[。！？!?]\s*", text) if item.strip()]


def _ledger(items: list[ClaimItem]) -> ClaimLedger:
    high = [item for item in items if item.risk_level == "high"]
    unresolved = [item for item in high if item.status == "unresolved"]
    return ClaimLedger(
        items=items,
        high_risk_count=len(high),
        unresolved_high_risk_count=len(unresolved),
    )
