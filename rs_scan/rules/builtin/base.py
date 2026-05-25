"""规则基类 - 简化 Rule Protocol 的实现。"""
from __future__ import annotations

from typing import Any, Optional

from rs_scan.features.schema import FeatureVector
from rs_scan.rules.types import RuleHit


class BaseRule:
    id: str = "base"
    weight: float = 0.5
    description: str = ""

    def applicable(self, fv: FeatureVector) -> bool:
        return True

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        raise NotImplementedError
