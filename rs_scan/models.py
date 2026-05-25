from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple


@dataclass
class ImageRecord:
    file_name: str
    file_path: str
    file_size_mb: float
    width: int
    height: int
    band_count: int
    resolution_x: float
    resolution_y: float
    extent_min_x: float
    extent_min_y: float
    extent_max_x: float
    extent_max_y: float
    projection: str
    created_time: str
    image_category: str
    product_level: str
    driver_name: str
    status: str
    message: str
    # 兼容字段
    data_product_level: str = ""
    anomaly_flag: str = ""
    # ── 新增: 智能判读结果 ──
    confidence: float = 0.0
    ambiguous: bool = False
    reasoning_summary: str = ""              # top-3 命中规则名拼接
    runner_ups: List[Tuple[str, float]] = field(default_factory=list)
    reasons: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    scores: Dict[str, float] = field(default_factory=dict)
    # ── 新增: 遥感详情字段 ──
    data_type: str = ""
    nodata_value: Any = None
    compression: str = ""
    has_overviews: bool = False
    overview_factors: List[int] = field(default_factory=list)
    tiled: bool = False
    block_size: List[int] = field(default_factory=list)
    projection_name: str = ""
    epsg: Any = None
    pixel_size_m: Any = None
    satellite: str = ""
    sensor: str = ""
    metadata_domains: Dict[str, Dict[str, str]] = field(default_factory=dict)
    subdatasets: List[Dict[str, Any]] = field(default_factory=list)
    band_stats: List[Dict[str, Any]] = field(default_factory=list)
    # ── 物理属性标签 (从规则引擎透传) ──
    physical_type: str = ""  # 如 Multispectral/SAR/DEM (与业务分类 Training_Sample 分层)
