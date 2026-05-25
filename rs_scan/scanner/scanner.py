"""文件扫描器 - 只负责找到文件,不打开任何文件,不做任何分类。"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set

from rs_scan.config import (
    EXCLUDE_FILE_PREFIXES,
    EXCLUDE_FILE_SUFFIXES,
    FRAGMENT_FILE_SIZE_THRESHOLD,
    ScanConfig,
    TEMP_FILE_PATTERNS,
)
from rs_scan.features.schema import FolderContext

logger = logging.getLogger(__name__)


class Scanner:
    """遍历目录,过滤临时/碎片/辅助文件,产出 Path。

    严格不打开文件、不读取 GDAL 元数据。

    *新增*: 第一阶段目录分析 — 对每个目录做宏观统计，
    判断是否为批量训练样本目录。
    """

    # ── AI 样本目录名特征 ──
    _AI_DIR_NAMES: Set[str] = {
        "train", "training", "val", "validation", "test",
        "images", "labels", "masks", "annotations",
        "sample", "samples", "chip", "chips", "tile", "tiles",
        "patch", "patches", "crop", "split", "img", "gt",
    }

    # ── 数据集语义关键词 (正则, 不硬编码路径) ──
    _DATASET_SEMANTIC_PATTERNS: List[re.Pattern] = [
        re.compile(r"\b(patch|tile|chip|crop|sample|split)\b", re.I),
        re.compile(r"\b(train|val|validation|test)\b", re.I),
        re.compile(r"\b(label|mask|gt|annotation)\b", re.I),
        re.compile(r"\b(image|img|data)\b", re.I),
        re.compile(r"\bsize[_-]?\d+\b", re.I),                # size_256, size-512
        re.compile(r"\b\d{3,4}x\d{3,4}\b", re.I),            # 256x256, 512x512
        re.compile(r"\b(orig|original|rgb|nir|ndvi|sar)\b", re.I),
    ]

    def __init__(self, cfg: Optional[ScanConfig] = None):
        self.cfg = cfg or ScanConfig()
        # 目录上下文缓存: dir_path → FolderContext
        self._folder_cache: Dict[str, FolderContext] = {}

    # ────────────────────── 公开接口 ──────────────────────

    def iter_files(self, scan_root: Optional[Path] = None) -> Iterator[Path]:
        root = Path(scan_root) if scan_root else self.cfg.scan_root
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError(f"Scan root does not exist or is not a directory: {root}")

        excluded: Set[str] = {d.lower() for d in self.cfg.exclude_dirs}
        supported: Set[str] = {e.lower() for e in self.cfg.supported_extensions}

        for p in root.rglob("*"):
            if not p.is_file():
                continue
            if p.suffix.lower() not in supported:
                continue
            if any(part.lower() in excluded for part in p.parts):
                continue
            if not self._is_valid_file(p):
                continue
            yield p

    def collect(self, scan_root: Optional[Path] = None, limit: Optional[int] = None) -> List[Path]:
        """Collect files with optional limit. Use iter_files() for streaming on massive datasets."""
        result = []
        for i, path in enumerate(self.iter_files(scan_root)):
            if limit and i >= limit:
                break
            result.append(path)
        return result

    # ────────────────────── 第一阶段：目录上下文分析 ──────────────────────

    def analyze_folder_context(
        self,
        dir_path: Path,
        file_list: List[Path],
        *,
        sample_size: int = 10,
        batch_threshold: int = 10,
    ) -> FolderContext:
        """对目录做宏观分析，判断是否属于批量AI训练样本目录。

        Args:
            dir_path: 目录路径
            file_list: 该目录下已筛选的有效文件列表
            sample_size: 抽样检查文件数
            batch_threshold: 超过此数量才视为批量目录

        Returns:
            FolderContext 分析结果
        """
        dir_str = str(dir_path)

        # ── 命中缓存 ──
        if dir_str in self._folder_cache:
            return self._folder_cache[dir_str]

        total = len(file_list)
        ctx = FolderContext(
            dir_path=dir_str,
            file_count=total,
            sample_files_checked=0,
        )

        if total == 0:
            self._folder_cache[dir_str] = ctx
            return ctx

        # ── 路径语义分析 (泛化, 不依赖硬编码路径) ──
        self._analyze_path_semantics(dir_path, ctx)

        # ── 检查目录名是否为 AI 样本特征 ──
        dir_parts_lower = {p.lower() for p in dir_path.parts}
        ai_hits = sorted(dir_parts_lower & self._AI_DIR_NAMES)
        if ai_hits:
            ctx.has_ai_dir_names = True
            ctx.ai_dir_hits = ai_hits

        # ── 抽样检查尺寸一致性 ──
        if total >= batch_threshold:
            sample_files = file_list[:sample_size]
            sizes: Set[tuple] = set()
            checked = 0

            for fp in sample_files:
                try:
                    try:
                        from PIL import Image
                        with Image.open(str(fp)) as img:
                            sizes.add((img.width, img.height))
                            checked += 1
                    except Exception:
                        continue
                except Exception:
                    continue

            ctx.sample_files_checked = checked

            if len(sizes) == 1 and checked >= max(2, min(sample_size, total)):
                w, h = next(iter(sizes))
                ctx.is_uniform_size = True
                ctx.uniform_width = w
                ctx.uniform_height = h

        self._folder_cache[dir_str] = ctx
        return ctx

    def _analyze_path_semantics(self, dir_path: Path, ctx: FolderContext) -> None:
        """对目录全路径做语义正则匹配，不依赖任何硬编码的具体路径名。

        匹配的是目录层级中的语义token（如 patch/sample/size_256/train/label）。
        只要路径中出现这些token即命中，与目录绝对路径无关。
        """
        # 取目录自身名 + 父目录名（共2层），不做全路径匹配避免误判
        parts = list(dir_path.parts)
        # 取最后3层目录名进行分析
        target_parts = parts[-3:] if len(parts) >= 3 else parts
        haystack = " ".join(target_parts)

        tokens: List[str] = []
        for pat in self._DATASET_SEMANTIC_PATTERNS:
            matches = pat.findall(haystack)
            for m in matches:
                if isinstance(m, tuple):
                    tokens.extend(x for x in m if x)
                else:
                    tokens.append(str(m))

        # 去重
        unique_tokens = sorted(set(t.lower() for t in tokens))

        # 至少命中2个不同语义token才算有数据集语义
        # (单token如"data"太泛, 需要组合信号)
        if len(unique_tokens) >= 2:
            ctx.has_dataset_semantics = True
            ctx.matched_semantic_tokens = unique_tokens

    def get_folder_context(self, file_path: Path) -> FolderContext:
        """获取文件所在目录的 FolderContext（需先调用 analyze_folder_context）。

        如果缓存中没有，返回空 FolderContext。
        """
        dir_str = str(file_path.parent)
        return self._folder_cache.get(dir_str, FolderContext())

    # ────────────────────── 内部 ──────────────────────

    def _is_valid_file(self, file_path: Path) -> bool:
        name = file_path.name.lower()
        ext = file_path.suffix.lower()

        if ext in TEMP_FILE_PATTERNS:
            return False
        if ext in EXCLUDE_FILE_SUFFIXES:
            return False
        for prefix in EXCLUDE_FILE_PREFIXES:
            if name.startswith(prefix.lower()):
                return False
        try:
            st = file_path.stat()
        except OSError:
            return False
        if st.st_size < FRAGMENT_FILE_SIZE_THRESHOLD:
            return False
        if not os.access(str(file_path), os.R_OK):
            return False
        return True

    def iter_files_robust(self, scan_root: Optional[Path] = None) -> Iterator[Path]:
        """Robust streaming iteration with per-directory error isolation.
        
        Uses os.scandir() to handle permission/corruption errors gracefully.
        """
        root = Path(scan_root) if scan_root else self.cfg.scan_root
        if not root.exists() or not root.is_dir():
            return

        excluded: Set[str] = {d.lower() for d in self.cfg.exclude_dirs}
        supported: Set[str] = {e.lower() for e in self.cfg.supported_extensions}

        def _walk_safe(directory: Path) -> Iterator[Path]:
            """DFS walk with per-directory error isolation."""
            try:
                entries = os.scandir(str(directory))
            except OSError as e:
                logger.warning("Cannot access directory %s: %s", directory, e)
                return

            try:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if any(part.lower() in excluded for part in Path(entry.path).parts):
                            continue
                        if entry.is_file(follow_symlinks=False):
                            p = Path(entry.path)
                            if p.suffix.lower() in supported and self._is_valid_file(p):
                                yield p
                        elif entry.is_dir(follow_symlinks=False):
                            yield from _walk_safe(Path(entry.path))
                    except OSError as e:
                        logger.debug("Skipping entry %s: %s", entry.path, e)
                        continue
            finally:
                try:
                    entries.close()
                except Exception:
                    pass

        yield from _walk_safe(root)
