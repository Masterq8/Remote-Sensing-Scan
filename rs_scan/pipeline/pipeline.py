"""遥感影像智能资产管理流水线。

将 Scanner / FeatureExtractor / RuleEngine / KnowledgeBase 编排起来。
不持有线程/状态,仅做 "Path → Result" 的纯计算。线程化由上层 ScanManager 负责。
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, List, Optional

from rs_scan.config import ScanConfig
from rs_scan.features import FeatureExtractor, FeatureVector
from rs_scan.kb import KnowledgeBase
from rs_scan.rules import ReasoningResult, RuleEngine, default_rules
from rs_scan.scanner import Scanner

logger = logging.getLogger(__name__)


@dataclass
class RSResult:
    path: str
    feature_vector: FeatureVector
    reasoning: ReasoningResult

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "category": self.reasoning.category,
            "confidence": self.reasoning.confidence,
            "reasons": self.reasoning.reasons,
            "warnings": self.reasoning.warnings,
            "runner_ups": [list(x) for x in self.reasoning.runner_ups],
            "ambiguous": self.reasoning.ambiguous,
            "scores": self.reasoning.scores,
            "diagnostics": self.feature_vector.diagnostics,
            "driver": self.feature_vector.driver,
            "raster": self.feature_vector.raster,
            "projection_epsg": self.feature_vector.projection.epsg,
            "extent_wgs84": self.feature_vector.spatial.extent_wgs84,
            "pixel_size_m": (
                self.feature_vector.spatial.pixel_size_x_m,
                self.feature_vector.spatial.pixel_size_y_m,
            ),
            "band_count": self.feature_vector.raster.get("band_count", 0),
            "subdataset_count": len(self.feature_vector.subdatasets),
            "has_overviews": self.feature_vector.has_overviews,
        }


@dataclass
class RSPipeline:
    cfg: ScanConfig = field(default_factory=ScanConfig)
    kb_path: Optional[Path] = None
    stats_approx: bool = True
    compute_stats: bool = False  # Changed: disable expensive statistics by default

    def __post_init__(self):
        self.scanner = Scanner(self.cfg)
        self.extractor = FeatureExtractor(
            stats_approx=self.stats_approx,
            compute_stats=self.compute_stats,
        )
        self.kb = KnowledgeBase(self.kb_path) if self.kb_path else KnowledgeBase()
        self.engine = RuleEngine(default_rules(), self.kb)

    # ────────────────────── 接口 ──────────────────────

    def classify_file(self, file_path: Path, folder_context: Optional[Any] = None) -> RSResult:
        fv = self.extractor.extract(Path(file_path), folder_context=folder_context)
        result = self.engine.reason(fv)
        return RSResult(path=str(file_path), feature_vector=fv, reasoning=result)

    def run(self, scan_root: Optional[Path] = None) -> Iterator[RSResult]:
        for path in self.scanner.iter_files(scan_root):
            try:
                yield self.classify_file(path)
            except Exception as e:
                logger.exception("pipeline failed for %s: %s", path, e)

    def run_collect(self, scan_root: Optional[Path] = None) -> List[RSResult]:
        return list(self.run(scan_root))
