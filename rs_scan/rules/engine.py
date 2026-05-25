"""遥感影像分类规则引擎。

输入: FeatureVector + KnowledgeBase
输出: ReasoningResult { category, confidence, reasons[], warnings[] }
"""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional

from rs_scan.features.schema import FeatureVector
from rs_scan.rules.types import ReasoningResult, Rule, RuleHit

logger = logging.getLogger(__name__)


class RuleEngine:
    def __init__(
        self,
        rules: List[Rule],
        kb: Any = None,
        *,
        ambiguity_margin: float = 0.15,
        min_confidence: float = 0.35,
        exclusivity_groups: Optional[List[List[str]]] = None,
    ):
        self.rules = list(rules)
        self.kb = kb
        self.ambiguity_margin = ambiguity_margin
        self.min_confidence = min_confidence
        # 互斥组: 同组内多个类别同时高分 → 触发 warning
        self.exclusivity_groups = exclusivity_groups or [
            ["SAR", "Multispectral", "Hyperspectral"],
            ["DEM", "Multispectral"],
            ["Index_Product", "Multispectral_Raw"],
        ]

    # ────────────────────── 入口 ──────────────────────

    def reason(self, fv: FeatureVector) -> ReasoningResult:
        scores: Dict[str, float] = defaultdict(float)
        total_applied_weight = 0.0
        reasons: List[Dict[str, Any]] = []
        warnings: List[str] = list(fv.diagnostics)

        for rule in self.rules:
            try:
                if not rule.applicable(fv):
                    continue
            except Exception as e:
                warnings.append(f"rule_applicable_failed:{rule.id}:{e}")
                continue

            try:
                hit = rule.evaluate(fv, self.kb)
            except Exception as e:
                warnings.append(f"rule_evaluate_failed:{rule.id}:{e}")
                continue

            if not hit:
                continue

            for cat, v in hit.votes.items():
                scores[cat] += v
            total_applied_weight += hit.weight
            reasons.append(
                {
                    "rule_id": hit.rule_id,
                    "weight": round(hit.weight, 4),
                    "votes": {k: round(v, 4) for k, v in hit.votes.items()},
                    "reason": hit.reason,
                    "evidence": hit.evidence,
                }
            )
            warnings.extend(hit.warnings)

        if not scores:
            return ReasoningResult(
                category="Unknown",
                confidence=0.0,
                reasons=reasons,
                warnings=warnings + ["no_rule_matched"],
                runner_ups=[],
                ambiguous=False,
                scores={},
            )

        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        top_cat, top_score = ranked[0]
        runner_score = ranked[1][1] if len(ranked) > 1 else 0.0

        # ── 后处理: Training_Sample 与物理属性的分层 ──
        # 双向保障:
        #   Case A: Training_Sample 是 top → 物理属性透传到 data_type
        #   Case B: 物理属性是 top 但 Training_Sample 也有分 → 强制交换
        data_type = ""
        physical_types = {"Multispectral", "Hyperspectral", "SAR", "SAR_SLC",
                          "DEM", "Thermal_LST", "VHR_Optical", "HR_Optical",
                          "MR_Optical", "Coarse_Resolution"}

        ts_score = scores.get("Training_Sample", 0)

        if top_cat == "Training_Sample":
            # Case A: Training_Sample 已是 top, 提取物理属性
            for pt in physical_types:
                if pt in scores and scores[pt] > 0:
                    data_type = pt
                    del scores[pt]
                    warnings.append(f"physical_type_transferred:{pt}→data_type")
                    break
        elif ts_score > 0:
            # Case B: 物理属性排第一但 Training_Sample 也有分 → 强制交换
            for pt in physical_types:
                if pt == top_cat and scores.get(pt, 0) > 0:
                    data_type = pt
                    del scores[pt]
                    # 保留 Training_Sample 的分数, 让它成为 top
                    warnings.append(f"physical_type_demoted:{pt}→data_type, Training_Sample→top")
                    break

        # 重新排名 (物理属性可能已被移除)
        if data_type:
            ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
            top_cat, top_score = ranked[0]
            runner_score = ranked[1][1] if len(ranked) > 1 else 0.0

        margin = (top_score - runner_score) / top_score if top_score > 0 else 0.0
        coverage = min(1.0, total_applied_weight / max(1e-6, self._target_weight_sum()))
        confidence = round(0.6 * margin + 0.4 * coverage, 4)

        ambiguous = margin < self.ambiguity_margin
        if ambiguous:
            warnings.append(
                f"ambiguous_top1_top2:margin={margin:.3f}<min={self.ambiguity_margin}"
            )
        if confidence < self.min_confidence:
            warnings.append(f"low_confidence:{confidence:.3f}<min={self.min_confidence}")

        # 互斥校验
        for group in self.exclusivity_groups:
            high = [(c, scores[c]) for c in group if scores.get(c, 0) > 0]
            high.sort(key=lambda x: x[1], reverse=True)
            if len(high) >= 2 and high[0][1] > 0 and high[1][1] / high[0][1] > 0.6:
                warnings.append(
                    f"mutually_exclusive_high:{high[0][0]}={high[0][1]:.2f}, "
                    f"{high[1][0]}={high[1][1]:.2f}"
                )

        return ReasoningResult(
            category=top_cat,
            confidence=confidence,
            reasons=reasons,
            warnings=warnings,
            runner_ups=[(c, round(s, 4)) for c, s in ranked[1:4]],
            ambiguous=ambiguous,
            scores={c: round(s, 4) for c, s in ranked},
            data_type=data_type,
        )

    def _target_weight_sum(self) -> float:
        total = sum(r.weight for r in self.rules)
        return total or 1.0
