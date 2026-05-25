import csv
from pathlib import Path
from typing import Iterable

from rs_scan.models import ImageRecord


CSV_HEADERS = [
    "file_name",
    "file_path",
    "file_size_mb",
    "width",
    "height",
    "band_count",
    "resolution_x",
    "resolution_y",
    "extent_min_x",
    "extent_min_y",
    "extent_max_x",
    "extent_max_y",
    "projection",
    "created_time",
    "image_category",
    "product_level",
    "driver_name",
    "status",
    "message",
    "data_product_level",
    "anomaly_flag",
]


def export_csv(records: Iterable[ImageRecord], output_file: Path) -> None:
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with output_file.open("w", newline="", encoding="utf-8-sig") as f:
        # 允许向后兼容历史字段，避免字段扩展导致导出失败。
        writer = csv.DictWriter(f, fieldnames=CSV_HEADERS, extrasaction="ignore")
        writer.writeheader()
        for r in records:
            writer.writerow(r.__dict__)
