"""遥感产品知识库。

负责存储 "产品指纹" 并对 FeatureVector 做匹配,产出 KBMatch 列表给规则引擎消费。
不负责打开文件,不负责打分聚合,不负责输出最终类别。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import yaml  # type: ignore
except Exception:
    yaml = None  # type: ignore

from rs_scan.features.schema import FeatureVector

logger = logging.getLogger(__name__)


# ────────────────────── 数据契约 ──────────────────────

@dataclass
class ProductSignature:
    id: str
    category: str
    fingerprints: Dict[str, Any]
    vote: Dict[str, float]
    exclusive_with: List[str] = field(default_factory=list)
    notes: str = ""


@dataclass
class KBMatch:
    product_id: str
    category: str
    score: float                           # 0~1, 命中字段比例
    matched_fields: List[str]
    votes: Dict[str, float]


# ────────────────────── 默认产品库 ──────────────────────
# 当 PyYAML 不可用或外部文件缺失时使用,保证系统开箱可用。

_DEFAULT_PRODUCTS: List[Dict[str, Any]] = [
    {
        "id": "sentinel2_l1c",
        "category": "Multispectral",
        "fingerprints": {
            "band_count_in": [13, 12, 4],
            "dtypes_any": ["UInt16"],
            "pixel_size_m_any_in": [10, 20, 60],
            "metadata_keys_any": ["TILE_ID", "PROCESSING_LEVEL", "PRODUCT_URI"],
        },
        "vote": {"Sentinel2_L1C": 1.0, "Multispectral": 0.6, "L1C": 0.6},
        "exclusive_with": ["SAR", "SAR_SLC"],
    },
    {
        "id": "sentinel2_l2a",
        "category": "Multispectral",
        "fingerprints": {
            "band_count_in": [13, 12, 4],
            "dtypes_any": ["UInt16"],
            "pixel_size_m_any_in": [10, 20, 60],
            "metadata_value_match": {"PROCESSING_LEVEL": "Level-2A"},
        },
        "vote": {"Sentinel2_L2A": 1.0, "Multispectral": 0.6, "L2A": 0.5},
    },
    {
        "id": "sentinel1_grd",
        "category": "SAR",
        "fingerprints": {
            "band_count_in": [1, 2],
            "dtypes_any": ["UInt16", "Float32"],
            "pixel_size_m_range": [5, 40],
            "metadata_keys_any": ["MISSION_ID", "PRODUCT_TYPE"],
        },
        "vote": {"Sentinel1_GRD": 1.0, "SAR": 0.8},
        "exclusive_with": ["Multispectral", "Hyperspectral"],
    },
    {
        "id": "sentinel1_slc",
        "category": "SAR_SLC",
        "fingerprints": {
            "dtypes_any": ["CFloat32", "CInt16"],
        },
        "vote": {"Sentinel1_SLC": 1.0, "SAR_SLC": 1.0, "SAR": 0.8},
    },
    {
        "id": "modis_mod09",
        "category": "Multispectral",
        "fingerprints": {
            "driver_in": ["HDF4", "HDF4Image", "HDF5"],
            "metadata_keys_any": ["HDFEOSVersion"],
            "subdataset_pattern": r"MOD09|MYD09|sur_refl",
            "projection_is_sinusoidal": True,
        },
        "vote": {"MODIS_MOD09": 1.0, "MODIS_class": 0.8, "Multispectral": 0.4},
    },
    {
        "id": "modis_mod11_lst",
        "category": "Thermal",
        "fingerprints": {
            "metadata_keys_any": ["HDFEOSVersion"],
            "subdataset_pattern": r"MOD11|MYD11|LST_Day|LST_Night",
        },
        "vote": {"MODIS_LST": 1.0, "Thermal_LST": 0.8, "MODIS_class": 0.6},
    },
    {
        "id": "landsat_8_9_oli",
        "category": "Multispectral",
        "fingerprints": {
            "band_count_in": [1, 7, 8, 9, 10, 11],
            "dtypes_any": ["UInt16", "Int16"],
            "pixel_size_m_range": [15, 60],
            "projection_is_utm": True,
            "metadata_keys_any": ["LANDSAT_SCENE_ID", "LANDSAT_PRODUCT_ID"],
        },
        "vote": {"Landsat89_OLI": 1.0, "Landsat_class": 0.8, "Multispectral": 0.5},
    },
    {
        "id": "srtm_dem",
        "category": "DEM",
        "fingerprints": {
            "band_count_in": [1],
            "dtypes_any": ["Int16", "Float32"],
            "pixel_size_m_range": [25, 95],
            "stats_min_range": [-500, 50],
            "stats_max_range": [200, 9500],
        },
        "vote": {"SRTM": 1.0, "DEM": 0.9},
    },
    {
        "id": "gaofen_vhr",
        "category": "VHR_Optical",
        "fingerprints": {
            "band_count_in": [1, 4, 8],
            "dtypes_any": ["UInt16", "Byte"],
            "pixel_size_m_range": [0.3, 4.0],
            "metadata_keys_any_substring": ["RPC_", "satelliteID", "SatelliteID"],
        },
        "vote": {"Gaofen_VHR": 1.0, "VHR_Optical": 0.7},
    },
    {
        "id": "viirs_l2",
        "category": "Multispectral",
        "fingerprints": {
            "metadata_keys_any": ["VIIRS"],
            "subdataset_pattern": r"VIIRS|SVM|SVDNB|VNP",
        },
        "vote": {"VIIRS_L2": 1.0, "VIIRS_class": 0.8},
    },
    {
        "id": "netcdf_climate",
        "category": "Climate_NC",
        "fingerprints": {
            "driver_in": ["netCDF", "NetCDF"],
            "metadata_value_substring": {"Conventions": "CF"},
        },
        "vote": {"Climate_NC": 1.0, "NetCDF_Product": 0.5},
    },
]


# ────────────────────── KnowledgeBase ──────────────────────

class KnowledgeBase:
    def __init__(self, path: Optional[Path] = None):
        self.path = Path(path) if path else None
        self.signatures: List[ProductSignature] = []
        self.reload()

    # ---------- 加载 ----------

    def reload(self) -> None:
        raw_list: List[Dict[str, Any]] = []
        if self.path and self.path.exists() and yaml is not None:
            try:
                with self.path.open("r", encoding="utf-8") as f:
                    loaded = yaml.safe_load(f) or []
                if isinstance(loaded, list):
                    raw_list = loaded
                else:
                    logger.warning("KB file is not a list: %s", self.path)
            except Exception as e:
                logger.warning("KB load failed (%s): %s", self.path, e)
        if not raw_list:
            raw_list = _DEFAULT_PRODUCTS

        self.signatures = [
            ProductSignature(
                id=p["id"],
                category=p.get("category", "Unknown"),
                fingerprints=p.get("fingerprints", {}),
                vote=p.get("vote", {}),
                exclusive_with=p.get("exclusive_with", []) or [],
                notes=p.get("notes", "") or "",
            )
            for p in raw_list
            if "id" in p
        ]
        logger.info("KnowledgeBase loaded: %d signatures", len(self.signatures))

    # ---------- 匹配 ----------

    def match(self, fv: FeatureVector) -> List[KBMatch]:
        matches: List[KBMatch] = []
        for sig in self.signatures:
            score, fields = self._score_signature(fv, sig)
            if score > 0:
                matches.append(
                    KBMatch(
                        product_id=sig.id,
                        category=sig.category,
                        score=score,
                        matched_fields=fields,
                        votes={k: v * score for k, v in sig.vote.items()},
                    )
                )
        # 高分优先
        matches.sort(key=lambda m: m.score, reverse=True)
        return matches

    def is_exclusive(self, cat_a: str, cat_b: str) -> bool:
        for sig in self.signatures:
            if cat_a in sig.vote and cat_b in sig.exclusive_with:
                return True
            if cat_b in sig.vote and cat_a in sig.exclusive_with:
                return True
        return False

    # ---------- 内部 ----------

    def _score_signature(self, fv: FeatureVector, sig: ProductSignature):
        """对单个产品指纹打分。

        每个 fingerprint 字段是一个独立约束:
        - 命中: 加分 + matched_fields 记录
        - 未命中: 当字段是 "硬约束" 时直接 0 分; 软约束仅不加分
        - 字段缺失: 跳过 (不计入分母)
        """
        fp = sig.fingerprints or {}
        if not fp:
            return 0.0, []

        # 硬约束: 凡是这些字段在 fp 中存在就必须命中,否则该指纹完全不匹配
        hard_keys = {
            "dtypes_any",
            "driver_in",
            "projection_is_sinusoidal",
            "projection_is_utm",
            "projection_is_polar",
            "projection_is_geographic",
            "projection_is_projected",
            "metadata_value_match",
            "metadata_value_substring",
        }

        total = 0
        hit = 0
        matched: List[str] = []

        bands_dtypes = fv.dtype_set()
        n_bands = fv.raster.get("band_count", 0)
        px_x = fv.spatial.pixel_size_x_m
        proj = fv.projection
        driver_short = (fv.driver.get("short") or "").upper()

        # band_count_in
        if "band_count_in" in fp:
            total += 1
            if n_bands in fp["band_count_in"]:
                hit += 1
                matched.append("band_count_in")

        # dtypes_any (硬约束)
        if "dtypes_any" in fp:
            total += 1
            ok = bool(set(fp["dtypes_any"]) & bands_dtypes)
            if ok:
                hit += 1
                matched.append("dtypes_any")
            elif "dtypes_any" in hard_keys:
                return 0.0, []

        # pixel_size_m_range
        if "pixel_size_m_range" in fp:
            total += 1
            lo, hi = fp["pixel_size_m_range"]
            if px_x is not None and lo <= px_x <= hi:
                hit += 1
                matched.append("pixel_size_m_range")

        # pixel_size_m_any_in (容差 ±20%)
        if "pixel_size_m_any_in" in fp:
            total += 1
            if px_x is not None and any(
                abs(px_x - target) / max(target, 1e-6) <= 0.2
                for target in fp["pixel_size_m_any_in"]
            ):
                hit += 1
                matched.append("pixel_size_m_any_in")

        # driver_in (硬约束)
        if "driver_in" in fp:
            total += 1
            allowed = [str(x).upper() for x in fp["driver_in"]]
            if any(driver_short.startswith(a) or driver_short == a for a in allowed):
                hit += 1
                matched.append("driver_in")
            else:
                return 0.0, []

        # projection_is_*
        for key, attr in [
            ("projection_is_sinusoidal", "is_sinusoidal"),
            ("projection_is_polar", "is_polar"),
            ("projection_is_utm", "is_utm"),
            ("projection_is_geographic", "is_geographic"),
            ("projection_is_projected", "is_projected"),
        ]:
            if key in fp:
                total += 1
                want = bool(fp[key])
                actual = bool(getattr(proj, attr))
                if want == actual:
                    hit += 1
                    matched.append(key)
                else:
                    return 0.0, []

        # metadata_keys_any (任一存在即可)
        if "metadata_keys_any" in fp:
            total += 1
            keys = fp["metadata_keys_any"]
            if any(fv.metadata_has_key(k) for k in keys):
                hit += 1
                matched.append("metadata_keys_any")

        # metadata_keys_any_substring
        if "metadata_keys_any_substring" in fp:
            total += 1
            subs = [s.lower() for s in fp["metadata_keys_any_substring"]]
            found = False
            for md in fv.metadata_domains.values():
                for k in md:
                    kl = k.lower()
                    if any(s in kl for s in subs):
                        found = True
                        break
                if found:
                    break
            if found:
                hit += 1
                matched.append("metadata_keys_any_substring")

        # metadata_value_match (精确匹配, 硬约束)
        if "metadata_value_match" in fp:
            total += 1
            mvm = fp["metadata_value_match"]
            ok = False
            for md in fv.metadata_domains.values():
                if all(md.get(k) == v for k, v in mvm.items()):
                    ok = True
                    break
            if ok:
                hit += 1
                matched.append("metadata_value_match")
            else:
                return 0.0, []

        # metadata_value_substring (硬约束)
        if "metadata_value_substring" in fp:
            total += 1
            mvs = fp["metadata_value_substring"]
            ok = False
            for md in fv.metadata_domains.values():
                ok = True
                for k, v in mvs.items():
                    actual = md.get(k, "")
                    if str(v).lower() not in str(actual).lower():
                        ok = False
                        break
                if ok:
                    break
            if ok:
                hit += 1
                matched.append("metadata_value_substring")
            else:
                return 0.0, []

        # subdataset_pattern (任一子数据集匹配即可)
        if "subdataset_pattern" in fp:
            total += 1
            pat = re.compile(fp["subdataset_pattern"], re.I)
            if any(pat.search(f"{sd.name} {sd.description}") for sd in fv.subdatasets):
                hit += 1
                matched.append("subdataset_pattern")

        # stats_min_range / stats_max_range (作用于第一波段)
        if fv.bands and "stats_min_range" in fp:
            total += 1
            lo, hi = fp["stats_min_range"]
            mn = fv.bands[0].stats_min
            if mn is not None and lo <= mn <= hi:
                hit += 1
                matched.append("stats_min_range")
        if fv.bands and "stats_max_range" in fp:
            total += 1
            lo, hi = fp["stats_max_range"]
            mx = fv.bands[0].stats_max
            if mx is not None and lo <= mx <= hi:
                hit += 1
                matched.append("stats_max_range")

        if total == 0:
            return 0.0, []
        score = hit / total
        # 命中数太少 (1/N 且 N>=4) 说明匹配偶然,降权
        if hit <= 1 and total >= 4:
            score *= 0.5
        return score, matched
