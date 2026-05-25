from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel


class ScanControlRequest(BaseModel):
    scan_root: str
    exclude_dirs: Optional[List[str]] = None


class ScanStatus(BaseModel):
    status: str
    progress: float
    scanned: int
    identified: int
    skipped: int
    total_files: int = 0
    current_file: str = ""


class ImageItem(BaseModel):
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
    message: Optional[str] = ""
    data_product_level: Optional[str] = ""
    anomaly_flag: Optional[str] = ""
    # ── 新增智能判读字段 ──
    confidence: Optional[float] = 0.0
    ambiguous: Optional[bool] = False
    reasoning_summary: Optional[str] = ""
    runner_ups: Optional[List[Tuple[str, float]]] = None


class PagedResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[ImageItem]


class ReasoningDetail(BaseModel):
    file_path: str
    file_name: str
    category: str
    confidence: float
    ambiguous: bool
    runner_ups: List[Tuple[str, float]] = []
    reasons: List[Dict[str, Any]] = []
    warnings: List[str] = []
    scores: Dict[str, float] = {}
