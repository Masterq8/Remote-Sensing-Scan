"""空间/投影/分辨率相关规则。"""
from __future__ import annotations

from typing import Any, Optional

from rs_scan.features.schema import FeatureVector
from rs_scan.rules.builtin.base import BaseRule
from rs_scan.rules.types import RuleHit


class SinusoidalProjectionRule(BaseRule):
    id = "PROJ_SINUSOIDAL"
    weight = 0.85
    description = "Sinusoidal projection is a strong MODIS indicator"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.projection.is_sinusoidal

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"MODIS_class": 1.0, "Multispectral": 0.3},
            reason="Sinusoidal projection (MODIS/VIIRS family)",
            evidence={"projection": fv.projection.projection_name},
        )


class PolarProjectionRule(BaseRule):
    id = "PROJ_POLAR"
    weight = 0.7
    description = "Polar Stereographic suggests polar product"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.projection.is_polar

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"Polar_Product": 1.0},
            reason="Polar Stereographic projection",
            evidence={"projection": fv.projection.projection_name},
        )


class VHRResolutionRule(BaseRule):
    id = "RES_VHR"
    weight = 0.45
    description = "Very High Resolution: pixel ≤ 1m"

    def applicable(self, fv: FeatureVector) -> bool:
        px = fv.spatial.pixel_size_x_m
        return px is not None and 0 < px <= 1.0

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        px = fv.spatial.pixel_size_x_m
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"VHR_Optical": 0.8},
            reason=f"VHR pixel size {px}m",
            evidence={"pixel_size_m": px},
        )


class HRResolutionRule(BaseRule):
    id = "RES_HR"
    weight = 0.4
    description = "High Resolution: 1m < pixel ≤ 10m"

    def applicable(self, fv: FeatureVector) -> bool:
        px = fv.spatial.pixel_size_x_m
        return px is not None and 1.0 < px <= 10.0

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        px = fv.spatial.pixel_size_x_m
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"HR_Optical": 0.7, "Sentinel2_class": 0.3},
            reason=f"HR pixel size {px}m",
            evidence={"pixel_size_m": px},
        )


class MRResolutionRule(BaseRule):
    id = "RES_MR"
    weight = 0.4
    description = "Medium Resolution: 10–60m"

    def applicable(self, fv: FeatureVector) -> bool:
        px = fv.spatial.pixel_size_x_m
        return px is not None and 10.0 < px <= 60.0

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        px = fv.spatial.pixel_size_x_m
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"Landsat_class": 0.7, "MR_Optical": 0.6},
            reason=f"MR pixel size {px}m",
            evidence={"pixel_size_m": px},
        )


class CoarseResolutionRule(BaseRule):
    id = "RES_COARSE"
    weight = 0.5
    description = "Coarse Resolution: ≥ 250m"

    def applicable(self, fv: FeatureVector) -> bool:
        px = fv.spatial.pixel_size_x_m
        return px is not None and px >= 250.0

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        px = fv.spatial.pixel_size_x_m
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"MODIS_class": 0.6, "Global_Product": 0.5, "Coarse_Resolution": 0.8},
            reason=f"coarse pixel size {px}m",
            evidence={"pixel_size_m": px},
        )


class GlobalExtentRule(BaseRule):
    id = "EXTENT_GLOBAL"
    weight = 0.6
    description = "Continental/global spatial extent"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.spatial.extent_span_km is not None

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        span = fv.spatial.extent_span_km
        if span is None:
            return None
        if span >= 10000:
            return RuleHit(
                rule_id=self.id,
                weight=self.weight,
                votes={"Global_Product": 1.0, "Mosaic_Product": 0.5},
                reason=f"global span {span:.0f} km",
                evidence={"span_km": span},
            )
        if span >= 2000:
            return RuleHit(
                rule_id=self.id,
                weight=self.weight * 0.7,
                votes={"Continental_Product": 0.8},
                reason=f"continental span {span:.0f} km",
                evidence={"span_km": span},
            )
        return None
