from __future__ import annotations

import datetime as dt
import logging
import os
from pathlib import Path
from typing import Iterable

try:
    from osgeo import gdal
except Exception:  # pragma: no cover - optional runtime dependency
    gdal = None

from rs_scan.classifier import classify_image
from rs_scan.config import ScanConfig
from rs_scan.models import ImageRecord


logger = logging.getLogger(__name__)


def _format_created_time(path: Path) -> str:
    try:
        stat = path.stat()
        timestamp = stat.st_ctime if os.name == "nt" else stat.st_mtime
        return dt.datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
    except (FileNotFoundError, OSError):
        return ""


def _compute_extent(dataset: gdal.Dataset, width: int, height: int) -> tuple[float, float, float, float, float, float]:
    geo = dataset.GetGeoTransform(can_return_null=True)
    if not geo:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0

    # General affine corner transform, also valid for rotated rasters.
    def pixel_to_geo(px: float, py: float) -> tuple[float, float]:
        x = geo[0] + px * geo[1] + py * geo[2]
        y = geo[3] + px * geo[4] + py * geo[5]
        return x, y

    corners = [
        pixel_to_geo(0, 0),
        pixel_to_geo(width, 0),
        pixel_to_geo(0, height),
        pixel_to_geo(width, height),
    ]
    xs = [p[0] for p in corners]
    ys = [p[1] for p in corners]

    return abs(geo[1]), abs(geo[5]), min(xs), min(ys), max(xs), max(ys)


def _iter_files(scan_root: Path, recursive: bool) -> Iterable[Path]:
    if recursive:
        yield from scan_root.rglob("*")
    else:
        yield from scan_root.glob("*")


def _is_excluded(path: Path, excluded_names: set[str]) -> bool:
    return any(part.lower() in excluded_names for part in path.parts)


def _safe_stat_size(path: Path) -> float:
    try:
        return round(path.stat().st_size / (1024 * 1024), 6)
    except (FileNotFoundError, OSError):
        return 0.0


def _build_failed_record(file_path: Path, message: str) -> ImageRecord:
    return ImageRecord(
        file_name=file_path.name,
        file_path=str(file_path),
        file_size_mb=_safe_stat_size(file_path),
        width=0,
        height=0,
        band_count=0,
        resolution_x=0.0,
        resolution_y=0.0,
        extent_min_x=0.0,
        extent_min_y=0.0,
        extent_max_x=0.0,
        extent_max_y=0.0,
        projection="",
        created_time=_format_created_time(file_path),
        image_category="Unknown",
        product_level="Unknown",
        driver_name="UNKNOWN",
        status="SKIPPED",
        message=message,
    )


def scan_images(config: ScanConfig) -> list[ImageRecord]:
    if gdal is not None:
        gdal.UseExceptions()

    if not config.scan_root.exists():
        raise FileNotFoundError(f"Scan root does not exist: {config.scan_root}")

    records: list[ImageRecord] = []
    excluded_set = {n.lower() for n in config.exclude_dirs}

    for file_path in _iter_files(config.scan_root, config.recursive):
        if not file_path.is_file():
            continue
        if _is_excluded(file_path, excluded_set):
            continue

        ext = file_path.suffix.lower()
        if ext not in config.supported_extensions:
            continue

        ds = None
        try:
            if gdal is None:
                records.append(_build_failed_record(file_path, "GDAL unavailable"))
                continue

            ds = gdal.OpenEx(str(file_path), gdal.OF_RASTER)
            if ds is None:
                records.append(_build_failed_record(file_path, "Cannot open with GDAL (maybe corrupted or unsupported)"))
                continue

            width = ds.RasterXSize
            height = ds.RasterYSize
            band_count = ds.RasterCount
            resolution_x, resolution_y, min_x, min_y, max_x, max_y = _compute_extent(ds, width, height)
            projection = ds.GetProjectionRef() or ""
            file_size_mb = _safe_stat_size(file_path)
            category, level, data_product_level, anomaly_flag = classify_image(
                ds, file_path, band_count, resolution_x, resolution_y, file_size_mb, config.classification
            )
            driver_name = ds.GetDriver().ShortName if ds.GetDriver() else "UNKNOWN"

            records.append(
                ImageRecord(
                    file_name=file_path.name,
                    file_path=str(file_path),
                    file_size_mb=file_size_mb,
                    width=width,
                    height=height,
                    band_count=band_count,
                    resolution_x=resolution_x,
                    resolution_y=resolution_y,
                    extent_min_x=min_x,
                    extent_min_y=min_y,
                    extent_max_x=max_x,
                    extent_max_y=max_y,
                    projection=projection,
                    created_time=_format_created_time(file_path),
                    image_category=category,
                    product_level=level,
                    driver_name=driver_name,
                    status="OK",
                    message="",
                    data_product_level=data_product_level,
                    anomaly_flag=anomaly_flag,
                )
            )
        except Exception as exc:  # pylint: disable=broad-except
            logger.warning("Skipped file due to error: %s (%s)", file_path, exc)
            records.append(_build_failed_record(file_path, str(exc)))
        finally:
            if ds is not None:
                ds = None

    return records
