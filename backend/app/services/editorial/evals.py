from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.ai.editorial_schemas import FinalEditorialQualityReport


class EditorialEvalRunner:
    def load_cases(self, path: str | Path) -> list[dict[str, Any]]:
        eval_path = Path(path)
        if not eval_path.exists():
            return []
        cases: list[dict[str, Any]] = []
        for line in eval_path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            cases.append(json.loads(stripped))
        return cases

    def score_final_report(self, report: FinalEditorialQualityReport) -> dict[str, Any]:
        return {
            "score": report.score,
            "passed": report.passed,
            "dimension_scores": report.dimension_scores,
            "blocking_issue_codes": report.blocking_issue_codes,
            "issue_codes": report.issue_codes,
        }
