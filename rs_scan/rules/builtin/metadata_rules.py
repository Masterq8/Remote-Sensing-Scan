"""元数据 / 子数据集 / 压缩 / Overview 相关规则。"""
from __future__ import annotations

import re
from typing import Any, Optional

from rs_scan.features.schema import FeatureVector
from rs_scan.rules.builtin.base import BaseRule
from rs_scan.rules.types import RuleHit


class HDFEOSRule(BaseRule):
    """HDF-EOS 元数据 → MODIS/VIIRS 系列。"""

    id = "META_HDFEOS"
    weight = 0.9
    description = "HDFEOSVersion metadata indicates EOS product family"

    def applicable(self, fv: FeatureVector) -> bool:
        return any(
            "HDFEOS" in k.upper() or "EOSVersion".upper() in k.upper()
            for md in fv.metadata_domains.values()
            for k in md
        )

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        keys = []
        for md in fv.metadata_domains.values():
            for k in md:
                if "HDFEOS" in k.upper() or "EOSVERSION" in k.upper():
                    keys.append(k)
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"MODIS_class": 0.7, "EOS_Product": 1.0},
            reason="HDF-EOS metadata present",
            evidence={"keys": keys[:5]},
        )


class NetCDFCFRule(BaseRule):
    """NetCDF + CF Conventions → 气候/海洋类产品。"""

    id = "META_NETCDF_CF"
    weight = 0.8
    description = "CF Conventions indicates climate/atmospheric NetCDF"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.driver.get("short", "").upper().startswith("NETCDF") or any(
            "Conventions" in md for md in fv.metadata_domains.values()
        )

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        conv = None
        for md in fv.metadata_domains.values():
            if "Conventions" in md:
                conv = md["Conventions"]
                break
            if "NC_GLOBAL#Conventions" in md:
                conv = md["NC_GLOBAL#Conventions"]
                break
        if not conv:
            # 仅是 NetCDF driver, 不强归类
            return RuleHit(
                rule_id=self.id,
                weight=self.weight * 0.5,
                votes={"NetCDF_Product": 0.6},
                reason="NetCDF driver detected without explicit Conventions",
                evidence={"driver": fv.driver.get("short")},
            )
        if "CF" in conv.upper():
            return RuleHit(
                rule_id=self.id,
                weight=self.weight,
                votes={"Climate_NC": 1.0, "NetCDF_Product": 0.5},
                reason=f"CF Conventions: {conv}",
                evidence={"conventions": conv},
            )
        return RuleHit(
            rule_id=self.id,
            weight=self.weight * 0.6,
            votes={"NetCDF_Product": 0.7},
            reason=f"NetCDF Conventions: {conv}",
            evidence={"conventions": conv},
        )


class RPCMetadataRule(BaseRule):
    """RPC 域 → 高分辨率原始 L1 产品 (含有理函数模型)。"""

    id = "META_RPC_PRESENT"
    weight = 0.7
    description = "RPC metadata indicates VHR raw/L1 product"

    def applicable(self, fv: FeatureVector) -> bool:
        return "RPC" in fv.metadata_domains and bool(fv.metadata_domains["RPC"])

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"VHR_Raw_L1": 1.0, "VHR_Optical": 0.5},
            reason="RPC metadata domain present",
            evidence={"rpc_keys": list(fv.metadata_domains["RPC"].keys())[:5]},
        )


class GeolocationDomainRule(BaseRule):
    """GEOLOCATION 域 → swath 数据 (未投影,需查找表)。"""

    id = "META_GEOLOCATION"
    weight = 0.6
    description = "GEOLOCATION domain indicates swath / un-gridded data"

    def applicable(self, fv: FeatureVector) -> bool:
        return "GEOLOCATION" in fv.metadata_domains and bool(
            fv.metadata_domains["GEOLOCATION"]
        )

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"Swath_Data": 1.0, "L1B_Product": 0.5},
            reason="GEOLOCATION domain present",
            evidence={"domain_keys": list(fv.metadata_domains["GEOLOCATION"].keys())[:5]},
        )


class SubdatasetPatternRule(BaseRule):
    """子数据集名/描述含 MOD/MYD/VIIRS/Sentinel 等关键词。"""

    id = "META_SUBDS_PATTERN"
    weight = 0.85
    description = "Subdataset names match known product patterns"

    _patterns = {
        "MODIS_class": re.compile(r"\b(mod|myd)\d{2}|sur_refl|emis_band", re.I),
        "VIIRS_class": re.compile(r"\bviirs|svm\d+|svdnb", re.I),
        "Sentinel3_class": re.compile(r"\bolci|slstr|tropomi", re.I),
        "Sentinel5_class": re.compile(r"\bs5p|sentinel-5p|tropomi", re.I),
    }

    def applicable(self, fv: FeatureVector) -> bool:
        return bool(fv.subdatasets)

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        votes = {}
        evidence = []
        for sd in fv.subdatasets:
            haystack = f"{sd.name} {sd.description}"
            for cat, pat in self._patterns.items():
                if pat.search(haystack):
                    votes[cat] = max(votes.get(cat, 0.0), 1.0)
                    evidence.append({"sd": sd.var_name or sd.name, "match": cat})
                    break
        if not votes:
            return None
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes=votes,
            reason=f"subdataset name pattern matched: {sorted(votes)}",
            evidence={"matches": evidence[:6]},
        )


class OverviewPresentRule(BaseRule):
    """Overview 金字塔存在 → 已发布产品 / 加工后产品。"""

    id = "OVERVIEW_PRESENT"
    weight = 0.35
    description = "Overviews / pyramids present indicate processed product"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.has_overviews

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes={"Processed_Product": 1.0},
            reason=f"overviews present (max levels={fv.overview_summary.get('max_levels')})",
            evidence=fv.overview_summary,
        )


class CompressionRule(BaseRule):
    """压缩方式 - 弱信号,但可作辅助判据。"""

    id = "COMPRESSION_HINT"
    weight = 0.2
    description = "Compression scheme hint"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.compression.algorithm is not None

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        algo = (fv.compression.algorithm or "").upper()
        votes = {}
        if algo in ("LZW", "DEFLATE", "ZSTD"):
            votes = {"Lossless_Processed": 0.8}
        elif algo in ("JPEG", "WEBP", "JPEG2000"):
            votes = {"Lossy_Distributed": 0.8}
        else:
            return None
        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes=votes,
            reason=f"compression={algo}",
            evidence={"algorithm": algo, "tiled": fv.compression.tiled},
        )
