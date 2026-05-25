from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set


SUPPORTED_EXTENSIONS: Set[str] = {
    ".tif",
    ".tiff",
    ".img",
    ".jp2",
    ".hdf",
    ".nc",
}

# ── 影像产品等级关键词表（新增，用于产品级别识别） ──
PRODUCT_LEVEL_KEYWORDS: Dict[str, List[str]] = {
    "L1A": ["l1a", "level1a", "level-1a", "raw"],
    "L1B": ["l1b", "level1b", "level-1b"],
    "L2A": ["l2a", "level2a", "level-2a", "sr", "surface_reflectance"],
    "正射校正": ["ortho", "orthorectify", "orthorectified", "正射", "dom"],
    "大气校正": ["atcor", "atmospheric_correction", "大气校正", "ac"],
    "融合产品": ["pansharpen", "融合", "sharp", "fusion"],
}

# ── 通用融合影像判定阈值（新增，替代原代码硬编码） ──
FUSION_RESOLUTION_RATIO: float = 0.5       # 分辨率优于原始多光谱的 1/2 判定为融合
GENERAL_FUSION_MAX_RESOLUTION: float = 1.0 # 未知载荷时，分辨率 ≤ 1m 候选
GENERAL_FUSION_MAX_BANDS: int = 4          # 未知载荷时，波段数 ≤ 4 候选

# ── 影像异常交叉校验阈值（新增） ──
RESOLUTION_ANOMALY_RATIO: float = 2.0      # 实际分辨率偏离标准分辨率超过此倍数记异常

# ── 文件过滤规则（新增，优化扫描效率） ──
FRAGMENT_FILE_SIZE_THRESHOLD: int = 1024   # 小于 1KB 视为碎片文件
TEMP_FILE_PATTERNS: Set[str] = {
    ".tmp", ".temp", ".bak", ".swp", ".gdb", ".lock",
    ".aux.xml", ".ovr", ".msk",
}
EXCLUDE_FILE_PREFIXES: List[str] = [
    "~$", ".~", "thumbs", ".goutputstream",
]
EXCLUDE_FILE_SUFFIXES: Set[str] = {
    ".xml", ".tfw", ".tifw", ".tiffw",
    ".pgw", ".jgw", ".jpw", ".hdr", ".hdfw",
    ".ncw", ".imgw",
}


@dataclass
class ClassificationConfig:
    """Configurable rules for image type detection."""

    sar_driver_keywords: List[str] = field(default_factory=lambda: ["SAR", "SENTINEL1", "RADARSAT", "ALOS"])
    sar_name_keywords: List[str] = field(default_factory=lambda: ["sar", "s1", "sentinel1", "radar"])
    hyperspectral_band_threshold: int = 100
    multispectral_band_min: int = 4
    multispectral_band_max: int = 20
    optical_name_keywords: List[str] = field(default_factory=lambda: ["optical", "landsat", "sentinel2", "planet", "gf"])
    mosaic_name_keywords: List[str] = field(default_factory=lambda: ["mosaic", "fusion", "pan", "pansharpen", "merge", "stitched", "拼接", "融合"])
    mosaic_driver_keywords: List[str] = field(default_factory=lambda: ["VRT"])


@dataclass
class ScanConfig:
    """Main runtime config for server deployment."""

    scan_root: Path = Path("./data")
    output_csv: Path = Path("./output/rs_scan_report.csv")
    exclude_dirs: List[str] = field(default_factory=lambda: [".git", "__pycache__", "venv", "env", "node_modules", "temp", "tmp"])
    supported_extensions: Set[str] = field(default_factory=lambda: set(SUPPORTED_EXTENSIONS))
    classification: ClassificationConfig = field(default_factory=ClassificationConfig)
    recursive: bool = True


def build_config_from_dict(raw: Dict) -> ScanConfig:
    """Allow future JSON/YAML override while keeping typed config."""

    if not isinstance(raw, dict):
        raw = {}

    cfg = ScanConfig()
    if "scan_root" in raw:
        cfg.scan_root = Path(raw["scan_root"])
    if "output_csv" in raw:
        cfg.output_csv = Path(raw["output_csv"])
    if "exclude_dirs" in raw:
        cfg.exclude_dirs = list(raw["exclude_dirs"])
    if "supported_extensions" in raw:
        normalized: set[str] = set()
        for ext in raw["supported_extensions"]:
            s = str(ext).strip().lower()
            if not s:
                continue
            if not s.startswith("."):
                s = f".{s}"
            normalized.add(s)
        if normalized:
            cfg.supported_extensions = normalized
    if "recursive" in raw:
        cfg.recursive = bool(raw["recursive"])

    cls = raw.get("classification", {})
    if cls:
        c = cfg.classification
        if "sar_driver_keywords" in cls:
            c.sar_driver_keywords = list(cls["sar_driver_keywords"])
        if "sar_name_keywords" in cls:
            c.sar_name_keywords = list(cls["sar_name_keywords"])
        if "hyperspectral_band_threshold" in cls:
            c.hyperspectral_band_threshold = int(cls["hyperspectral_band_threshold"])
        if "multispectral_band_min" in cls:
            c.multispectral_band_min = int(cls["multispectral_band_min"])
        if "multispectral_band_max" in cls:
            c.multispectral_band_max = int(cls["multispectral_band_max"])
        if "optical_name_keywords" in cls:
            c.optical_name_keywords = list(cls["optical_name_keywords"])
        if "mosaic_name_keywords" in cls:
            c.mosaic_name_keywords = list(cls["mosaic_name_keywords"])
        if "mosaic_driver_keywords" in cls:
            c.mosaic_driver_keywords = list(cls["mosaic_driver_keywords"])

    return cfg
