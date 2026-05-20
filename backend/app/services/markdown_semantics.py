from __future__ import annotations

import hashlib
import re

from app.ai.schemas import BodyResult, MarkdownSemanticBlock

_WHITESPACE_RE = re.compile(r"\s+")


class MarkdownSemanticParser:
    def parse_body(self, body: BodyResult) -> list[MarkdownSemanticBlock]:
        blocks: list[MarkdownSemanticBlock] = []
        search_from = 0
        for section in body.sections:
            paragraphs = _section_paragraphs(section.markdown)
            paragraph_index = 0
            for paragraph in paragraphs:
                block_type = _block_type(paragraph)
                if block_type == "heading":
                    continue
                paragraph_index += 1 if block_type == "paragraph" else 0
                paragraph_no = paragraph_index if block_type == "paragraph" else None
                start_offset = body.full_markdown.find(paragraph, search_from)
                if start_offset < 0:
                    start_offset = body.full_markdown.find(paragraph)
                if start_offset < 0:
                    start_offset = 0
                end_offset = start_offset + len(paragraph)
                search_from = end_offset
                block_id = (
                    f"{section.section_id}_p{paragraph_no}"
                    if paragraph_no is not None
                    else f"{section.section_id}_{len(blocks) + 1}"
                )
                blocks.append(
                    MarkdownSemanticBlock(
                        block_id=block_id,
                        section_id=section.section_id,
                        section_title=section.title,
                        block_type=block_type,
                        paragraph_index=paragraph_no,
                        text=paragraph,
                        excerpt=_excerpt(paragraph),
                        anchor_hash=_anchor_hash(paragraph),
                        start_offset=start_offset,
                        end_offset=end_offset,
                        word_count=len(_normalize_text(paragraph)),
                    )
                )
        return blocks


def _section_paragraphs(markdown: str) -> list[str]:
    parts = re.split(r"\n\s*\n", markdown.strip())
    return [part.strip() for part in parts if part.strip()]


def _block_type(markdown_block: str) -> str:
    stripped = markdown_block.lstrip()
    if stripped.startswith("#"):
        return "heading"
    if stripped.startswith("```"):
        return "code"
    if stripped.startswith(">"):
        return "blockquote"
    if re.match(r"^([-*+]|\d+\.)\s+", stripped):
        return "list"
    if stripped.startswith("!["):
        return "image"
    return "paragraph"


def _anchor_hash(text: str) -> str:
    normalized = _normalize_text(text)
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:10]


def _normalize_text(text: str) -> str:
    return _WHITESPACE_RE.sub("", text.strip()).lower()


def _excerpt(text: str, *, limit: int = 180) -> str:
    compact = _WHITESPACE_RE.sub(" ", text.strip())
    return compact[:limit]
