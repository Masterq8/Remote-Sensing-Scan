"""KnowledgeBase 指纹匹配规则 / 文件名低权辅助规则。"""
from __future__ import annotations

from typing import Any, Optional

from rs_scan.features.schema import FeatureVector
from rs_scan.rules.builtin.base import BaseRule
from rs_scan.rules.types import RuleHit


class KBFingerprintRule(BaseRule):
    id = "KB_FINGERPRINT_MATCH"
    weight = 0.95
    description = "Match feature vector against KnowledgeBase product fingerprints"

    def applicable(self, fv: FeatureVector) -> bool:
        return True

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        if kb is None:
            return None
        try:
            matches = kb.match(fv)
        except Exception as e:
            return RuleHit(
                rule_id=self.id, weight=0.0, votes={},
                reason=f"kb_match_failed:{e}", evidence={},
                warnings=[f"kb_match_failed:{e}"],
            )
        if not matches:
            return None

        votes: dict = {}
        evidence = []
        for m in matches:
            for cat, v in m.votes.items():
                votes[cat] = max(votes.get(cat, 0.0), v)
            evidence.append(
                {
                    "product_id": m.product_id,
                    "matched_fields": m.matched_fields,
                    "score": m.score,
                }
            )

        # KB 命中越多/分数越高 → 实际权重越高 (但不超过 self.weight)
        best_score = max((m.score for m in matches), default=0.0)
        applied = self.weight * min(1.0, max(0.4, best_score))
        return RuleHit(
            rule_id=self.id,
            weight=applied,
            votes=votes,
            reason=f"matched {len(matches)} fingerprint(s) in KB",
            evidence={"matches": evidence[:5]},
        )


class FilenameHintRule(BaseRule):
    """文件名辅助规则。

    遥感卫星产品命名具有强信息价值，作为重要辅助特征。
    权重 0.35 - 与 GDAL 特征联合判断，不独立决定分类。
    """

    id = "FILENAME_HINT"
    weight = 0.35
    description = "Filename keyword hints for satellite/product recognition"

    _hint_to_votes = {
        "sentinel1": {"Sentinel1_Raw": 0.7, "SAR_Product": 0.5},
        "sentinel2": {"Sentinel2_Raw": 0.7, "Multispectral_Raw": 0.4},
        "landsat": {"Landsat_Raw": 0.7, "Multispectral_Raw": 0.3},
        "modis": {"MODIS_Raw": 0.7, "Coarse_Resolution": 0.3},
        "gaofen": {"Gaofen_Raw": 0.7, "VHR_Optical": 0.4},
        "ziyuan": {"Ziyuan_Raw": 0.6},
        "sar": {"SAR_Product": 0.5},
        "dem": {"DEM": 0.5},
        "ndvi": {"Index_Product": 0.5},
        "L1A": {"L1A_Raw": 0.5},
        "L1B": {"L1B_Raw": 0.5},
        "L1C": {"L1C_Raw": 0.5},
        "L2A": {"L2A_Product": 0.5},
    }

    def applicable(self, fv: FeatureVector) -> bool:
        return bool(fv.file_meta.filename_hint)

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        votes: dict = {}
        hits_used = []
        for hint in fv.file_meta.filename_hint:
            mapping = self._hint_to_votes.get(hint)
            if not mapping:
                continue
            hits_used.append(hint)
            for cat, v in mapping.items():
                votes[cat] = max(votes.get(cat, 0.0), v)
        if not votes:
            return None
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes=votes,
            reason=f"filename hint(s): {hits_used} (low-weight tiebreaker only)",
            evidence={"hints": hits_used},
            warnings=["filename_hint_used:auxiliary_feature"],
        )
