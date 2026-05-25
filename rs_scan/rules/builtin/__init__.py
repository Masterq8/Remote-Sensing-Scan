"""默认规则集 - 由特征类别分组,可被外部替换/扩展。"""
from __future__ import annotations

from typing import List

from rs_scan.rules.types import Rule
from rs_scan.rules.builtin.band_rules import (
    ComplexDtypeRule,
    DEMSingleBandRule,
    HyperspectralBandRule,
    IndexProductRule,
    MultispectralBandRule,
    SingleBandThermalRule,
)
from rs_scan.rules.builtin.kb_rules import FilenameHintRule, KBFingerprintRule
from rs_scan.rules.builtin.metadata_rules import (
    CompressionRule,
    GeolocationDomainRule,
    HDFEOSRule,
    NetCDFCFRule,
    OverviewPresentRule,
    RPCMetadataRule,
    SubdatasetPatternRule,
)
from rs_scan.rules.builtin.production_rules import (
    ClassificationResultRule,
    CroppedProductRule,
    FusionPansharpenRule,
    MaskProductRule,
    MosaicProductRule,
    MultiTemporalRule,
    PatchTileDetectionRule,
    ResampledProductRule,
)
from rs_scan.rules.builtin.spatial_rules import (
    CoarseResolutionRule,
    GlobalExtentRule,
    HRResolutionRule,
    MRResolutionRule,
    PolarProjectionRule,
    SinusoidalProjectionRule,
    VHRResolutionRule,
)


def default_rules() -> List[Rule]:
    return [
        # 生产流程阶段识别 (优先, 高特异性)
        PatchTileDetectionRule(),
        ClassificationResultRule(),
        MaskProductRule(),
        FusionPansharpenRule(),
        MosaicProductRule(),
        MultiTemporalRule(),
        ResampledProductRule(),
        CroppedProductRule(),
        # 波段/数据类型
        ComplexDtypeRule(),
        HyperspectralBandRule(),
        MultispectralBandRule(),
        SingleBandThermalRule(),
        IndexProductRule(),
        DEMSingleBandRule(),
        # 投影/分辨率/空间范围
        SinusoidalProjectionRule(),
        PolarProjectionRule(),
        VHRResolutionRule(),
        HRResolutionRule(),
        MRResolutionRule(),
        CoarseResolutionRule(),
        GlobalExtentRule(),
        # 元数据/子数据集/Overview/压缩
        HDFEOSRule(),
        NetCDFCFRule(),
        RPCMetadataRule(),
        GeolocationDomainRule(),
        SubdatasetPatternRule(),
        OverviewPresentRule(),
        CompressionRule(),
        # KnowledgeBase 指纹 (高权)
        KBFingerprintRule(),
        # 文件名 (辅助特征)
        FilenameHintRule(),
    ]


__all__ = ["default_rules"]


__all__ = ["default_rules"]
