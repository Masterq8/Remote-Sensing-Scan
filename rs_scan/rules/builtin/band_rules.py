"""波段相关规则: 数据类型 / 波段数 / 数值范围。"""
from __future__ import annotations

from typing import Any, Optional

from rs_scan.features.schema import FeatureVector
from rs_scan.rules.builtin.base import BaseRule
from rs_scan.rules.types import RuleHit


class ComplexDtypeRule(BaseRule):
    """复数数据类型 → SAR SLC 强证据。"""

    id = "BAND_DTYPE_COMPLEX"
    weight = 0.95
    description = "Complex pixel type indicates SAR SLC product"

    def applicable(self, fv: FeatureVector) -> bool:
        return bool(fv.bands)

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        complex_types = [d for d in fv.dtype_set() if d.startswith("C")]
        if not complex_types:
            return None
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"SAR_SLC": 1.0, "SAR": 0.6},
            reason=f"complex pixel dtype detected: {sorted(complex_types)}",
            evidence={"dtypes": sorted(complex_types)},
        )


class HyperspectralBandRule(BaseRule):
    id = "BAND_COUNT_HYPER"
    weight = 0.9
    description = "Hyperspectral if band count is very high and dtype consistent"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.raster.get("band_count", 0) >= 30

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        n = fv.raster.get("band_count", 0)
        dtypes = fv.dtype_set()
        if n < 60:
            return None
        # 统一数据类型 + 普遍无 color_interp 是高光谱典型特征
        consistent = len(dtypes) == 1
        score = 1.0 if consistent else 0.6
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"Hyperspectral": score},
            reason=f"high band count ({n}) with {'consistent' if consistent else 'mixed'} dtype",
            evidence={"band_count": n, "dtypes": sorted(dtypes)},
        )


class MultispectralBandRule(BaseRule):
    id = "BAND_COUNT_MS"
    weight = 0.6
    description = "Typical multispectral band count range"

    def applicable(self, fv: FeatureVector) -> bool:
        n = fv.raster.get("band_count", 0)
        return 4 <= n <= 20

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        n = fv.raster.get("band_count", 0)
        dtypes = fv.dtype_set()
        # 复数类型已被复数规则处理,这里跳过
        if any(d.startswith("C") for d in dtypes):
            return None
        # 常见多光谱: UInt16/Int16/Byte/Float32
        ms_friendly = {"Byte", "UInt16", "Int16", "UInt32", "Int32", "Float32"}
        if not (dtypes & ms_friendly):
            return None
        score = 1.0 if 4 <= n <= 13 else 0.7
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"Multispectral": score},
            reason=f"band count {n} matches multispectral typical range",
            evidence={"band_count": n, "dtypes": sorted(dtypes)},
        )


class SingleBandThermalRule(BaseRule):
    """单波段 Float32, 数值在 200-340 K 区间 → 热红外/LST。"""

    id = "STATS_THERMAL_RANGE"
    weight = 0.7
    description = "Single Float32 band with values in Kelvin range"

    def applicable(self, fv: FeatureVector) -> bool:
        return len(fv.bands) == 1 and fv.bands[0].data_type in ("Float32", "Float64")

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        b = fv.bands[0]
        if b.stats_min is None or b.stats_max is None:
            return None
        
        # S1-RS-005: 检查 NoData 是否污染了统计
        nodata_value = None
        if fv.nodata_summary and 0 in fv.nodata_summary:
            nodata_value = fv.nodata_summary[0]
        
        if nodata_value is not None:
            # 如果 NoData 值在统计中，可能污染了数据
            if abs(b.stats_min - nodata_value) < 1e-6 or abs(b.stats_max - nodata_value) < 1e-6:
                # 统计被 NoData 污染，降低权重
                return RuleHit(
                    rule_id=self.id,
                    weight=0.2,  # 严重降权
                    votes={},
                    reason=f"stats possibly contaminated by NoData ({nodata_value})",
                    warnings=[f"thermal_stats_unreliable:nodata_present"],
                )
        
        # 排除明显的反射率 (0~1) / NDVI (-1~1)
        if not (180 <= b.stats_min <= 360 and 180 <= b.stats_max <= 360):
            return None
        weight = self.weight * (0.7 if b.stats_approximate else 1.0)
        return RuleHit(
            rule_id=self.id,
            weight=weight,
            votes={"Thermal_LST": 1.0},
            reason=f"single Float32 band, stats in Kelvin range ({b.stats_min:.1f}, {b.stats_max:.1f})",
            evidence={"min": b.stats_min, "max": b.stats_max, "approx": b.stats_approximate},
        )


class IndexProductRule(BaseRule):
    """单波段 Float32, 数值落在 [-1, 1] → 指数产品 (NDVI/EVI 等)。"""

    id = "STATS_INDEX_RANGE"
    weight = 0.7
    description = "Single Float32 band with values in [-1, 1] indicates index product"

    def applicable(self, fv: FeatureVector) -> bool:
        return len(fv.bands) == 1 and fv.bands[0].data_type in ("Float32", "Float64", "Int16")

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        b = fv.bands[0]
        if b.stats_min is None or b.stats_max is None:
            return None
        # Int16 缩放到 -10000..10000 也很常见; 但要求 min 也明显为负,
        # 否则会与 DEM (min≈0, max=数千) 混淆
        if b.data_type == "Int16":
            if not (-12000 <= b.stats_min <= -1000 and 1000 <= b.stats_max <= 12000):
                return None
        else:
            if not (-1.5 <= b.stats_min and b.stats_max <= 1.5):
                return None
            if abs(b.stats_max - b.stats_min) < 0.05:
                return None
        weight = self.weight * (0.7 if b.stats_approximate else 1.0)
        return RuleHit(
            rule_id=self.id,
            weight=weight,
            votes={"Index_Product": 1.0},
            reason=f"single band with index-like value range ({b.stats_min}, {b.stats_max})",
            evidence={"min": b.stats_min, "max": b.stats_max, "dtype": b.data_type},
        )


class DEMSingleBandRule(BaseRule):
    """单波段 Int16/Float32, 数值范围跨越正负且与高程一致。"""

    id = "STATS_DEM_RANGE"
    weight = 0.65
    description = "Single elevation-like band suggests DEM"

    def applicable(self, fv: FeatureVector) -> bool:
        return len(fv.bands) == 1 and fv.bands[0].data_type in ("Int16", "Int32", "Float32")

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        b = fv.bands[0]
        if b.stats_min is None or b.stats_max is None:
            return None
        # DEM 高程范围: 海平面以下 ~ 9000m
        if not (-500 <= b.stats_min <= 50 and 100 <= b.stats_max <= 9500):
            return None
        # 排除热红外 (单位 K)
        if b.unit_type and "kelvin" in b.unit_type.lower():
            return None
        weight = self.weight * (0.7 if b.stats_approximate else 1.0)
        return RuleHit(
            rule_id=self.id,
            weight=weight,
            votes={"DEM": 1.0},
            reason=f"single band, elevation-like range ({b.stats_min:.1f}, {b.stats_max:.1f})",
            evidence={"min": b.stats_min, "max": b.stats_max, "dtype": b.data_type},
        )
