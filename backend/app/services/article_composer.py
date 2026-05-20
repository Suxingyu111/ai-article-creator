from __future__ import annotations

from typing import Any

from app.ai.schemas import AssetPlacementResult, ComposedArticle, MarkdownSemanticBlock


class ArticleComposer:
    def compose(
        self,
        *,
        markdown: str,
        blocks: list[MarkdownSemanticBlock],
        placements: list[AssetPlacementResult],
    ) -> ComposedArticle:
        warnings: list[str] = []
        block_by_id = {block.block_id: block for block in blocks}
        sorted_placements = sorted(
            placements,
            key=lambda placement: block_by_id.get(
                placement.insert_after_block_id,
                block_by_id.get(placement.target_block_id),
            ).end_offset
            if block_by_id.get(placement.insert_after_block_id)
            or block_by_id.get(placement.target_block_id)
            else 10**9,
        )

        content = markdown
        offset_shift = 0
        inserted: list[AssetPlacementResult] = []
        for placement in sorted_placements:
            block = block_by_id.get(placement.insert_after_block_id) or block_by_id.get(
                placement.target_block_id
            )
            if block is None:
                warnings.append(f"placement_block_missing:{placement.slot_id}")
                continue
            if block.anchor_hash != placement.anchor_hash:
                warnings.append(f"placement_anchor_mismatch:{placement.slot_id}")
                continue
            insert_at = block.end_offset + offset_shift
            snippet = _asset_snippet(placement)
            content = f"{content[:insert_at]}\n\n{snippet}{content[insert_at:]}"
            offset_shift += len(snippet) + 2
            inserted.append(placement)

        return ComposedArticle(
            content_markdown=content,
            content_json={
                "type": "document",
                "blocks": _content_blocks(blocks=blocks, placements=inserted),
                "warnings": warnings,
            },
            warnings=warnings,
        )


def _asset_snippet(placement: AssetPlacementResult) -> str:
    return (
        "<!-- "
        f"asset-slot:{placement.slot_id} "
        f"asset-id:{placement.asset_id} "
        f"section:{placement.section_id} "
        f"block:{placement.target_block_id} "
        "-->\n"
        f"{placement.markdown}"
    )


def _content_blocks(
    *,
    blocks: list[MarkdownSemanticBlock],
    placements: list[AssetPlacementResult],
) -> list[dict[str, Any]]:
    placement_by_block: dict[str, list[AssetPlacementResult]] = {}
    for placement in placements:
        placement_by_block.setdefault(placement.insert_after_block_id, []).append(placement)

    result: list[dict[str, Any]] = []
    for block in blocks:
        result.append(
            {
                "type": block.block_type,
                "block_id": block.block_id,
                "section_id": block.section_id,
                "paragraph_index": block.paragraph_index,
                "text": block.text,
                "anchor_hash": block.anchor_hash,
            }
        )
        for placement in placement_by_block.get(block.block_id, []):
            result.append(
                {
                    "type": "image",
                    "asset_id": placement.asset_id,
                    "slot_id": placement.slot_id,
                    "section_id": placement.section_id,
                    "after_block_id": placement.insert_after_block_id,
                    "target_block_id": placement.target_block_id,
                    "paragraph_index": placement.paragraph_index,
                    "markdown": placement.markdown,
                    "placement_reason": placement.placement_reason,
                    "match_score": placement.match_score,
                }
            )
    return result
