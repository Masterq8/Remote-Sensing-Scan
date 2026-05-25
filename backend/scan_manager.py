import datetime
import json
import logging
import os
import re
import sqlite3
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Dict, List, Optional

from rs_scan.config import ScanConfig
from rs_scan.models import ImageRecord
from rs_scan.pipeline import RSPipeline, RSResult
from rs_scan.scanner import Scanner

logger = logging.getLogger(__name__)

SMALL_FILE_THRESHOLD_MB = 1.0
SCAN_FILE_TIMEOUT_SECONDS = 300  # 5 min timeout per file
MAX_RECORDS_IN_MEMORY = 1000      # Cache only recent 1000 records
MAX_ERRORS_IN_MEMORY = 100        # Keep only recent 100 errors

# ── 分级日志工具 - 使用 RotatingFileHandler ──
scan_logger = logging.getLogger("rsscan.scan")
scan_logger.setLevel(logging.DEBUG)
_log_dir = Path("./logs")
_log_dir.mkdir(parents=True, exist_ok=True)
if not any(
    isinstance(h, RotatingFileHandler) and getattr(h, "baseFilename", "").endswith("scan_detail.log")
    for h in scan_logger.handlers
):
    # 10MB per file, keep 5 files (50MB total)
    _fh = RotatingFileHandler(
        _log_dir / "scan_detail.log", 
        encoding="utf-8", 
        maxBytes=10*1024*1024,
        backupCount=5
    )
    _fh.setLevel(logging.WARNING)  # Only log warnings/errors to reduce volume
    _fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s",
                                       datefmt="%Y-%m-%d %H:%M:%S"))
    scan_logger.addHandler(_fh)


def _log_scan(level: str, category: str, file_path: str, detail: str = "", sample_rate: float = 0.1):
    """Sampled logging to prevent explosion. Only log warnings/errors at full rate."""
    if level != "info" or (detail == "SUCCESS" and time.time() % (1/sample_rate) > 1):
        msg = f"[{category}] {file_path} | {detail}"
        if level == "error":
            scan_logger.error(msg)
        elif level == "warning":
            scan_logger.warning(msg)
        else:
            scan_logger.debug(msg)


_LEVEL_KEYWORDS = {
    "L1A": re.compile(r"\bL1A\b", re.I),
    "L1B": re.compile(r"\bL1B\b", re.I),
    "L1C": re.compile(r"\bL1C\b", re.I),
    "L2A": re.compile(r"\bL2A\b", re.I),
    "L2": re.compile(r"\bL2\b", re.I),
    "L3": re.compile(r"\bL3\b", re.I),
}

_FUSION_CATEGORIES = {"Mosaic_Product", "Fusion_Product", "Pansharpened"}


def _derive_product_level(category: str, scores: Dict[str, float]) -> str:
    """从分类结果推导业务阶段（生产流程中的角色）。

    映射关系:
    - Training_Sample → 训练样本切片
    - Classification_Result → 分类结果
    - Mask_Product → 掩膜产品
    - Fusion_Product / Mosaic_Product → 融合/拼接影像
    - Index_Product → 指数产品
    - Resampled_Product → 重采样产品
    - Cropped_Product → 裁剪产品
    - MultiTemporal_Composite → 多时相合成
    - DEM → DEM/高程
    - SAR_* → SAR产品
    - Hyperspectral → 高光谱原始数据
    - 其他 Multispectral/Raw/Sentinel/Landsat/MODIS → 原始影像
    """
    # 业务阶段映射表（按优先级排序）
    STAGE_MAP = [
        ("Training_Sample", "训练样本切片"),
        ("Classification_Result", "分类结果"),
        ("Mask_Product", "掩膜产品"),
        ("Index_Product", "指数产品"),
        ("Fusion_Product", "融合影像"),
        ("Pansharpened", "融合影像"),
        ("Mosaic_Product", "拼接影像"),
        ("MultiTemporal_Composite", "多时相合成"),
        ("Resampled_Product", "重采样产品"),
        ("Cropped_Product", "裁剪产品"),
        ("DEM", "DEM/高程"),
        ("SAR", "SAR产品"),
        ("Hyperspectral", "高光谱原始数据"),
    ]
    for key, label in STAGE_MAP:
        if key in category:
            return label
    # 卫星原始数据
    for kw in ("Sentinel", "Landsat", "MODIS", "Gaofen", "Ziyuan", "Multispectral", "Raw"):
        if kw in category:
            return "原始影像"
    if "Processed" in category:
        return "已加工产品"
    return "未识别"


def _derive_data_product_level(scores: Dict[str, float], filename: str) -> str:
    """从 score 字典 + 文件名中推导 L1A/L1B/L1C/L2A 等。

    要求得分高于阈值,避免 KB 弱匹配渗透出来的假信号。
    """
    MIN_SCORE = 0.3
    candidates = [(lvl, scores.get(lvl, 0.0)) for lvl in ("L1A", "L1B", "L1C", "L2A", "L2", "L3")]
    candidates = [(lvl, s) for lvl, s in candidates if s >= MIN_SCORE]
    if candidates:
        candidates.sort(key=lambda x: x[1], reverse=True)
        return candidates[0][0]
    for lvl, pat in _LEVEL_KEYWORDS.items():
        if pat.search(filename):
            return lvl
    return ""


def _summarize_reasons(reasons: List[Dict[str, Any]]) -> str:
    """挑前 3 条 weight 最大的规则,拼成简短摘要给前端列展示。"""
    if not reasons:
        return ""
    top = sorted(reasons, key=lambda r: r.get("weight", 0), reverse=True)[:3]
    return " | ".join(r.get("rule_id", "") for r in top if r.get("rule_id"))


def _build_anomaly_flag(result: RSResult) -> str:
    parts: List[str] = []
    fv = result.feature_vector
    if not fv.spatial.extent_wgs84:
        parts.append("无有效地理坐标")
    # 不再报告"疑似无效小文件" - 小文件可能是训练样本
    if result.reasoning.ambiguous:
        parts.append("分类存在歧义")
    if result.reasoning.confidence < 0.2 and result.reasoning.category == "Unknown":
        parts.append("无法识别")
    # warnings 里的 mutually_exclusive_high 也算异常
    for w in result.reasoning.warnings:
        if w.startswith("mutually_exclusive_high"):
            parts.append("互斥类别同时高分")
            break
    return " | ".join(dict.fromkeys(parts))


def _derive_production_stage(rec: Dict[str, Any]) -> str:
    """推导遥感生产流程阶段。"""
    cat = rec.get("image_category", "")
    stage_map = {
        "Training_Sample": "分割样本/训练数据",
        "Classification_Result": "分类结果",
        "Mask_Product": "掩膜产品",
        "Fusion_Product": "融合影像",
        "Mosaic_Product": "拼接影像",
        "MultiTemporal_Composite": "多时相合成",
        "Resampled_Product": "重采样产品",
        "Cropped_Product": "裁剪产品",
        "Index_Product": "指数产品",
    }
    for key, label in stage_map.items():
        if key in cat:
            return label
    # 卫星原始影像
    if any(kw in cat for kw in ("Sentinel", "Landsat", "MODIS", "Gaofen", "Ziyuan", "Raw", "SAR", "Multispectral")):
        return "原始影像"
    if "DEM" in cat:
        return "DEM/高程"
    if "Hyperspectral" in cat:
        return "高光谱原始数据"
    return "未识别"


def _derive_data_usage(rec: Dict[str, Any]) -> str:
    """推导数据用途。"""
    cat = rec.get("image_category", "")
    if "Training_Sample" in cat:
        return "深度学习训练"
    if "Classification_Result" in cat:
        return "土地覆盖分析"
    if "Index_Product" in cat:
        return "植被/指数监测"
    if "Mask_Product" in cat:
        return "质量控制/掩膜"
    if "DEM" in cat:
        return "地形分析"
    if "Fusion" in cat or "Mosaic" in cat:
        return "高分辨率制图"
    if "MultiTemporal" in cat:
        return "时间序列分析"
    if "SAR" in cat:
        return "雷达遥感分析"
    if "Hyperspectral" in cat:
        return "精细地物识别"
    if any(kw in cat for kw in ("Sentinel", "Landsat", "MODIS", "Raw", "Multispectral")):
        return "通用遥感分析"
    return "通用数据"


def _is_stage(rec: Dict[str, Any], stage: str) -> bool:
    """判断是否属于某生产阶段。"""
    cat = rec.get("image_category", "")
    stage_patterns = {
        "Raw": ("Raw", "Raw_Imagery"),
        "Fusion": ("Fusion_Product", "Pansharpened"),
        "Resample": ("Resampled_Product",),
        "Classification": ("Classification_Result",),
        "Training_Sample": ("Training_Sample",),
    }
    patterns = stage_patterns.get(stage, (stage,))
    return any(p in cat for p in patterns)


def _result_to_record(result: RSResult) -> ImageRecord:
    fv = result.feature_vector
    reasoning = result.reasoning

    extent = fv.spatial.extent_wgs84 or (0.0, 0.0, 0.0, 0.0)
    px_x = fv.spatial.pixel_size_x_native or 0.0
    px_y = fv.spatial.pixel_size_y_native or 0.0
    px_m = fv.spatial.pixel_size_x_m

    product_level = _derive_product_level(reasoning.category, reasoning.scores)
    data_product_level = _derive_data_product_level(reasoning.scores, fv.file_meta.name)

    # 波段详情
    band_stats = []
    for b in fv.bands[:20]:  # 最多20个波段
        band_stats.append({
            "index": b.index,
            "data_type": b.data_type,
            "min": round(b.stats_min, 6) if b.stats_min is not None else None,
            "max": round(b.stats_max, 6) if b.stats_max is not None else None,
            "mean": round(b.stats_mean, 6) if b.stats_mean is not None else None,
            "std": round(b.stats_stddev, 6) if b.stats_stddev is not None else None,
            "nodata": b.nodata,
        })

    # 数据类型集合
    data_type = ", ".join(sorted(fv.dtype_set())[:5]) if fv.dtype_set() else ""

    # 压缩信息
    comp_info = fv.compression.algorithm or ""
    tiled = fv.compression.tiled
    block_size = list(fv.compression.block_size) if fv.compression.block_size else []
    ov_factors = fv.overview_summary.get("factors", []) if fv.overview_summary else []

    # 投影名
    proj_name = fv.projection.projection_name or ""

    # 卫星/传感器推导
    satellite = _derive_satellite(reasoning.category, reasoning.scores, fv.file_meta.name)
    sensor = _derive_sensor(reasoning.category, fv)

    # 物理属性 (从规则引擎后处理透传, 如 Multispectral)
    physical_type = getattr(reasoning, 'data_type', '') or ''

    return ImageRecord(
        file_name=fv.file_meta.name,
        file_path=fv.file_meta.path,
        file_size_mb=fv.file_meta.size_mb,
        width=fv.raster.get("width", 0),
        height=fv.raster.get("height", 0),
        band_count=fv.raster.get("band_count", 0),
        resolution_x=round(px_x, 6),
        resolution_y=round(px_y, 6),
        extent_min_x=extent[0],
        extent_min_y=extent[1],
        extent_max_x=extent[2],
        extent_max_y=extent[3],
        projection=fv.projection.wkt,
        created_time=fv.file_meta.mtime,
        image_category=reasoning.category,
        product_level=product_level,
        driver_name=fv.driver.get("short", "UNKNOWN"),
        status="OK" if reasoning.category != "Unknown" else "SKIPPED",
        message="" if reasoning.category != "Unknown" else "; ".join(fv.diagnostics[:3]),
        data_product_level=data_product_level,
        anomaly_flag=_build_anomaly_flag(result),
        confidence=reasoning.confidence,
        ambiguous=reasoning.ambiguous,
        reasoning_summary=_summarize_reasons(reasoning.reasons),
        runner_ups=[list(x) for x in reasoning.runner_ups],
        reasons=reasoning.reasons,
        warnings=reasoning.warnings,
        scores=reasoning.scores,
        # 新增详情字段
        data_type=data_type,
        nodata_value=fv.nodata_summary.get("values", [None])[0] if fv.nodata_summary.get("values") else None,
        compression=comp_info,
        has_overviews=fv.overview_summary.get("any", False) if fv.overview_summary else False,
        overview_factors=ov_factors,
        tiled=tiled,
        block_size=block_size,
        projection_name=proj_name,
        epsg=fv.projection.epsg,
        pixel_size_m=px_m,
        satellite=satellite,
        sensor=sensor,
        metadata_domains=fv.metadata_domains,
        subdatasets=[{
            "var_name": sd.var_name,
            "shape_hint": list(sd.shape_hint) if sd.shape_hint else None,
            "description": sd.description[:200] if sd.description else "",
            "open_ok": sd.open_ok,
        } for sd in fv.subdatasets[:50]],
        band_stats=band_stats,
        physical_type=physical_type,
    )


def _failed_record(file_path: Path, message: str) -> ImageRecord:
    try:
        st = file_path.stat()
        size_mb = round(st.st_size / (1024 * 1024), 6)
        ts = st.st_ctime if os.name == "nt" else st.st_mtime
        ctime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
    except OSError:
        size_mb = 0.0
        ctime = ""
    return ImageRecord(
        file_name=file_path.name,
        file_path=str(file_path),
        file_size_mb=size_mb,
        width=0, height=0, band_count=0,
        resolution_x=0.0, resolution_y=0.0,
        extent_min_x=0.0, extent_min_y=0.0,
        extent_max_x=0.0, extent_max_y=0.0,
        projection="",
        created_time=ctime,
        image_category="Unknown",
        product_level="Unknown",
        driver_name="UNKNOWN",
        status="SKIPPED",
        message=message,
    )


def _derive_satellite(category: str, scores: Dict[str, float], filename: str) -> str:
    """从分类结果和文件名推导卫星。"""
    satellite_map = {
        "Sentinel1": "Sentinel-1",
        "Sentinel2": "Sentinel-2",
        "Landsat": "Landsat",
        "MODIS": "MODIS",
        "Gaofen": "高分系列",
        "Ziyuan": "资源系列",
    }
    for key, label in satellite_map.items():
        if key in category:
            return label
        if any(key.lower() in k.lower() for k in scores):
            return label
    # 文件名回退
    name_lower = filename.lower()
    if "sentinel-1" in name_lower or "s1" in name_lower:
        return "Sentinel-1"
    if "sentinel-2" in name_lower or "s2" in name_lower:
        return "Sentinel-2"
    if "landsat" in name_lower or "lc08" in name_lower or "lc09" in name_lower:
        return "Landsat"
    if "modis" in name_lower or "mod" in name_lower:
        return "MODIS"
    if "gf" in name_lower:
        return "高分系列"
    return ""


def _derive_sensor(category: str, fv) -> str:
    """推导传感器类型。"""
    if "SAR" in category:
        if "SLC" in category:
            return "SAR (SLC)"
        return "SAR (GRD)"
    if "Multispectral" in category or any("sentinel" in k.lower() for k in fv.file_meta.filename_hint):
        if "sentinel2" in fv.file_meta.filename_hint:
            return "MSI"
        if "landsat" in fv.file_meta.filename_hint:
            return "OLI/TIRS"
        return "多光谱"
    if "Hyperspectral" in category:
        return "高光谱"
    if "DEM" in category:
        return "InSAR/测高"
    if "Thermal" in category:
        return "热红外"
    return ""


class ScanManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()

        self.status = "idle"
        self.progress = 0.0
        self.scanned = 0
        self.identified = 0
        self.skipped = 0
        self.total_files = 0
        self.current_file = ""

        # ── Bounded memory: keep only recent records/errors ──
        self.records: List[Dict[str, Any]] = []
        self.errors: List[Dict[str, Any]] = []
        
        # ── Database for persistence ──
        self._db_path = Path("./logs/scan_results.db")
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

        # 实例化一次,所有 run 共用 (KB / 规则集只读)
        self._pipeline: Optional[RSPipeline] = None

    def _init_db(self):
        """Initialize SQLite database for persistent storage."""
        try:
            conn = sqlite3.connect(str(self._db_path), timeout=30)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS image_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    file_name TEXT,
                    file_path TEXT UNIQUE,
                    file_size_mb REAL,
                    width INTEGER,
                    height INTEGER,
                    band_count INTEGER,
                    resolution_x REAL,
                    resolution_y REAL,
                    extent_min_x REAL,
                    extent_min_y REAL,
                    extent_max_x REAL,
                    extent_max_y REAL,
                    projection TEXT,
                    created_time TEXT,
                    image_category TEXT,
                    product_level TEXT,
                    driver_name TEXT,
                    status TEXT,
                    message TEXT,
                    data_product_level TEXT,
                    anomaly_flag TEXT,
                    confidence REAL,
                    ambiguous BOOLEAN,
                    reasoning_summary TEXT,
                    runner_ups TEXT,
                    reasons TEXT,
                    warnings TEXT,
                    scores TEXT
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_file_path ON image_records(file_path)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_status ON image_records(status)")
            conn.commit()
            conn.close()
        except Exception as e:
            logger.warning("Failed to initialize database: %s", e)

    def _save_to_db(self, rec: Dict[str, Any]):
        """Save record to database asynchronously to avoid blocking scan."""
        try:
            conn = sqlite3.connect(str(self._db_path), timeout=5)
            conn.execute("""
                INSERT OR IGNORE INTO image_records (
                    file_name, file_path, file_size_mb, width, height, band_count,
                    resolution_x, resolution_y, extent_min_x, extent_min_y,
                    extent_max_x, extent_max_y, projection, created_time,
                    image_category, product_level, driver_name, status, message,
                    data_product_level, anomaly_flag, confidence, ambiguous,
                    reasoning_summary, runner_ups, reasons, warnings, scores
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                rec.get("file_name"), rec.get("file_path"), rec.get("file_size_mb"),
                rec.get("width"), rec.get("height"), rec.get("band_count"),
                rec.get("resolution_x"), rec.get("resolution_y"),
                rec.get("extent_min_x"), rec.get("extent_min_y"),
                rec.get("extent_max_x"), rec.get("extent_max_y"),
                rec.get("projection"), rec.get("created_time"),
                rec.get("image_category"), rec.get("product_level"),
                rec.get("driver_name"), rec.get("status"), rec.get("message"),
                rec.get("data_product_level"), rec.get("anomaly_flag"),
                rec.get("confidence"), rec.get("ambiguous"),
                rec.get("reasoning_summary"),
                json.dumps(rec.get("runner_ups", [])),
                json.dumps(rec.get("reasons", [])),
                json.dumps(rec.get("warnings", [])),
                json.dumps(rec.get("scores", {}))
            ))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug("DB save failed: %s", e)

    def _push_record_bounded(self, rec: Dict[str, Any]):
        """Keep only recent records in memory while persisting to DB."""
        with self._lock:
            self.records.append(rec)
            if len(self.records) > MAX_RECORDS_IN_MEMORY:
                self.records.pop(0)
        self._save_to_db(rec)

    def _push_error_bounded(self, rec: Dict[str, Any]):
        """Keep only recent errors in memory."""
        with self._lock:
            self.errors.append(rec)
            if len(self.errors) > MAX_ERRORS_IN_MEMORY:
                self.errors.pop(0)

    def start(self, scan_root: str, exclude_dirs: Optional[List[str]] = None, supported_ext=None):
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise RuntimeError("Scan already running")
            self._stop_event.clear()
            self._pause_event.clear()
            self.status = "running"
            self.progress = 0.0
            self.scanned = 0
            self.identified = 0
            self.skipped = 0
            self.total_files = 0
            self.current_file = ""
            self.records = []
            self.errors = []
            self._thread = threading.Thread(
                target=self._run_scan, args=(scan_root, exclude_dirs, supported_ext), daemon=True
            )
            self._thread.start()

    def pause(self):
        with self._lock:
            if self.status != "running":
                return
            self._pause_event.set()
            self.status = "paused"

    def resume(self):
        with self._lock:
            if self.status != "paused":
                return
            self._pause_event.clear()
            self.status = "running"

    def stop(self):
        self._stop_event.set()
        self._pause_event.clear()
        with self._lock:
            self.status = "stopping"

    # ────────────────────── 核心扫描 (两阶段: 计数→处理) ──────────────────────

    def _build_pipeline(self, base_cfg: ScanConfig) -> RSPipeline:
        kb_yaml = Path(__file__).resolve().parent.parent / "rs_scan" / "kb" / "products.yaml"
        return RSPipeline(
            cfg=base_cfg,
            kb_path=kb_yaml if kb_yaml.exists() else None,
            stats_approx=True,
            compute_stats=False,  # Disable expensive statistics by default
        )

    def _run_scan(self, scan_root: str, exclude_dirs: Optional[List[str]], supported_ext):
        try:
            base_cfg = ScanConfig()
            if supported_ext:
                base_cfg.supported_extensions = {str(ext).lower() for ext in supported_ext}
            if exclude_dirs:
                base_cfg.exclude_dirs = list(exclude_dirs)
            if scan_root:
                base_cfg.scan_root = Path(scan_root)

            if not base_cfg.scan_root.exists() or not base_cfg.scan_root.is_dir():
                raise FileNotFoundError(
                    f"Scan root does not exist or is not a directory: {base_cfg.scan_root}"
                )

            scanner = Scanner(base_cfg)
            
            # ── 阶段 1: 快速扫描全部文件, 得到 total_files ──
            _log_scan("info", "PHASE1_START", str(base_cfg.scan_root), "阶段1: 快速扫描文件列表")
            
            all_files = []
            file_iterator = scanner.iter_files_robust() if hasattr(scanner, 'iter_files_robust') else scanner.iter_files()
            for file_path in file_iterator:
                if self._stop_event.is_set():
                    break
                all_files.append(file_path)
                # 每1000个文件更新一次进度
                if len(all_files) % 1000 == 0:
                    with self._lock:
                        self.scanned = len(all_files)
                    _log_scan("info", "PHASE1_COUNT", "", f"已发现 {len(all_files)} 文件")
            
            total_files = len(all_files)
            with self._lock:
                self.scanned = 0
                self.identified = 0
                self.skipped = 0
                self.total_files = total_files
                self.current_file = ""
                self.progress = 0.0
            
            _log_scan("info", "PHASE1_DONE", "", f"阶段1完成: 共 {total_files} 个文件待处理")
            
            if total_files == 0:
                with self._lock:
                    self.status = "completed"
                    self.progress = 100.0
                return
            
            # ── 阶段 1.5: 按目录分组做宏观分析 (FolderContext) ──
            _log_scan("info", "PHASE1.5_FOLDER_ANALYSIS", "", "对目录做宏观分析...")
            from collections import defaultdict as _defaultdict
            dir_groups: Dict[Path, List[Path]] = _defaultdict(list)
            for fp in all_files:
                dir_groups[fp.parent].append(fp)
            for d, files in dir_groups.items():
                scanner.analyze_folder_context(d, files)
            _log_scan("info", "PHASE1.5_DONE", "", f"分析了 {len(dir_groups)} 个目录")
            
            # ── 阶段 2: 逐文件处理, 进度 = processed / total ──
            _log_scan("info", "PHASE2_START", "", f"阶段2: 开始处理 {total_files} 个文件")
            
            if self._pipeline is None:
                self._pipeline = self._build_pipeline(base_cfg)

            processed = 0
            current_file = ""
            
            # Use ThreadPoolExecutor to enforce timeout on GDAL operations
            with ThreadPoolExecutor(max_workers=1) as executor:
                for file_path in all_files:
                    while self._pause_event.is_set() and not self._stop_event.is_set():
                        time.sleep(0.2)
                    if self._stop_event.is_set():
                        break

                    if not os.access(str(file_path), os.R_OK):
                        self._skip(file_path, "SKIP_PERMISSION", "权限不足: 文件不可读")
                        continue

                    try:
                        # 获取该文件所在目录的 FolderContext (阶段1.5分析的结果)
                        folder_ctx = scanner.get_folder_context(file_path)
                        future = executor.submit(self._pipeline.classify_file, file_path, folder_ctx)
                        result = future.result(timeout=SCAN_FILE_TIMEOUT_SECONDS)
                        
                        rec = _result_to_record(result)
                        if rec.status == "OK":
                            self._push_record_bounded(rec.__dict__)
                            with self._lock:
                                self.identified += 1
                            _log_scan(
                                "info", "SUCCESS", str(file_path),
                                f"类型={rec.image_category} 置信度={rec.confidence:.2f} "
                                f"产品={rec.product_level} 级别={rec.data_product_level} "
                                f"波段={rec.band_count}"
                            )
                            if rec.anomaly_flag:
                                _log_scan("warning", "ANOMALY", str(file_path), rec.anomaly_flag)
                        else:
                            self._skip(file_path, "SKIP_CORRUPT", rec.message or "无法解析")
                    except FuturesTimeoutError:
                        self._skip(file_path, "SKIP_TIMEOUT", f"处理超时({SCAN_FILE_TIMEOUT_SECONDS}s), GDAL 操作被中止")
                    except PermissionError as err:
                        self._skip(file_path, "SKIP_PERMISSION", "权限不足: 文件不可访问", err)
                    except FileNotFoundError as err:
                        self._skip(file_path, "SKIP_NOTFOUND", "扫描过程中文件消失", err)
                    except Exception as e:
                        self._skip(file_path, "SKIP_CORRUPT", str(e), e)
                    finally:
                        processed += 1
                        with self._lock:
                            self.scanned = processed
                            self.current_file = str(file_path)
                            if total_files > 0:
                                self.progress = round(processed / total_files * 100, 1)
                        if processed % 50 == 0:
                            _log_scan("info", "PROGRESS", "", f"已处理 {processed}/{total_files} ({self.progress:.1f}%)")

            with self._lock:
                if self._stop_event.is_set():
                    self.status = "stopped"
                else:
                    self.status = "completed"
                    self.progress = 100.0
                    self._save_scan_log()

        except Exception as e:
            with self._lock:
                self.status = "error"
                self._push_error_bounded({"message": str(e), "trace": traceback.format_exc()})

    # ──────────────────── 辅助 ────────────────────

    def _skip(self, file_path: Path, category: str, msg: str, err: Exception | None = None):
        rec = _failed_record(file_path, msg)
        self._push_record_bounded(rec.__dict__)
        self._push_error_bounded({**rec.__dict__, "trace": traceback.format_exc() if err else ""})
        with self._lock:
            self.skipped += 1
        _log_scan("warning", category, str(file_path), msg)

    def _save_scan_log(self):
        """Save summary to log file. Full data is already in database."""
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        log_dir = Path("./logs")
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"scan_summary_{ts}.json"
        
        # Query anomaly records from database
        anomaly_count = 0
        try:
            conn = sqlite3.connect(str(self._db_path), timeout=5)
            cursor = conn.execute("SELECT COUNT(*) FROM image_records WHERE anomaly_flag IS NOT NULL AND anomaly_flag != ''")
            anomaly_count = cursor.fetchone()[0]
            conn.close()
        except Exception as e:
            logger.debug("Failed to count anomalies: %s", e)
        
        log_entry = {
            "timestamp": datetime.datetime.now().isoformat(),
            "status": self.status,
            "progress": self.progress,
            "total_scanned": self.scanned,
            "total_identified": self.identified,
            "total_skipped": self.skipped,
            "total_anomaly": anomaly_count,
            "database_path": str(self._db_path),
            "recent_records": self.records,  # Last N records in memory
            "recent_errors": self.errors,    # Last M errors in memory
        }
        try:
            log_path.write_text(json.dumps(log_entry, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.info(
                "Scan log saved: %s (total=%d, ok=%d, skip=%d, anomaly=%d)",
                log_path, self.scanned, self.identified, self.skipped, anomaly_count,
            )
        except Exception as e:
            logger.warning("Failed to save scan log: %s", e)

    # ──────────────────── 线程安全读取 ────────────────────

    def get_status(self):
        with self._lock:
            return {
                "status": self.status,
                "progress": self.progress,
                "scanned": self.scanned,
                "identified": self.identified,
                "skipped": self.skipped,
                "total_files": self.total_files,
                "current_file": self.current_file,
            }

    def list_images(self, page: int = 1, page_size: int = 20,
                    search: Optional[str] = None, image_type: Optional[str] = None,
                    *, include_reasoning: bool = False):
        with self._lock:
            items = list(self.records)
        if search:
            s = search.lower()
            items = [
                it for it in items
                if s in it.get("file_name", "").lower() or s in it.get("file_path", "").lower()
            ]
        if image_type:
            items = [it for it in items if it.get("image_category") == image_type]
        total = len(items)
        start = (page - 1) * page_size
        end = start + page_size
        page_items = items[start:end]
        if not include_reasoning:
            # 列表接口默认不返回大字段,降低传输体积
            page_items = [
                {k: v for k, v in it.items() if k not in ("reasons", "warnings", "scores")}
                for it in page_items
            ]
        return {"total": total, "page": page, "page_size": page_size, "items": page_items}

    def get_reasoning(self, file_path: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            for it in self.records:
                if it.get("file_path") == file_path:
                    rec = it
                    # 构建完整的遥感影像详情
                    extent_raw = [
                        rec.get("extent_min_x", 0), rec.get("extent_min_y", 0),
                        rec.get("extent_max_x", 0), rec.get("extent_max_y", 0),
                    ]
                    return {
                        # 基础信息
                        "file_path": rec.get("file_path"),
                        "file_name": rec.get("file_name"),
                        "file_size_mb": rec.get("file_size_mb", 0),
                        "created_time": rec.get("created_time", ""),
                        "driver_name": rec.get("driver_name", ""),
                        # Raster信息
                        "width": rec.get("width", 0),
                        "height": rec.get("height", 0),
                        "band_count": rec.get("band_count", 0),
                        "data_type": rec.get("data_type", ""),
                        "nodata_value": rec.get("nodata_value"),
                        "compression": rec.get("compression", ""),
                        "has_overviews": rec.get("has_overviews", False),
                        "overview_factors": rec.get("overview_factors", []),
                        "tiled": rec.get("tiled", False),
                        "block_size": rec.get("block_size", []),
                        # 空间信息
                        "projection": rec.get("projection", ""),
                        "projection_name": rec.get("projection_name", ""),
                        "epsg": rec.get("epsg"),
                        "extent_wgs84": extent_raw,
                        "resolution_x": rec.get("resolution_x", 0),
                        "resolution_y": rec.get("resolution_y", 0),
                        "pixel_size_m": rec.get("pixel_size_m"),
                        # 遥感产品信息
                        "category": rec.get("image_category"),
                        "production_stage": rec.get("production_stage", _derive_production_stage(rec)),
                        "data_usage": rec.get("data_usage", _derive_data_usage(rec)),
                        "physical_type": rec.get("physical_type", ""),
                        "satellite": rec.get("satellite", ""),
                        "sensor": rec.get("sensor", ""),
                        "data_product_level": rec.get("data_product_level", ""),
                        "processing_traces": rec.get("processing_traces", []),
                        "is_raw": _is_stage(rec, "Raw"),
                        "is_fusion": _is_stage(rec, "Fusion"),
                        "is_resampled": _is_stage(rec, "Resample"),
                        "is_classification": _is_stage(rec, "Classification"),
                        "is_training_sample": _is_stage(rec, "Training_Sample"),
                        # 统计信息
                        "band_stats": rec.get("band_stats", []),
                        # 推理
                        "confidence": rec.get("confidence", 0.0),
                        "ambiguous": rec.get("ambiguous", False),
                        "runner_ups": rec.get("runner_ups", []),
                        "reasons": rec.get("reasons", []),
                        "warnings": rec.get("warnings", []),
                        "scores": rec.get("scores", {}),
                        # 元数据
                        "metadata_domains": rec.get("metadata_domains", {}),
                        "subdatasets": rec.get("subdatasets", []),
                    }
        return None

    def statistics(self):
        with self._lock:
            cat: Dict[str, int] = {}
            level: Dict[str, int] = {}
            for it in self.records:
                cat[it.get("image_category", "Unknown")] = cat.get(it.get("image_category", "Unknown"), 0) + 1
                level[it.get("product_level", "Unknown")] = level.get(it.get("product_level", "Unknown"), 0) + 1
            return {"distribution": cat, "level": level}

    def geo_features(self):
        with self._lock:
            feats = []
            for it in self.records:
                if it.get("status") == "OK":
                    feats.append({
                        "file_name": it.get("file_name"),
                        "extent": [it.get("extent_min_x", 0), it.get("extent_min_y", 0),
                                   it.get("extent_max_x", 0), it.get("extent_max_y", 0)],
                        "image_category": it.get("image_category"),
                        "product_level": it.get("product_level"),
                        "band_count": it.get("band_count", 0),
                        "confidence": it.get("confidence", 0.0),
                    })
            return feats

    def export_csv_bytes(self):
        """Stream CSV export from database to avoid OOM."""
        try:
            import io as _io
            buf = _io.StringIO()
            
            # Write header
            headers = [
                "file_name", "file_path", "file_size_mb", "width", "height", "band_count",
                "resolution_x", "resolution_y", "extent_min_x", "extent_min_y",
                "extent_max_x", "extent_max_y", "projection", "created_time",
                "image_category", "product_level", "driver_name", "status", "message",
                "data_product_level", "anomaly_flag", "confidence", "ambiguous"
            ]
            buf.write(",".join(f'"{h}"' for h in headers) + "\n")
            
            # Stream records from database
            try:
                conn = sqlite3.connect(str(self._db_path), timeout=30)
                cursor = conn.execute(
                    f"SELECT {','.join(headers)} FROM image_records ORDER BY created_at DESC"
                )
                for row in cursor.fetchall():
                    # Escape CSV values
                    values = [
                        f'"{str(v).replace(chr(34), chr(34)+chr(34))}"' if v is not None else '""'
                        for v in row
                    ]
                    buf.write(",".join(values) + "\n")
                conn.close()
            except Exception as e:
                logger.warning("DB streaming failed: %s, falling back to memory", e)
                with self._lock:
                    for it in self.records:
                        values = [str(it.get(h, "")).replace('"', '""') for h in headers]
                        buf.write(",".join(f'"{v}"' for v in values) + "\n")
            
            return buf.getvalue().encode("utf-8-sig")
        except Exception as e:
            logger.warning("CSV export failed: %s", e)
            return b"\xef\xbb\xbf"


scan_manager = ScanManager()
