from pathlib import Path
from dataclasses import dataclass, field
from typing import Set, List


@dataclass
class BackendConfig:
    scan_root: Path = Path("./data")
    output_csv: Path = Path("./output/rs_scan_report.csv")
    supported_extensions: Set[str] = field(default_factory=lambda: {".tif", ".tiff", ".img", ".jp2", ".hdf", ".nc"})
    exclude_dirs: List[str] = field(default_factory=lambda: [".git", "__pycache__", "venv", "env", "node_modules"])


cfg = BackendConfig()
