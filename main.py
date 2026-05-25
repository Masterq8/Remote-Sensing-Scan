import argparse
import json
import logging
from pathlib import Path

from rs_scan.config import ScanConfig, build_config_from_dict
from rs_scan.csv_exporter import export_csv
from rs_scan.scanner import scan_images


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="RSScan Remote Sensing Image Inspection Tool")
    parser.add_argument("--scan-root", type=str, default=None, help="Root folder to scan")
    parser.add_argument("--output-csv", type=str, default=None, help="Output CSV file")
    parser.add_argument("--config", type=str, default=None, help="Optional JSON config file")
    parser.add_argument("--non-recursive", action="store_true", help="Disable recursive scan")
    return parser.parse_args()


def load_config(args: argparse.Namespace) -> ScanConfig:
    raw = {}
    if args.config:
        config_path = Path(args.config)
        raw = json.loads(config_path.read_text(encoding="utf-8"))

    cfg = build_config_from_dict(raw)

    if args.scan_root:
        cfg.scan_root = Path(args.scan_root)
    if args.output_csv:
        cfg.output_csv = Path(args.output_csv)
    if args.non_recursive:
        cfg.recursive = False

    return cfg


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    args = parse_args()
    cfg = load_config(args)

    logging.info("Start scanning: %s", cfg.scan_root)
    records = scan_images(cfg)
    export_csv(records, cfg.output_csv)

    ok_count = sum(1 for r in records if r.status == "OK")
    skipped_count = sum(1 for r in records if r.status != "OK")

    logging.info("Scan completed. total=%d, ok=%d, skipped=%d", len(records), ok_count, skipped_count)
    logging.info("CSV report generated: %s", cfg.output_csv)


if __name__ == "__main__":
    main()
