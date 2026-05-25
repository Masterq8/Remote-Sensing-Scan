"""统一特征向量数据结构。

只用作 FeatureExtractor → RuleEngine 之间的数据契约。
任何字段都不应承载分类结论；分类结论由 RuleEngine 负责输出。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class BandFeature:
    index: int
    data_type: str
    color_interp: Optional[str]
    block_size: Tuple[int, int]
    nodata: Optional[float]
    has_nodata: bool
    scale: Optional[float]
    offset: Optional[float]
    unit_type: Optional[str]
    stats_min: Optional[float]
    stats_max: Optional[float]
    stats_mean: Optional[float]
    stats_stddev: Optional[float]
    stats_approximate: bool
    overview_count: int
    overview_factors: List[int] = field(default_factory=list)
    metadata: Dict[str, str] = field(default_factory=dict)


@dataclass
class SubdatasetFeature:
    name: str
    description: str
    var_name: Optional[str]
    shape_hint: Optional[Tuple[int, ...]]
    open_ok: bool


@dataclass
class ProjectionFeature:
    wkt: str
    epsg: Optional[int]
    is_projected: bool
    is_geographic: bool
    is_polar: bool
    is_sinusoidal: bool
    is_utm: bool
    datum: Optional[str]
    linear_unit: Optional[str]
    projection_name: Optional[str] = None


@dataclass
class SpatialFeature:
    geotransform: Optional[Tuple[float, float, float, float, float, float]]
    width: int
    height: int
    pixel_size_x_native: float
    pixel_size_y_native: float
    pixel_size_x_m: Optional[float]
    pixel_size_y_m: Optional[float]
    extent_native: Optional[Tuple[float, float, float, float]]
    extent_wgs84: Optional[Tuple[float, float, float, float]]
    extent_span_km: Optional[float]


@dataclass
class CompressionFeature:
    algorithm: Optional[str]
    predictor: Optional[int]
    tiled: bool
    block_size: Optional[Tuple[int, int]]
    interleave: Optional[str]


@dataclass
class FileMetaFeature:
    path: str
    name: str
    ext: str
    size_mb: float
    mtime: str
    parent_dirs: List[str] = field(default_factory=list)
    filename_hint: Dict[str, Any] = field(default_factory=dict)


@dataclass
class FolderContext:
    """第一阶段：Scanner 对文件所在目录的宏观分析结果。

    用于支持"大批量训练样本切片"的批量识别。
    不打开 GDAL，仅基于文件系统元信息（尺寸、数量、目录名）。
    """
    dir_path: str = ""
    file_count: int = 0
    is_uniform_size: bool = False
    uniform_width: int = 0
    uniform_height: int = 0
    has_ai_dir_names: bool = False         # 目录含 train/val/label/images/masks
    ai_dir_hits: List[str] = field(default_factory=list)
    has_dataset_semantics: bool = False    # 路径含数据集语义关键词 (patch/sample/size_256等)
    matched_semantic_tokens: List[str] = field(default_factory=list)
    sample_files_checked: int = 0          # 实际抽样检查的文件数


@dataclass
class FeatureVector:
    file_meta: FileMetaFeature
    driver: Dict[str, str]
    raster: Dict[str, Any]
    bands: List[BandFeature]
    projection: ProjectionFeature
    spatial: SpatialFeature
    compression: CompressionFeature
    metadata_domains: Dict[str, Dict[str, str]] = field(default_factory=dict)
    subdatasets: List[SubdatasetFeature] = field(default_factory=list)
    has_overviews: bool = False
    overview_summary: Dict[str, Any] = field(default_factory=dict)
    nodata_summary: Dict[str, Any] = field(default_factory=dict)
    diagnostics: List[str] = field(default_factory=list)
    folder_context: FolderContext = field(default_factory=FolderContext)

    def dtype_set(self) -> set:
        return {b.data_type for b in self.bands if b.data_type}

    def has_complex_dtype(self) -> bool:
        return any(d.startswith("C") for d in self.dtype_set())

    def get_metadata(self, domain: str = "") -> Dict[str, str]:
        return self.metadata_domains.get(domain, {})

    def metadata_has_key(self, key: str, *, domain: Optional[str] = None) -> bool:
        if domain is not None:
            return key in self.metadata_domains.get(domain, {})
        return any(key in md for md in self.metadata_domains.values())

    def metadata_value(self, key: str, *, domain: str = "") -> Optional[str]:
        return self.metadata_domains.get(domain, {}).get(key)
