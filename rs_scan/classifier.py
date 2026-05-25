from pathlib import Path
from typing import Any
import re

try:
    from osgeo import gdal
except Exception:  # pragma: no cover - optional runtime dependency
    gdal = None

from rs_scan.config import (
    ClassificationConfig,
    PRODUCT_LEVEL_KEYWORDS,
    FUSION_RESOLUTION_RATIO,
    GENERAL_FUSION_MAX_RESOLUTION,
    GENERAL_FUSION_MAX_BANDS,
    RESOLUTION_ANOMALY_RATIO,
)


# ────────────────────────────────────────────────────────────
# 卫星载荷特性表（v2 — 扩充至主流遥感卫星全系列）
# 用于辅助判断原始/融合影像，以及交叉校验
# ────────────────────────────────────────────────────────────
SATELLITE_PAYLOADS: dict = {
    # ── 中国高分辨率对地观测系列 ──
    "gf1_pms1": {"keywords": ["gf1_pms1", "gf-1_pms1"], "multispectral_bands": 4, "ms_resolution_m": 8, "pan_resolution_m": 2, "sensor": "PMS1"},
    "gf1_pms2": {"keywords": ["gf1_pms2", "gf-1_pms2"], "multispectral_bands": 4, "ms_resolution_m": 4, "pan_resolution_m": 2, "sensor": "PMS2"},
    "gf2_pms1": {"keywords": ["gf2_pms1", "gf-2_pms1"], "multispectral_bands": 4, "ms_resolution_m": 4, "pan_resolution_m": 1, "sensor": "PMS1"},
    "gf2_pms2": {"keywords": ["gf2_pms2", "gf-2_pms2"], "multispectral_bands": 4, "ms_resolution_m": 4, "pan_resolution_m": 1, "sensor": "PMS2"},
    "gf4_pmi":  {"keywords": ["gf4_pmi", "gf-4_pmi"], "multispectral_bands": 5, "ms_resolution_m": 50, "pan_resolution_m": 50, "sensor": "PMI"},
    "gf6_pms":  {"keywords": ["gf6_pms", "gf-6_pms"], "multispectral_bands": 8, "ms_resolution_m": 2, "pan_resolution_m": 1, "sensor": "PMS"},
    "gf7":      {"keywords": ["gf7", "gf-7"], "multispectral_bands": 4, "ms_resolution_m": 3.2, "pan_resolution_m": 0.8, "sensor": "DLC"},
    # ── 资源三号系列 ──
    "zy3_mux":  {"keywords": ["zy3", "zy-3", "资源三号"], "multispectral_bands": 4, "ms_resolution_m": 5.8, "pan_resolution_m": 2.1, "sensor": "MUX"},
    # ── Landsat 系列 ──
    "landsat8": {"keywords": ["landsat8", "landsat-8", "l8", "lc08", "lo08", "lt08"], "multispectral_bands": 8, "ms_resolution_m": 30, "pan_resolution_m": 15, "sensor": "OLI_TIRS"},
    "landsat9": {"keywords": ["landsat9", "landsat-9", "l9", "lc09", "lo09", "lt09"], "multispectral_bands": 8, "ms_resolution_m": 30, "pan_resolution_m": 15, "sensor": "OLI2_TIRS2"},
    # ── 哨兵系列 ──
    "sentinel1": {"keywords": ["sentinel1", "sentinel-1", "s1a", "s1b", "s1"], "multispectral_bands": 1, "ms_resolution_m": 10, "pan_resolution_m": 10, "sensor": "C-SAR", "is_sar": True},
    "sentinel2": {"keywords": ["sentinel2", "sentinel-2", "s2a", "s2b"], "multispectral_bands": 13, "ms_resolution_m": 10, "pan_resolution_m": 10, "sensor": "MSI"},
}


def _contains_any(value: str, keywords: list[str]) -> bool:
    """严格匹配: 优先使用词边界，防止"s1"误匹配"access"。
    
    S1-RS-006: 改进启发式避免误判。
    """
    v = value.lower()
    for kw in keywords:
        k = str(kw).strip().lower()
        if not k:
            continue
        # 总是使用词边界匹配（不再区分关键词长度）
        if re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", v):
            return True
    return False


def _detect_satellite_payload(file_name: str) -> str | None:
    """Match file name against known satellite payload table; return payload key or None."""
    name_lower = file_name.lower()
    for key, info in SATELLITE_PAYLOADS.items():
        if _contains_any(name_lower, info["keywords"]):
            return key
    return None


def _classify_image_type(
    file_name: str,
    driver_name: str,
    band_count: int,
    file_size_mb: float,
    config: ClassificationConfig,
) -> str:
    """三重校验：关键词 + 波段数 + 卫星载荷特性 → 返回影像类型。

    判断优先级：
      1. 处理后二值/分类影像（binary/分类/label/result + 单波段 + <10MB）
      2. 载荷表匹配（SAR仅在标记 is_sar 时判定）
      3. 高光谱（波段数 ≥ 100）
      4. 载荷表光学匹配
      5. SAR关键词+波段数（仅当载荷表匹配非SAR卫星时跳过）
      6. 通用波段数规则
    
    S1-RS-006: 添加载荷表波段数校验防止误判。
    """
    name_lower = file_name.lower()

    # ── 0. 处理后二值/分类影像：binary/分类/label/result + 单波段 + 小文件 ──
    CLASSIFICATION_KEYWORDS = ["binary", "分类", "label", "result", "mask", "segment", "class"]
    if band_count == 1 and file_size_mb < 10.0 and _contains_any(name_lower, CLASSIFICATION_KEYWORDS):
        return "处理后分类影像"

    # ── 1. 匹配卫星载荷特性表（优先级高于SAR关键词） ──
    payload_key = _detect_satellite_payload(file_name)
    if payload_key:
        payload = SATELLITE_PAYLOADS[payload_key]

        # 载荷标记为SAR → SAR雷达影像
        if payload.get("is_sar"):
            # S1-RS-006: 验证波段数与 SAR 载荷一致 (通常1-2波段)
            if band_count in (1, 2):
                return "SAR雷达影像"
            else:
                # 波段数不符，降级为通用判断
                pass
        else:
            # 载荷为光学卫星 → 用载荷波段数判断，禁止标记为SAR
            expected_bands = payload["multispectral_bands"]

            # S1-RS-006: 严格匹配期望波段数
            if band_count == expected_bands:
                return "多光谱影像"
            # 允许全色/真彩色变体
            if band_count in (1, 3):
                return "光学全色/真彩色影像"
            # 容忍 ±2 波段的偏差（少数产品会有配套波段）
            if expected_bands - 2 <= band_count <= expected_bands + 2 and 4 <= band_count <= 99:
                return "多光谱影像"
            # 波段数严重偏离，不符合该载荷特性
            pass

    # ── 2. 高光谱：波段数 ≥ 100 ──
    if band_count >= config.hyperspectral_band_threshold:
        return "高光谱影像"

    # ── 3. SAR 雷达（仅当载荷表未匹配到光学卫星时） ──
    if _contains_any(driver_name, config.sar_driver_keywords) and band_count in (1, 2):
        return "SAR雷达影像"
    if _contains_any(name_lower, config.sar_name_keywords) and band_count in (1, 2):
        return "SAR雷达影像"

    # ── 4. 通用波段数判断（无载荷匹配时） ──
    if band_count in (1, 3):
        return "光学影像"
    if 4 <= band_count <= 99:
        return "多光谱影像"

    return "Unknown"


def _is_fused_image(
    file_name: str,
    driver_name: str,
    band_count: int,
    resolution_x: float,
    config: ClassificationConfig,
) -> str:
    """结合文件名关键词 + 分辨率 + 卫星载荷特性判断是否融合/拼接影像。

    返回: "融合/拼接影像" 或 "原始遥感影像"
    """
    name_lower = file_name.lower()

    # ── 1. 融合关键词匹配 ──
    if _contains_any(name_lower, config.mosaic_name_keywords):
        return "融合/拼接影像"
    if _contains_any(driver_name, config.mosaic_driver_keywords):
        return "融合/拼接影像"

    # ── 2. 高分系列载荷分辨率规则（使用可配置阈值） ──
    payload_key = _detect_satellite_payload(file_name)
    if payload_key and resolution_x > 0:
        payload = SATELLITE_PAYLOADS[payload_key]
        ms_res = payload["ms_resolution_m"]
        if resolution_x <= ms_res * FUSION_RESOLUTION_RATIO:
            return "融合/拼接影像"

    # ── 3. 通用规则（使用可配置常量） ──
    if resolution_x <= GENERAL_FUSION_MAX_RESOLUTION and band_count <= GENERAL_FUSION_MAX_BANDS:
        if not payload_key:
            return "融合/拼接影像"

    return "原始遥感影像"


def _detect_data_product_level(file_name: str) -> str:
    """根据文件名关键词识别数据产品级别。"""
    name_lower = file_name.lower()
    matched = []
    for level_name, keywords in PRODUCT_LEVEL_KEYWORDS.items():
        if _contains_any(name_lower, keywords):
            matched.append(level_name)
    return " / ".join(matched) if matched else "未知"


def _cross_validate_anomaly(
    file_name: str,
    band_count: int,
    resolution_x: float,
) -> str:
    """交叉校验文件名标注与影像实际元数据是否一致。

    返回异常描述字符串（空字符串表示正常）。
    """
    name_lower = file_name.lower()
    flags = []

    # 校验1：卫星载荷波段数一致
    payload_key = _detect_satellite_payload(file_name)
    if payload_key:
        payload = SATELLITE_PAYLOADS[payload_key]
        expected_bands = payload["multispectral_bands"]
        # 如果实际波段数 ≠ 标准波段数 且不在 {1, 3, 4, 5, 8, 13} 中
        if band_count > 0 and band_count != expected_bands:
            # 但允许全色/真彩色波段
            if band_count not in (1, 3):
                flags.append(f"波段异常:文件名标注{expected_bands}波段,实际{band_count}波段")

        # 校验2：分辨率与标准分辨率偏差
        if resolution_x > 0:
            ms_res = payload["ms_resolution_m"]
            ratio = resolution_x / ms_res if ms_res > 0 else 0
            if ratio > RESOLUTION_ANOMALY_RATIO:
                flags.append(f"分辨率异常:标准{ms_res}m,实际{resolution_x}m")
            elif 0 < ratio < 1.0 / RESOLUTION_ANOMALY_RATIO:
                flags.append(f"分辨率异常:疑似融合产品,标准{ms_res}m,实际{resolution_x}m")

    return " | ".join(flags)


def classify_image(
    dataset: Any,
    file_path: Path,
    band_count: int,
    resolution_x: float,
    resolution_y: float,
    file_size_mb: float,
    config: ClassificationConfig,
) -> tuple:
    """主入口：返回 (image_category, product_level, data_product_level, anomaly_flag)。"""
    if gdal is None:
        driver_name = "NO_GDAL"
    else:
        driver_name = dataset.GetDriver().ShortName if dataset.GetDriver() else "UNKNOWN"

    file_name = file_path.name
    image_category = _classify_image_type(file_name, driver_name, band_count, file_size_mb, config)
    product_level = _is_fused_image(file_name, driver_name, band_count, resolution_x, config)
    # 处理后分类影像的产品级别固定为"处理后分类结果"
    if image_category == "处理后分类影像":
        product_level = "处理后分类结果"
    data_product_level = _detect_data_product_level(file_name)
    anomaly_flag = _cross_validate_anomaly(file_name, band_count, resolution_x)

    return image_category, product_level, data_product_level, anomaly_flag

