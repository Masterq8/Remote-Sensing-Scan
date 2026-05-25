"""规则引擎数据契约。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Tuple, runtime_checkable

from rs_scan.features.schema import FeatureVector


@dataclass
class RuleHit:
    rule_id: str
    weight: float
    votes: Dict[str, float]
    reason: str
    warnings: List[str] = field(default_factory=list)
    evidence: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ReasoningResult:
    category: str                          # 业务分类（生产阶段）如 Training_Sample
    confidence: float
    reasons: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    runner_ups: List[Tuple[str, float]] = field(default_factory=list)
    ambiguous: bool = False
    scores: Dict[str, float] = field(default_factory=dict)
    data_type: str = ""                    # 物理属性标签 如 Multispectral/SAR/DEM

    def to_dict(self) -> Dict[str, Any]:
        return {
            "category": self.category,
            "confidence": self.confidence,
            "reasons": self.reasons,
            "warnings": self.warnings,
            "runner_ups": [list(x) for x in self.runner_ups],
            "ambiguous": self.ambiguous,
            "scores": self.scores,
            "data_type": self.data_type,
        }


@runtime_checkable
class Rule(Protocol):
    id: str
    weight: float
    description: str

    def applicable(self, fv: FeatureVector) -> bool: ...

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]: ...
