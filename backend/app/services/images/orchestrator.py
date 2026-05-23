from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas import AssetPlacementResult, VisualAssetPlan, VisualSlotPlan
from app.core.config import Settings
from app.core.identifiers import new_prefixed_id
from app.models.articles import Article, ArticleRun
from app.models.assets import Asset
from app.models.billing import QuotaBalance, UserEntitlement
from app.models.users import User
from app.services.asset_selection import AssetSelector
from app.services.images.base import GeneratedAssetPayload, ImageServiceContext, StoredAsset
from app.services.images.parallel import ParallelAssetGenerator
from app.services.images.quality import VisionQualityGate, VisualQualityGate
from app.services.images.registry import ImageServiceRegistry, build_default_image_service_registry
from app.services.images.storage import build_asset_storage_service
from app.services.images.strategy import ImageServiceStrategy
from app.services.membership import MembershipPolicyService
from app.services.run_events import RunEventPublisher


@dataclass(frozen=True)
class GeneratedSlotAsset:
    slot: VisualSlotPlan
    payload: GeneratedAssetPayload
    stored: StoredAsset
    asset_id: str
    decision_reason: str
    fallback_chain: list[str]
    failures: list[dict[str, Any]]


def skipped_slot_asset_result(
    *,
    slot: VisualSlotPlan,
    reason: str,
    attempted_providers: list[str],
    failures: list[dict[str, Any]],
    best_failed_score: int | None = None,
) -> dict[str, Any]:
    score = int(best_failed_score or 0)
    return {
        "slot_id": slot.slot_id,
        "asset_id": f"skip_{slot.slot_id}",
        "provider": "skip_slot",
        "asset_type": "skipped",
        "storage_url": None,
        "source_url": None,
        "alt_text": slot.alt_text,
        "caption": slot.caption,
        "section_id": slot.section_id,
        "target_block_id": slot.target_block_id,
        "paragraph_index": slot.paragraph_index,
        "anchor_hash": slot.anchor_hash,
        "match_score": score,
        "selected_reason": "没有找到足够相关的图片，已跳过该配图槽。",
        "strategy_reason": reason,
        "metadata": {
            "action": "skip_slot",
            "skip_reason": reason,
            "user_visible_message": "该段落没有找到足够相关的图片，已跳过以避免错图。",
            "slot": {
                "slot_id": slot.slot_id,
                "section_id": slot.section_id,
                "target_block_id": slot.target_block_id,
                "paragraph_index": slot.paragraph_index,
                "anchor_hash": slot.anchor_hash,
                "visual_type": slot.visual_type,
                "visual_intent": slot.visual_intent,
                "paragraph_excerpt": slot.paragraph_excerpt,
                "image_role": slot.image_role or slot.provider_constraints.get("image_role"),
                "svg_allowed": slot.svg_allowed
                if slot.svg_allowed is not None
                else slot.provider_constraints.get("svg_allowed"),
            },
            "strategy": {
                "selected_provider": "skip_slot",
                "attempted_providers": attempted_providers,
                "failures": failures,
            },
            "candidate": {
                "match_score": score,
                "selected_reason": "所有候选低相关或不可用。",
            },
            "quality_gate": {
                "passed": False,
                "score": score,
                "reasons": ["低相关图片已跳过"],
                "action": "skip_slot",
                "vision": {
                    "passed": False,
                    "score": score,
                    "reasons": ["图片主体与段落实体不匹配或无可用候选"],
                    "required_entities_present": False,
                    "forbidden_entities_absent": True,
                    "story_role_match": False,
                    "generic_stock_risk": "high",
                    "watermark_or_text_risk": "low",
                    "action": "skip_slot",
                },
            },
        },
    }


def _max_asset_slots_for_run(run: ArticleRun, settings: Settings) -> int:
    limits = (run.input_json or {}).get("membership_limits")
    if isinstance(limits, dict):
        value = limits.get("max_asset_slots")
        if isinstance(value, int) and value > 0:
            return value
    return settings.max_asset_slots_per_article


def _usage_type_for_provider(provider: str) -> str | None:
    if provider in {"nano_banana", "openai_image"}:
        return "ai_image_generation"
    if provider in {"pexels", "unsplash", "pixabay", "openverse"}:
        return "stock_search"
    if provider in {"local_meme_template", "imgflip", "giphy", "bing_meme"}:
        return "meme_search"
    return None


class VisualAssetOrchestrator:
    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        events: RunEventPublisher,
        registry: ImageServiceRegistry | None = None,
        ai_client: object | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.events = events
        self.registry = registry or build_default_image_service_registry(
            settings=settings,
            ai_client=ai_client,
        )
        self.strategy = ImageServiceStrategy(settings=settings, registry=self.registry)
        self.selector = AssetSelector()
        self.quality_gate = VisualQualityGate()
        self.vision_gate = VisionQualityGate()
        self.storage = build_asset_storage_service(settings)

    async def generate_assets(
        self,
        *,
        run: ArticleRun,
        article: Article,
        asset_plan: VisualAssetPlan,
    ) -> tuple[list[dict[str, Any]], list[AssetPlacementResult]]:
        context = await self._context_for_run(run=run, article=article)
        results: list[dict[str, Any]] = []
        placements: list[AssetPlacementResult] = []
        used_source_urls: set[str] = set()
        max_asset_slots = _max_asset_slots_for_run(run, self.settings)
        slots = list(asset_plan.slots[:max_asset_slots])
        concurrency_limit = max(1, self.settings.asset_generation_max_concurrency)
        await self.events.publish(
            run_id=run.id,
            event="asset.parallel.started",
            data={"slot_count": len(slots), "concurrency_limit": concurrency_limit},
        )

        parallel_generator = ParallelAssetGenerator(concurrency_limit=concurrency_limit)
        source_lock = asyncio.Lock()

        async def generate_one(slot: VisualSlotPlan):
            return await self._generate_slot(
                run=run,
                article=article,
                slot=slot,
                context=context,
                used_source_urls=used_source_urls,
                source_lock=source_lock,
            )

        outcomes = await parallel_generator.generate_slots(slots=slots, generate_slot=generate_one)

        failed_count = 0
        for outcome in outcomes:
            slot = outcome.slot
            generated = outcome.result
            error = outcome.error
            if error is not None:
                failed_count += 1
                await self.events.publish(
                    run_id=run.id,
                    event="asset.slot.failed",
                    data={
                        "slot_id": slot.slot_id,
                        "error_code": getattr(error, "code", "asset_slot_failed"),
                        "error_message": str(error),
                    },
                )
                continue
            if generated is None:
                failed_count += 1
                await self.events.publish(
                    run_id=run.id,
                    event="asset.slot.failed",
                    data={"slot_id": slot.slot_id, "error_code": "asset_slot_skipped"},
                )
                continue
            if isinstance(generated, dict) and generated.get("provider") == "skip_slot":
                failed_count += 1
                results.append(generated)
                continue
            if isinstance(generated, GeneratedSlotAsset):
                result, placement, source_url = await self._persist_asset_and_placement(
                    run=run,
                    article=article,
                    slot=generated.slot,
                    payload=generated.payload,
                    stored=generated.stored,
                    asset_id=generated.asset_id,
                    decision_reason=generated.decision_reason,
                    fallback_chain=generated.fallback_chain,
                    failures=generated.failures,
                )
            else:
                result, placement, source_url = generated
            if source_url:
                used_source_urls.add(source_url)
            results.append(result)
            placements.append(placement)

        await self.events.publish(
            run_id=run.id,
            event="asset.parallel.completed",
            data={
                "slot_count": len(slots),
                "asset_count": len(results),
                "failed_count": failed_count,
                "concurrency_limit": concurrency_limit,
            },
        )

        await self.events.publish(
            run_id=run.id,
            event="asset.all_completed",
            data={
                "asset_count": len(results),
                "skipped_count": min(
                    len(asset_plan.slots),
                    max_asset_slots,
                )
                - len(results),
            },
        )
        return results, placements

    async def _generate_slot(
        self,
        *,
        run: ArticleRun,
        article: Article,
        slot: VisualSlotPlan,
        context: ImageServiceContext,
        used_source_urls: set[str],
        source_lock: asyncio.Lock,
    ) -> GeneratedSlotAsset | dict[str, Any] | None:
        decision = self.strategy.decide(slot=slot, context=context)
        await self.events.publish(
            run_id=run.id,
            event="asset.slot.started",
            data={
                "slot_id": slot.slot_id,
                "section_id": slot.section_id,
                "target_block_id": slot.target_block_id,
                "provider": decision.selected_provider,
            },
        )
        await self.events.publish(
            run_id=run.id,
            event="asset.strategy.decided",
            data={
                "slot_id": slot.slot_id,
                "selected_provider": decision.selected_provider,
                "fallback_chain": decision.fallback_chain,
                "reason": decision.reason,
                "skipped_providers": decision.skipped_providers,
            },
        )
        await self.events.publish(
            run_id=run.id,
            event="asset.policy.loaded",
            data={
                "slot_id": slot.slot_id,
                "visual_type": slot.visual_type,
                "fallback_chain": decision.fallback_chain,
            },
        )

        failures: list[dict[str, Any]] = []
        for attempt_index, provider in enumerate(decision.fallback_chain, start=1):
            active_slot = slot.model_copy(update={"provider_preference": [provider]})
            service = self.registry.get(provider)
            await self.events.publish(
                run_id=run.id,
                event="asset.provider.started",
                data={
                    "slot_id": slot.slot_id,
                    "provider": provider,
                    "attempt_index": attempt_index,
                },
            )
            try:
                candidates = await service.collect_candidates(slot=active_slot, context=context)
                await self.events.publish(
                    run_id=run.id,
                    event="asset.candidates.created",
                    data={
                        "slot_id": slot.slot_id,
                        "provider": provider,
                        "requested_provider": provider,
                        "count": len(candidates),
                    },
                )
                async with source_lock:
                    ranked = self.selector.rank_candidates(
                        slot=active_slot,
                        candidates=candidates,
                        used_source_urls=used_source_urls,
                    )
                    selected = ranked[0]
                    quality_result = self.quality_gate.check(
                        slot=active_slot,
                        selected=selected,
                        used_source_urls=used_source_urls,
                    )
                    if (
                        selected.assessment.passed
                        and quality_result.passed
                        and selected.candidate.source_url
                    ):
                        used_source_urls.add(selected.candidate.source_url)
                await self.events.publish(
                    run_id=run.id,
                    event="asset.candidates.scored",
                    data={
                        "slot_id": slot.slot_id,
                        "provider": provider,
                        "best_score": selected.assessment.final_score,
                        "passed": selected.assessment.passed,
                        "candidate_id": selected.candidate.candidate_id,
                    },
                )
                if not selected.assessment.passed:
                    failures.append({"provider": provider, "reason": "low_match_score"})
                    await self.events.publish(
                        run_id=run.id,
                        event="asset.candidate.rejected",
                        data={
                            "slot_id": slot.slot_id,
                            "provider": provider,
                            "candidate_id": selected.candidate.candidate_id,
                            "reason": selected.assessment.rejected_reason,
                        },
                    )
                    await self._publish_fallback(
                        run=run,
                        slot=slot,
                        provider=provider,
                        ranked_next=decision.fallback_chain[attempt_index:],
                    )
                    continue
                await self.events.publish(
                    run_id=run.id,
                    event="asset.quality.checked",
                    data={
                        "slot_id": slot.slot_id,
                        "provider": provider,
                        "candidate_id": selected.candidate.candidate_id,
                        **quality_result.model_dump(),
                    },
                )
                if self.settings.asset_quality_gate_enabled and not quality_result.passed:
                    failures.append(
                        {
                            "provider": provider,
                            "reason": f"quality_gate_{quality_result.action}",
                        }
                    )
                    await self.events.publish(
                        run_id=run.id,
                        event="asset.candidate.rejected",
                        data={
                            "slot_id": slot.slot_id,
                            "provider": provider,
                            "candidate_id": selected.candidate.candidate_id,
                            "reason": quality_result.reasons,
                        },
                    )
                    await self._publish_fallback(
                        run=run,
                        slot=slot,
                        provider=provider,
                        ranked_next=decision.fallback_chain[attempt_index:],
                    )
                    continue

                vision_result = self.vision_gate.check(slot=active_slot, selected=selected)
                await self.events.publish(
                    run_id=run.id,
                    event="asset.vision.checked",
                    data={
                        "slot_id": slot.slot_id,
                        "provider": provider,
                        "candidate_id": selected.candidate.candidate_id,
                        "story_role": active_slot.provider_constraints.get("story_role"),
                        **vision_result.model_dump(),
                    },
                )
                if (
                    self.settings.editorial_vision_check_enabled
                    and not vision_result.passed
                    and active_slot.visual_type in {"real_photo", "generated_image"}
                ):
                    failures.append(
                        {
                            "provider": provider,
                            "reason": f"vision_gate_{vision_result.action}",
                        }
                    )
                    await self.events.publish(
                        run_id=run.id,
                        event="asset.candidate.rejected",
                        data={
                            "slot_id": slot.slot_id,
                            "provider": provider,
                            "candidate_id": selected.candidate.candidate_id,
                            "reason": vision_result.reasons,
                        },
                    )
                    await self._publish_fallback(
                        run=run,
                        slot=slot,
                        provider=provider,
                        ranked_next=decision.fallback_chain[attempt_index:],
                    )
                    continue

                payload = await self._generate_first_available_payload(
                    service=service,
                    slot=active_slot,
                    ranked=ranked,
                    context=context,
                    run=run,
                    provider=provider,
                )
                payload.metadata["quality_gate"] = {
                    **quality_result.model_dump(),
                    "vision": vision_result.model_dump(),
                }
                asset_id = new_prefixed_id("asset")
                await self.events.publish(
                    run_id=run.id,
                    event="asset.storage.started",
                    data={
                        "slot_id": slot.slot_id,
                        "provider": provider,
                        "content_type": payload.content_type,
                    },
                )
                stored = await self.storage.store_payload(
                    payload=payload,
                    context=context,
                    slot=active_slot,
                    asset_id=asset_id,
                )
                await self.events.publish(
                    run_id=run.id,
                    event="asset.storage.completed",
                    data={
                        "slot_id": slot.slot_id,
                        "provider": provider,
                        "storage_backend": stored.storage_backend,
                        "storage_url": stored.storage_url,
                    },
                )
                return GeneratedSlotAsset(
                    slot=active_slot,
                    payload=payload,
                    stored=stored,
                    asset_id=asset_id,
                    decision_reason=decision.reason,
                    fallback_chain=decision.fallback_chain,
                    failures=failures,
                )
            except Exception as exc:
                failures.append({"provider": provider, "reason": type(exc).__name__})
                await self.events.publish(
                    run_id=run.id,
                    event="asset.provider.failed",
                    data={
                        "slot_id": slot.slot_id,
                        "provider": provider,
                        "error_code": type(exc).__name__,
                        "fallback_next": decision.fallback_chain[attempt_index:],
                    },
                )
                await self._publish_fallback(
                    run=run,
                    slot=slot,
                    provider=provider,
                    ranked_next=decision.fallback_chain[attempt_index:],
                )

        await self.events.publish(
            run_id=run.id,
            event="asset.slot.skipped",
            data={"slot_id": slot.slot_id, "reason": "all_providers_failed", "failures": failures},
        )
        attempted_providers = decision.fallback_chain or [
            str(item.get("provider"))
            for item in decision.skipped_providers
            if isinstance(item, dict) and item.get("provider")
        ]
        return skipped_slot_asset_result(
            slot=slot,
            reason="all_providers_failed",
            attempted_providers=attempted_providers,
            failures=failures or decision.skipped_providers,
        )

    async def _generate_first_available_payload(
        self,
        *,
        service: Any,
        slot: VisualSlotPlan,
        ranked: list[Any],
        context: ImageServiceContext,
        run: ArticleRun,
        provider: str,
    ) -> GeneratedAssetPayload:
        errors: list[str] = []
        for selected in ranked:
            try:
                payload = await service.generate_payload(
                    slot=slot,
                    selected=selected,
                    context=context,
                )
                if errors:
                    payload.metadata["persistence_fallback_errors"] = errors
                    await self.events.publish(
                        run_id=run.id,
                        event="asset.persistence.retried",
                        data={
                            "slot_id": slot.slot_id,
                            "provider": provider,
                            "selected_candidate_id": selected.candidate.candidate_id,
                            "error_count": len(errors),
                        },
                    )
                return payload
            except Exception as exc:
                errors.append(f"{selected.candidate.candidate_id}:{type(exc).__name__}")
        raise ValueError("all_candidates_failed")

    async def _persist_asset_and_placement(
        self,
        *,
        run: ArticleRun,
        article: Article,
        slot: VisualSlotPlan,
        payload: GeneratedAssetPayload,
        stored: StoredAsset,
        asset_id: str,
        decision_reason: str,
        fallback_chain: list[str],
        failures: list[dict[str, Any]],
    ) -> tuple[dict[str, Any], AssetPlacementResult, str | None]:
        match_score = int(payload.metadata.get("match_score", 0) or 0)
        selected_reason = payload.metadata.get("selected_reason")
        selected_candidate_id = payload.metadata.get("selected_candidate_id")
        candidate_count = int(payload.metadata.get("candidate_count", 1) or 1)
        provider_metadata = {
            "provider": payload.provider,
            "asset_type": payload.asset_type,
            "source_url": payload.source_url,
            "author_name": payload.author_name,
            "author_url": payload.author_url,
            "model": payload.metadata.get("model"),
            "mermaid_source": payload.metadata.get("mermaid_source"),
            "diagram_type": payload.metadata.get("diagram_type"),
            "render_options": payload.metadata.get("render_options"),
            "output_format": payload.metadata.get("output_format"),
            "icon_id": payload.metadata.get("icon_id"),
            "icon_prefix": payload.metadata.get("icon_prefix"),
            "icon_name": payload.metadata.get("icon_name"),
            "license_title": payload.metadata.get("license_title"),
            "license_url": payload.metadata.get("license_url"),
            "safe_search": payload.metadata.get("safe_search"),
            "meme_query": payload.metadata.get("meme_query"),
            "persistence_status": payload.metadata.get("persistence_status"),
        }
        metadata = {
            **payload.metadata,
            "slot_id": slot.slot_id,
            "section_id": slot.section_id,
            "target_block_id": slot.target_block_id,
            "paragraph_index": slot.paragraph_index,
            "anchor_hash": slot.anchor_hash,
            "placement_kind": slot.placement_kind,
            "insertion_rule": slot.insertion_rule,
            "alt_text": slot.alt_text,
            "caption": slot.caption,
            "slot": {
                "slot_id": slot.slot_id,
                "section_id": slot.section_id,
                "target_block_id": slot.target_block_id,
                "paragraph_index": slot.paragraph_index,
                "anchor_hash": slot.anchor_hash,
                "placement_kind": slot.placement_kind,
                "insertion_rule": slot.insertion_rule,
                "visual_type": slot.visual_type,
                "visual_intent": slot.visual_intent,
                "paragraph_excerpt": slot.paragraph_excerpt,
                "style_preset": slot.style_preset,
            },
            "strategy": {
                "selected_provider": payload.provider,
                "fallback_chain": fallback_chain,
                "decision_reason": decision_reason,
                "failures": failures,
            },
            "candidate": {
                "selected_candidate_id": selected_candidate_id,
                "candidate_count": candidate_count,
                "match_score": match_score,
                "selected_reason": selected_reason,
            },
            "provider": provider_metadata,
            "storage": stored.metadata,
            "policy": {
                "provider_policy_version": "v1",
                "fallback_policy_version": "v1",
                "selected_chain": fallback_chain,
                "failure_aware_actions": failures,
            },
            "attribution": payload.metadata.get("attribution")
            or {
                "provider": payload.provider,
                "source_url": payload.source_url,
                "author_name": payload.author_name,
                "author_url": payload.author_url,
                "license_title": payload.metadata.get("license_title"),
                "license_url": payload.metadata.get("license_url"),
                "attribution_required": False,
                "verification_status": "unknown",
            },
            "derivatives": {
                "original": {
                    "url": stored.storage_url,
                    "content_type": stored.content_type,
                    "size_bytes": stored.size_bytes,
                }
            },
            "quality_gate": payload.metadata.get("quality_gate"),
            "safety": {
                "sanitized": payload.content_type == "image/svg+xml",
                "risk_flags": payload.metadata.get("risk_flags", []),
                "safe_search": payload.metadata.get("safe_search"),
            },
        }
        asset = Asset(
            id=asset_id,
            user_id=run.user_id,
            article_id=article.id,
            run_id=run.id,
            provider=payload.provider,
            asset_type=payload.asset_type,
            title=slot.caption,
            prompt=slot.generation_prompt,
            source_url=payload.source_url,
            author_name=payload.author_name,
            author_url=payload.author_url,
            storage_url=stored.storage_url,
            metadata_json={
                **metadata,
                "parallel_generation": {
                    "concurrency_limit": self.settings.asset_generation_max_concurrency,
                    "slot_id": slot.slot_id,
                },
            },
        )
        self.session.add(asset)
        await self.session.flush()
        await self._record_asset_usage(run=run, provider=payload.provider, asset_id=asset.id)
        result = {
            "slot_id": slot.slot_id,
            "asset_id": asset.id,
            "provider": asset.provider,
            "asset_type": asset.asset_type,
            "storage_url": asset.storage_url,
            "source_url": asset.source_url,
            "alt_text": slot.alt_text,
            "caption": slot.caption,
            "section_id": slot.section_id,
            "target_block_id": slot.target_block_id,
            "paragraph_index": slot.paragraph_index,
            "anchor_hash": slot.anchor_hash,
            "match_score": match_score,
            "selected_reason": selected_reason,
            "strategy_reason": decision_reason,
            "storage_backend": stored.storage_backend,
            "metadata": metadata,
        }
        placement = AssetPlacementResult(
            slot_id=slot.slot_id,
            asset_id=asset.id,
            section_id=slot.section_id,
            target_block_id=slot.target_block_id,
            paragraph_index=slot.paragraph_index,
            anchor_hash=slot.anchor_hash,
            insert_after_block_id=slot.target_block_id,
            markdown=f"![{slot.alt_text}]({asset.storage_url})\n\n*{slot.caption}*",
            placement_reason=selected_reason or decision_reason,
            match_score=match_score,
        )
        await self.events.publish(run_id=run.id, event="asset.completed", data=result)
        await self.events.publish(
            run_id=run.id,
            event="asset.placement.completed",
            data={
                "asset_id": asset.id,
                "slot_id": slot.slot_id,
                "after_block_id": placement.insert_after_block_id,
                "paragraph_index": placement.paragraph_index,
            },
        )
        return result, placement, payload.source_url

    async def _record_asset_usage(self, *, run: ArticleRun, provider: str, asset_id: str) -> None:
        if self.settings.asset_provider_mock_mode:
            return
        usage_type = _usage_type_for_provider(provider)
        if usage_type is None:
            return
        user = await self.session.get(User, run.user_id)
        if user is None:
            return
        membership = MembershipPolicyService(session=self.session, settings=self.settings)
        await membership.consume_or_record_usage(
            user=user,
            usage_type=usage_type,
            amount=1,
            reason="asset_provider_generation",
            run_id=run.id,
            provider=provider,
            idempotency_key=f"asset:{asset_id}:{usage_type}",
            metadata={"asset_id": asset_id},
        )

    async def _context_for_run(self, *, run: ArticleRun, article: Article) -> ImageServiceContext:
        entitlements = set(
            (
                await self.session.execute(
                    select(UserEntitlement.lookup_key).where(
                        UserEntitlement.user_id == run.user_id,
                        UserEntitlement.enabled.is_(True),
                    )
                )
            ).scalars()
        )
        quota_rows = (
            await self.session.execute(
                select(QuotaBalance.quota_type, QuotaBalance.remaining_value).where(
                    QuotaBalance.user_id == run.user_id,
                )
            )
        ).all()
        quota_snapshot = {quota_type: remaining_value for quota_type, remaining_value in quota_rows}
        if self.settings.asset_provider_mock_mode:
            entitlements.update(
                {
                    "pexels_search",
                    "nano_banana",
                    "ai_image_generation",
                    "mermaid",
                    "iconify",
                    "meme_search",
                    "stock_search",
                    "unsplash_search",
                    "pixabay_search",
                    "openverse_search",
                    "openai_image",
                    "local_meme_template",
                    "imgflip",
                    "giphy",
                    "svg",
                }
            )
        membership_payload = run.input_json.get("membership")
        unlimited_usage = (
            isinstance(membership_payload, dict)
            and bool(membership_payload.get("unlimited_usage"))
        )
        user_plan = str(run.input_json.get("plan") or "free")
        if user_plan in {"vip", "premium", "pro"}:
            entitlements.update(
                {
                    "pexels_search",
                    "nano_banana",
                    "ai_image_generation",
                    "mermaid",
                    "iconify",
                    "meme_search",
                    "stock_search",
                    "unsplash_search",
                    "pixabay_search",
                    "openverse_search",
                    "openai_image",
                    "local_meme_template",
                    "imgflip",
                    "giphy",
                    "svg",
                    "basic_image_sources",
                }
            )
        return ImageServiceContext(
            run_id=run.id,
            article_id=article.id,
            user_id=run.user_id,
            target_platform=str(run.input_json.get("target_platform") or "wechat_longform"),
            user_plan=user_plan,
            entitlements=entitlements,
            quota_snapshot=quota_snapshot,
            unlimited_usage=unlimited_usage,
        )

    async def _publish_fallback(
        self,
        *,
        run: ArticleRun,
        slot: VisualSlotPlan,
        provider: str,
        ranked_next: list[str],
    ) -> None:
        if not ranked_next:
            return
        await self.events.publish(
            run_id=run.id,
            event="asset.provider.fallback",
            data={
                "slot_id": slot.slot_id,
                "from_provider": provider,
                "to_provider": ranked_next[0],
            },
        )
