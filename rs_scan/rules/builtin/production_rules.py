"""遥感生产流程阶段识别规则。

判断影像在遥感生产流程中属于什么阶段:
- 原始影像 (Raw)
- 融合/拼接 (Fusion/Mosaic)
- 分类结果 (Classification)
- 重采样 (Resampled)
- 分割样本 (Training_Sample)
- 裁剪结果 (Cropped)
- 掩膜 (Mask)
- 指数产品 (Index_Product)
- 多时相合成 (MultiTemporal_Composite)
"""
from __future__ import annotations

import math
from typing import Any, Optional

from rs_scan.features.schema import FeatureVector
from rs_scan.rules.builtin.base import BaseRule
from rs_scan.rules.types import RuleHit


class PatchTileDetectionRule(BaseRule):
    """识别分割样本: patch/tile/chip/crop/sample。

    三条件联合推理 (泛化, 不依赖硬编码路径):
    - 条件A (尺寸特征): width==height 且在常见切片尺寸列表中
    - 条件B (语义特征): FolderContext.has_dataset_semantics (路径含 patch/size_256 等)
    - 条件C (群聚特征): FolderContext.is_uniform_size 且同目录 >10 文件

    触发条件: 条件A AND (条件B OR 条件C)
    权重: 0.90 — 业务属性优先于物理属性

    *物理属性透传*: 当切片含 4 波段时, 规则同时投票 Multispectral (低权0.2),
    由 RuleEngine 后处理将其转为 data_type 标签。
    """

    id = "PATCH_TILE_DETECTION"
    weight = 0.90
    description = "Detect AI training samples via (size) AND (semantics OR clustering)"

    _FIXED_SIZES: Set[int] = {64, 128, 256, 512, 1024, 600, 800}

    _PATCH_DIRS = {"sample", "samples", "train", "training", "label", "labels",
                   "chip", "chips", "tile", "tiles", "patch", "patches",
                   "mask", "masks", "crop", "split", "img", "gt",
                   "images", "annotations"}

    _PATCH_NAME_PATTERNS = {"patch", "tile", "chip", "crop", "sample",
                            "mask", "label", "split", "train", "val", "test"}

    def applicable(self, fv: FeatureVector) -> bool:
        w = fv.raster.get("width", 0)
        h = fv.raster.get("height", 0)
        return 0 < w <= 2048 and 0 < h <= 2048

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        w = fv.raster.get("width", 0)
        h = fv.raster.get("height", 0)
        fc = fv.folder_context
        band_count = fv.raster.get("band_count", 0)
        evidence = {"width": w, "height": h, "band_count": band_count}
        reasons = []

        # ── 条件A: 固定正方形 + 常见切片尺寸 ──
        cond_a = w == h and w in self._FIXED_SIZES
        if not cond_a:
            return None  # 不满足条件A则直接退出

        reasons.append(f"fixed_square:{w}x{w}")
        evidence["cond_a"] = True

        # ── 条件B: 路径语义特征 ──
        cond_b = fc.has_dataset_semantics
        if cond_b:
            reasons.append(f"semantics:{fc.matched_semantic_tokens}")
            evidence["semantic_tokens"] = fc.matched_semantic_tokens
            evidence["cond_b"] = True
        else:
            evidence["cond_b"] = False

        # ── 条件C: 群聚特征 (批量同尺寸) ──
        cond_c = fc.is_uniform_size and fc.file_count > 10
        if cond_c:
            reasons.append(
                f"batch_cluster:{fc.file_count}files_{fc.uniform_width}x{fc.uniform_height}"
            )
            evidence["cond_c"] = True
            evidence["batch"] = {
                "file_count": fc.file_count,
                "uniform_size": f"{fc.uniform_width}x{fc.uniform_height}",
                "checked": fc.sample_files_checked,
            }
        else:
            evidence["cond_c"] = False

        # ── 辅助信号: 目录名 ──
        dirs_lower = {d.lower() for d in fv.file_meta.parent_dirs}
        dir_hit = dirs_lower & self._PATCH_DIRS
        has_ai_dirs = bool(dir_hit) or fc.has_ai_dir_names
        if has_ai_dirs:
            all_dirs = sorted(set(list(dir_hit) + fc.ai_dir_hits))
            reasons.append(f"ai_dirs:{all_dirs}")
            evidence["ai_dirs"] = all_dirs

        # ── 辅助信号: 文件名 ──
        name_lower = fv.file_meta.name.lower()
        name_hits = [p for p in self._PATCH_NAME_PATTERNS if p in name_lower]
        if name_hits:
            reasons.append(f"name_hints:{name_hits}")
            evidence["name_hints"] = name_hits

        # ── 核心判定 ──
    # 硬编码尺寸 (128, 256, 512): 无条件判定为训练样本, 不需要语义/群聚信号
    HARD_SIZES: Set[int] = {128, 256, 512}
    # 泛化尺寸: 需要条件B或条件C补充
    SOFT_SIZES: Set[int] = {64, 600, 800, 1024}

    def applicable(self, fv: FeatureVector) -> bool:
        w = fv.raster.get("width", 0)
        h = fv.raster.get("height", 0)
        return 0 < w <= 2048 and 0 < h <= 2048

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        w = fv.raster.get("width", 0)
        h = fv.raster.get("height", 0)
        fc = fv.folder_context
        band_count = fv.raster.get("band_count", 0)
        evidence = {"width": w, "height": h, "band_count": band_count}
        reasons = []

        # ── 条件A: 固定正方形 + 在尺寸列表中 ──
        cond_a = w == h and w in (self.HARD_SIZES | self.SOFT_SIZES)
        if not cond_a:
            return None

        is_hard_size = w in self.HARD_SIZES
        reasons.append(f"fixed_square:{w}x{w}{'(hardcoded)' if is_hard_size else ''}")
        evidence["cond_a"] = True
        evidence["hardcoded_size"] = is_hard_size

        # ── 条件B: 路径语义特征 ──
        cond_b = fc.has_dataset_semantics
        if cond_b:
            reasons.append(f"semantics:{fc.matched_semantic_tokens}")
            evidence["semantic_tokens"] = fc.matched_semantic_tokens
            evidence["cond_b"] = True
        else:
            evidence["cond_b"] = False

        # ── 条件C: 群聚特征 ──
        cond_c = fc.is_uniform_size and fc.file_count > 10
        if cond_c:
            reasons.append(f"batch_cluster:{fc.file_count}files_{fc.uniform_width}x{fc.uniform_height}")
            evidence["cond_c"] = True
            evidence["batch"] = {
                "file_count": fc.file_count,
                "uniform_size": f"{fc.uniform_width}x{fc.uniform_height}",
                "checked": fc.sample_files_checked,
            }
        else:
            evidence["cond_c"] = False

        # ── 辅助信号 ──
        dirs_lower = {d.lower() for d in fv.file_meta.parent_dirs}
        dir_hit = dirs_lower & self._PATCH_DIRS
        has_ai_dirs = bool(dir_hit) or fc.has_ai_dir_names
        if has_ai_dirs:
            reasons.append(f"ai_dirs:{sorted(set(list(dir_hit) + fc.ai_dir_hits))}")
        name_lower = fv.file_meta.name.lower()
        name_hits = [p for p in self._PATCH_NAME_PATTERNS if p in name_lower]
        if name_hits:
            reasons.append(f"name_hints:{name_hits}")
            evidence["name_hints"] = name_hits

        # ── 判定逻辑 ──
        # 硬编码尺寸 (128/256/512): 无条件触发, 权重 0.95
        # 泛化尺寸 (64/600/800/1024): 需要 (条件B OR 条件C)
        if is_hard_size:
            trigger = True
            self.weight = 0.95
            reasons.append("hardcoded_size_guaranteed")
        else:
            trigger = cond_b or cond_c
            self.weight = 0.90

        if not trigger:
            return None

        # ── 投票: Training_Sample 高分, 物理属性低权透传 ──
        votes = {"Training_Sample": 1.0}
        if band_count >= 3:
            votes["Multispectral"] = 0.2
            reasons.append(f"multiband_patch:{band_count}bands_kept_as_datatype")

        return RuleHit(
            rule_id=self.id,
            weight=self.weight,
            votes=votes,
            reason=f"training sample: {'; '.join(reasons)}",
            evidence=evidence,
        )


class ClassificationResultRule(BaseRule):
    """识别分类结果: 单波段 Byte/UInt16 整数 + 小范围值。

    分类图通常:
    - 单波段
    - Byte/UInt16 整数类型
    - 值在 0-255 范围
    - 无 NoData 或 NoData=0
    - 可能有 color table
    """

    id = "CLASSIFICATION_RESULT"
    weight = 0.8
    description = "Detect classification/landcover results"

    def applicable(self, fv: FeatureVector) -> bool:
        return len(fv.bands) == 1

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        b = fv.bands[0]
        
        # 分类结果通常是整数类型
        if b.data_type not in ("Byte", "UInt16", "Int16", "UInt32"):
            return None

        # 检查是否有 ColorTable (强证据)
        has_color_table = False
        if b.metadata:
            has_color_table = any("color" in k.lower() or "palette" in k.lower()
                                  for k in b.metadata.keys())

        score = 0.0
        reasons = []
        evidence = {"dtype": b.data_type}

        if has_color_table:
            score += 0.5
            reasons.append("has_color_table")
            evidence["color_table"] = True

        # Byte 类型 + 合理范围 (0-255)
        if b.data_type == "Byte":
            if b.stats_min is not None and b.stats_max is not None:
                if 0 <= b.stats_min and b.stats_max <= 255:
                    score += 0.3
                    reasons.append(f"byte_range:[{b.stats_min:.0f},{b.stats_max:.0f}]")
                    evidence["value_range"] = [b.stats_min, b.stats_max]

        # UInt16 离散分类 (值在 0-100 范围)
        if b.data_type in ("UInt16", "Int16"):
            if b.stats_min is not None and b.stats_max is not None:
                if 0 <= b.stats_min and b.stats_max <= 100:
                    score += 0.2
                    reasons.append(f"discrete_range:[{b.stats_min:.0f},{b.stats_max:.0f}]")
                    evidence["value_range"] = [b.stats_min, b.stats_max]

        # 文件名辅助
        name_lower = fv.file_meta.name.lower()
        class_keywords = ["classification", "landcover", "landuse", "lulc", "class",
                          "segmentation", "label", "labels"]
        if any(kw in name_lower for kw in class_keywords):
            score += 0.15
            reasons.append("class_name_hint")

        if score < 0.3:
            return None

        return RuleHit(
            rule_id=self.id,
            weight=self.weight * min(1.0, score),
            votes={"Classification_Result": min(1.0, score)},
            reason=f"classification result: {'; '.join(reasons)}",
            evidence=evidence,
        )


class MaskProductRule(BaseRule):
    """识别掩膜产品: 单波段 Byte + 0/1 或 0/255 二值模式。"""

    id = "MASK_PRODUCT"
    weight = 0.75
    description = "Detect binary mask products"

    def applicable(self, fv: FeatureVector) -> bool:
        return len(fv.bands) == 1 and fv.bands[0].data_type == "Byte"

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        b = fv.bands[0]
        
        name_lower = fv.file_meta.name.lower()
        mask_keywords = ["mask", "cloud", "snow", "water", "shadow", "qa", "quality"]
        
        score = 0.0
        reasons = []
        
        # 二值统计检查
        if b.stats_min is not None and b.stats_max is not None:
            if b.stats_min == 0 and b.stats_max in (1, 255):
                score += 0.5
                reasons.append(f"binary:{b.stats_min}/{b.stats_max}")
            elif b.stats_min == 0 and b.stats_max <= 10:
                score += 0.3
                reasons.append("near_binary")

        # 文件名辅助
        name_hits = [kw for kw in mask_keywords if kw in name_lower]
        if name_hits:
            score += 0.2
            reasons.append(f"mask_name:{name_hits}")

        # 目录特征
        dirs_lower = {d.lower() for d in fv.file_meta.parent_dirs}
        if "mask" in dirs_lower or "qa" in dirs_lower:
            score += 0.15
            reasons.append("mask_dir")

        if score < 0.35:
            return None

        return RuleHit(
            rule_id=self.id,
            weight=self.weight * min(1.0, score),
            votes={"Mask_Product": min(1.0, score)},
            reason=f"mask product: {'; '.join(reasons)}",
            evidence={"dtype": b.data_type, "range": [b.stats_min, b.stats_max]},
        )


class ResampledProductRule(BaseRule):
    """识别重采样产品: 整数像素大小 (10.0, 30.0) + 文件名/元数据含 resample。"""

    id = "RESAMPLED_PRODUCT"
    weight = 0.55
    description = "Detect resampled/reprojected products"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.raster.get("band_count", 0) >= 1

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        px = fv.spatial.pixel_size_x_m
        # 检查元数据
        all_meta = {}
        for domain, md in fv.metadata_domains.items():
            all_meta.update(md)
        meta_str = " ".join(f"{k}={v}" for k, v in all_meta.items()).lower()
        name_lower = fv.file_meta.name.lower()

        resample_hints = ["resample", "resampled", "reproject", "reprojected",
                          "warp", "warped", "ortho", "orthorectified"]
        
        score = 0.0
        reasons = []

        # 元数据中的重采样痕迹
        meta_hits = [h for h in resample_hints if h in meta_str]
        if meta_hits:
            score += 0.4
            reasons.append(f"meta_resample:{meta_hits}")

        # 文件名辅助
        name_hits = [h for h in resample_hints if h in name_lower]
        if name_hits:
            score += 0.25
            reasons.append(f"name_resample:{name_hits}")

        # 整数像素大小 (典型重采样目标分辨率)
        if px is not None:
            px_rounded = round(px, 1)
            if px_rounded in (10.0, 20.0, 30.0, 60.0, 100.0, 250.0, 500.0, 1000.0):
                score += 0.15
                reasons.append(f"round_resolution:{px_rounded}m")

        if score < 0.3:
            return None

        return RuleHit(
            rule_id=self.id,
            weight=self.weight * min(1.0, score),
            votes={"Resampled_Product": min(1.0, score)},
            reason=f"resampled: {'; '.join(reasons)}",
            evidence={"hints": meta_hits + name_hits},
        )


class CroppedProductRule(BaseRule):
    """识别裁剪/子集产品: 元数据含 Subset/Clip 或文件名含 crop/clip/subset。"""

    id = "CROPPED_PRODUCT"
    weight = 0.5
    description = "Detect cropped/subset products"

    def applicable(self, fv: FeatureVector) -> bool:
        return True

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        all_meta = {}
        for domain, md in fv.metadata_domains.items():
            all_meta.update(md)
        meta_str = " ".join(f"{k}={v}" for k, v in all_meta.items()).lower()
        name_lower = fv.file_meta.name.lower()
        dirs_lower = {d.lower() for d in fv.file_meta.parent_dirs}

        crop_keywords = ["subset", "clip", "crop", "aoi", "roi", "extract"]
        
        score = 0.0
        reasons = []

        meta_hits = [h for h in crop_keywords if h in meta_str]
        if meta_hits:
            score += 0.35
            reasons.append(f"meta_crop:{meta_hits}")

        name_hits = [h for h in crop_keywords if h in name_lower]
        if name_hits:
            score += 0.25
            reasons.append(f"name_crop:{name_hits}")

        dir_hits = [h for h in crop_keywords if h in dirs_lower]
        if dir_hits:
            score += 0.2
            reasons.append(f"dir_crop:{dir_hits}")

        if score < 0.3:
            return None

        return RuleHit(
            rule_id=self.id,
            weight=self.weight * min(1.0, score),
            votes={"Cropped_Product": min(1.0, score)},
            reason=f"cropped: {'; '.join(reasons)}",
            evidence={"hints": meta_hits + name_hits + dir_hits},
        )


class FusionPansharpenRule(BaseRule):
    """识别融合/全色锐化产品: 元数据含 pansharp/fusion + 高分辨率 + 4波段。"""

    id = "FUSION_PANSHARPEN"
    weight = 0.7
    description = "Detect pansharpened/fusion products"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.raster.get("band_count", 0) in (3, 4)

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        all_meta = {}
        for domain, md in fv.metadata_domains.items():
            all_meta.update(md)
        meta_str = " ".join(f"{k}={v}" for k, v in all_meta.items()).lower()
        name_lower = fv.file_meta.name.lower()

        fusion_keywords = ["pansharp", "pan-sharp", "fusion", "fused", "pan_", "panchromatic"]
        
        score = 0.0
        reasons = []
        evidence = {}

        # 元数据检查
        meta_hits = [h for h in fusion_keywords if h in meta_str]
        if meta_hits:
            score += 0.45
            reasons.append(f"meta_fusion:{meta_hits}")
            evidence["meta_hints"] = meta_hits

        # 文件名检查
        name_hits = [h for h in fusion_keywords if h in name_lower]
        if name_hits:
            score += 0.3
            reasons.append(f"name_fusion:{name_hits}")
            evidence["name_hints"] = name_hits

        # 高分辨率 + 3/4波段 = 典型融合产品
        px = fv.spatial.pixel_size_x_m
        if px is not None and px < 5.0 and fv.raster.get("band_count", 0) in (3, 4):
            dtypes = fv.dtype_set()
            if dtypes and not any(d.startswith("C") for d in dtypes):
                score += 0.15
                reasons.append(f"hr_rgb:{px}m")

        if score < 0.35:
            return None

        return RuleHit(
            rule_id=self.id,
            weight=self.weight * min(1.0, score),
            votes={"Fusion_Product": min(1.0, score)},
            reason=f"fusion/pansharpened: {'; '.join(reasons)}",
            evidence=evidence,
        )


class MosaicProductRule(BaseRule):
    """识别拼接/镶嵌产品: 元数据含 mosaic + 大范围 + 文件名含 mosaic。"""

    id = "MOSAIC_PRODUCT"
    weight = 0.65
    description = "Detect mosaic products"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.raster.get("band_count", 0) >= 1

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        all_meta = {}
        for domain, md in fv.metadata_domains.items():
            all_meta.update(md)
        meta_str = " ".join(f"{k}={v}" for k, v in all_meta.items()).lower()
        name_lower = fv.file_meta.name.lower()

        mosaic_keywords = ["mosaic", "mosaicked", "mosaicing", "seamless"]
        
        score = 0.0
        reasons = []
        evidence = {}

        meta_hits = [h for h in mosaic_keywords if h in meta_str]
        if meta_hits:
            score += 0.4
            reasons.append(f"meta_mosaic:{meta_hits}")
            evidence["meta_hints"] = meta_hits

        name_hits = [h for h in mosaic_keywords if h in name_lower]
        if name_hits:
            score += 0.3
            reasons.append(f"name_mosaic:{name_hits}")
            evidence["name_hints"] = name_hits

        # 大范围 + 低分辨率通常是拼接产品
        span = fv.spatial.extent_span_km
        if span is not None and span >= 2000:
            score += 0.15
            reasons.append(f"large_span:{span:.0f}km")

        if score < 0.3:
            return None

        return RuleHit(
            rule_id=self.id,
            weight=self.weight * min(1.0, score),
            votes={"Mosaic_Product": min(1.0, score)},
            reason=f"mosaic: {'; '.join(reasons)}",
            evidence=evidence,
        )


class MultiTemporalRule(BaseRule):
    """识别多时相合成产品: 元数据含 composite/temporal/合成 + 文件名含 composite。"""

    id = "MULTI_TEMPORAL"
    weight = 0.6
    description = "Detect multi-temporal composite products"

    def applicable(self, fv: FeatureVector) -> bool:
        return fv.raster.get("band_count", 0) >= 1

    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        all_meta = {}
        for domain, md in fv.metadata_domains.items():
            all_meta.update(md)
        meta_str = " ".join(f"{k}={v}" for k, v in all_meta.items()).lower()
        name_lower = fv.file_meta.name.lower()

        composite_keywords = ["composite", "temporal", "multitemporal",
                              "multi-temporal", "time_series", "timeseries",
                              "max_ndvi", "median", "medoid", "合成"]
        
        score = 0.0
        reasons = []
        evidence = {}

        meta_hits = [h for h in composite_keywords if h in meta_str]
        if meta_hits:
            score += 0.4
            reasons.append(f"meta_composite:{meta_hits}")
            evidence["meta_hints"] = meta_hits

        name_hits = [h for h in composite_keywords if h in name_lower]
        if name_hits:
            score += 0.35
            reasons.append(f"name_composite:{name_hits}")
            evidence["name_hints"] = name_hits

        if score < 0.3:
            return None

        return RuleHit(
            rule_id=self.id,
            weight=self.weight * min(1.0, score),
            votes={"MultiTemporal_Composite": min(1.0, score)},
            reason=f"multi-temporal: {'; '.join(reasons)}",
            evidence=evidence,
        )
