"""遥感影像特征提取器。

只负责从文件中提取特征,不做分类。任何子步骤失败都记录到 diagnostics,
不抛到外层,保证 FeatureVector 始终可产出。
"""
from __future__ import annotations

import math
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from osgeo import gdal, osr
except Exception:  # pragma: no cover
    gdal = None
    osr = None

from rs_scan.features.schema import (
    BandFeature,
    CompressionFeature,
    FeatureVector,
    FileMetaFeature,
    FolderContext,
    ProjectionFeature,
    SpatialFeature,
    SubdatasetFeature,
)


# 用于 filename_hint 的关键词,引擎中权重 0.35,作为 GDAL 特征的辅助
_HINT_PATTERNS: Dict[str, re.Pattern] = {
    "sentinel1": re.compile(r"\b(s1[ab]?|sentinel[-_]?1)\b", re.I),
    "sentinel2": re.compile(r"\b(s2[ab]?|sentinel[-_]?2)\b", re.I),
    "landsat": re.compile(r"\b(l[cot]\d{2}|landsat[-_]?\d?)\b", re.I),
    "modis": re.compile(r"\b(mod\d{2}|myd\d{2}|modis)\b", re.I),
    "gaofen": re.compile(r"\bgf[-_]?\d\b", re.I),
    "ziyuan": re.compile(r"\bzy[-_]?\d\b", re.I),
    "fy3": re.compile(r"\bfy[-_]?3\b", re.I),
    "sar": re.compile(r"\b(sar|radar|grd|slc)\b", re.I),
    "dem": re.compile(r"\b(dem|dsm|dtm|srtm|aster_?gdem|alos_?palsar)\b", re.I),
    "ndvi": re.compile(r"\b(ndvi|evi|savi|ndwi|ndbi|sic)\b", re.I),
    "mosaic": re.compile(r"\b(mosaic|mosaiced|seamless)\b", re.I),
    "fusion": re.compile(r"\b(fusion|fused|pansharp|pan_sharp)\b", re.I),
    "resample": re.compile(r"\b(resample|resampled|reproject|warp)\b", re.I),
    "crop": re.compile(r"\b(crop|subset|clip|aoi)\b", re.I),
    "composite": re.compile(r"\b(composite|temporal|medoid|median|合成)\b", re.I),
    "classification": re.compile(r"\b(classification|landcover|landuse|lulc)\b", re.I),
    "L1A": re.compile(r"\b(l1a|level[-_]?1a)\b", re.I),
    "L1B": re.compile(r"\b(l1b|level[-_]?1b)\b", re.I),
    "L1C": re.compile(r"\b(l1c|level[-_]?1c)\b", re.I),
    "L2A": re.compile(r"\b(l2a|level[-_]?2a|sr|surface[-_]?refl)\b", re.I),
}

_EARTH_RADIUS_M = 6371008.8


class FeatureExtractor:
    """只负责提取特征,不做分类。"""

    def __init__(
        self,
        *,
        stats_approx: bool = True,
        compute_stats: bool = False,  # Changed: disable by default to prevent expensive statistics
        max_subdatasets: int = 32,
        max_metadata_keys_per_domain: int = 200,
    ):
        self.stats_approx = stats_approx
        self.compute_stats = compute_stats
        self.max_subdatasets = max_subdatasets
        self.max_metadata_keys_per_domain = max_metadata_keys_per_domain

    # ────────────────────── 入口 ──────────────────────

    def extract(self, file_path: Path, folder_context: Optional['FolderContext'] = None) -> FeatureVector:
        file_path = Path(file_path)
        diagnostics: List[str] = []

        file_meta = self._extract_file_meta(file_path)

        if gdal is None:
            diagnostics.append("gdal_unavailable")
            return self._empty_vector(file_meta, diagnostics, folder_context)

        ds = None
        try:
            try:
                gdal.UseExceptions()
            except Exception:
                pass

            ds = gdal.OpenEx(str(file_path), gdal.OF_RASTER | gdal.OF_VERBOSE_ERROR)
            if ds is None:
                diagnostics.append("gdal_open_failed")
                return self._empty_vector(file_meta, diagnostics)

            driver = self._probe_driver(ds, diagnostics)
            metadata_domains = self._extract_metadata_domains(ds, diagnostics)
            subdatasets = self._extract_subdatasets(ds, metadata_domains, diagnostics)

            # 子数据集容器（如 HDF/NetCDF 根节点）通常无 RasterCount,
            # 选取第一个可打开子数据集补足栅格特征。
            primary_ds, used_subds = self._resolve_primary_dataset(
                ds, file_path, subdatasets, diagnostics
            )

            raster = self._extract_raster_summary(primary_ds, diagnostics)
            bands = self._extract_bands(primary_ds, diagnostics)
            projection = self._extract_projection(primary_ds, diagnostics)
            spatial = self._extract_spatial(primary_ds, projection, diagnostics)
            compression = self._extract_compression(primary_ds, bands, diagnostics)
            overview_summary = self._extract_overview_summary(bands)
            nodata_summary = self._extract_nodata_summary(bands)

            if used_subds:
                diagnostics.append(f"primary_via_subdataset:{used_subds}")
                # 子数据集的元数据合并到主元数据(以 SUBDS_<key> 形式),便于规则审查
                subds_meta = self._extract_metadata_domains(primary_ds, diagnostics)
                merged: Dict[str, str] = {}
                for k, v in subds_meta.get("", {}).items():
                    merged[f"SUBDS_{k}"] = v
                if merged:
                    metadata_domains.setdefault("", {}).update(merged)

            return FeatureVector(
                file_meta=file_meta,
                driver=driver,
                raster=raster,
                bands=bands,
                projection=projection,
                spatial=spatial,
                compression=compression,
                metadata_domains=metadata_domains,
                subdatasets=subdatasets,
                has_overviews=overview_summary.get("any", False),
                overview_summary=overview_summary,
                nodata_summary=nodata_summary,
                diagnostics=diagnostics,
                folder_context=folder_context or FolderContext(),
            )
        except Exception as e:
            diagnostics.append(f"extractor_uncaught:{type(e).__name__}:{e}")
            return self._empty_vector(file_meta, diagnostics, folder_context)
        finally:
            ds = None  # noqa: F841 - 显式释放 GDAL 句柄

    # ────────────────────── 子步骤 ──────────────────────

    def _extract_file_meta(self, path: Path) -> FileMetaFeature:
        try:
            st = path.stat()
            size_mb = round(st.st_size / (1024 * 1024), 6)
            ts = st.st_ctime if os.name == "nt" else st.st_mtime
            mtime = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
        except OSError:
            size_mb = 0.0
            mtime = ""

        return FileMetaFeature(
            path=str(path),
            name=path.name,
            ext=path.suffix.lower(),
            size_mb=size_mb,
            mtime=mtime,
            parent_dirs=[p for p in path.parts[-4:-1]],
            filename_hint=self._extract_filename_hint(path.name),
        )

    def _extract_filename_hint(self, name: str) -> Dict[str, Any]:
        hits: Dict[str, bool] = {}
        for key, pat in _HINT_PATTERNS.items():
            if pat.search(name):
                hits[key] = True
        return hits

    def _probe_driver(self, ds, diagnostics: List[str]) -> Dict[str, str]:
        try:
            drv = ds.GetDriver()
            if drv is None:
                return {"short": "UNKNOWN", "long": ""}
            return {
                "short": drv.ShortName or "UNKNOWN",
                "long": drv.LongName or "",
            }
        except Exception as e:
            diagnostics.append(f"driver_probe_failed:{e}")
            return {"short": "UNKNOWN", "long": ""}

    def _extract_metadata_domains(self, ds, diagnostics: List[str]) -> Dict[str, Dict[str, str]]:
        out: Dict[str, Dict[str, str]] = {}
        try:
            domains = ds.GetMetadataDomainList() or [""]
        except Exception as e:
            diagnostics.append(f"metadata_domain_list_failed:{e}")
            domains = [""]

        # 始终包含默认域
        if "" not in domains:
            domains = [""] + list(domains)

        for d in domains:
            try:
                md = ds.GetMetadata(d) or {}
                if not isinstance(md, dict):
                    continue
                if len(md) > self.max_metadata_keys_per_domain:
                    diagnostics.append(
                        f"metadata_truncated:{d or 'DEFAULT'}:{len(md)}"
                    )
                    md = dict(list(md.items())[: self.max_metadata_keys_per_domain])
                out[d] = {str(k): str(v) for k, v in md.items()}
            except Exception as e:
                diagnostics.append(f"metadata_read_failed:{d}:{e}")
        return out

    def _extract_subdatasets(
        self, ds, metadata_domains: Dict[str, Dict[str, str]], diagnostics: List[str]
    ) -> List[SubdatasetFeature]:
        subds_md = metadata_domains.get("SUBDATASETS") or {}
        if not subds_md:
            return []

        # GDAL SUBDATASETS 格式: SUBDATASET_<n>_NAME / SUBDATASET_<n>_DESC
        names: Dict[str, str] = {}
        descs: Dict[str, str] = {}
        for k, v in subds_md.items():
            m = re.match(r"SUBDATASET_(\d+)_(NAME|DESC)", k)
            if not m:
                continue
            idx, kind = m.group(1), m.group(2)
            if kind == "NAME":
                names[idx] = v
            else:
                descs[idx] = v

        result: List[SubdatasetFeature] = []
        for idx in sorted(names, key=lambda x: int(x))[: self.max_subdatasets]:
            sd_name = names[idx]
            sd_desc = descs.get(idx, "")
            var_name = self._parse_subdataset_var(sd_name)
            shape_hint = self._parse_subdataset_shape(sd_desc)

            open_ok = False
            try:
                sds = gdal.OpenEx(sd_name, gdal.OF_RASTER)
                open_ok = sds is not None
                sds = None
            except Exception as e:
                diagnostics.append(f"subdataset_open_failed:{sd_name}:{e}")

            result.append(
                SubdatasetFeature(
                    name=sd_name,
                    description=sd_desc,
                    var_name=var_name,
                    shape_hint=shape_hint,
                    open_ok=open_ok,
                )
            )

        if len(names) > self.max_subdatasets:
            diagnostics.append(f"subdatasets_truncated:{len(names)}")
        return result

    def _parse_subdataset_var(self, sd_name: str) -> Optional[str]:
        # 形如:  HDF4_EOS:EOS_GRID:"file.hdf":MOD_Grid:sur_refl_b01
        # 或:    NETCDF:"file.nc":var_name
        try:
            tail = sd_name.rsplit(":", 1)[-1]
            return tail.strip().strip('"') or None
        except Exception:
            return None

    def _parse_subdataset_shape(self, desc: str) -> Optional[Tuple[int, ...]]:
        m = re.search(r"(\d+)x(\d+)(?:x(\d+))?", desc)
        if not m:
            return None
        dims = [int(g) for g in m.groups() if g]
        return tuple(dims) if dims else None

    def _resolve_primary_dataset(
        self,
        ds,
        path: Path,
        subdatasets: List[SubdatasetFeature],
        diagnostics: List[str],
    ):
        """对 HDF/NetCDF 等容器型,RasterCount 通常为 0,需打开第一个可读子数据集。

        返回 (primary_ds, used_subds_name) - primary_ds 不需调用方关闭,
        若 used_subds_name 非空,生命周期由本方法持有。
        
        S1-RS-004: 改进启发式，优先选择波段数合理的子数据集。
        """
        try:
            if ds.RasterCount > 0:
                return ds, None
        except Exception:
            pass

        # S1-RS-004: 两阶段启发式
        # 阶段1: 优先选择单波段或多波段(4-13)的数据集(排除元数据/标志)
        # 阶段2: 降级到第一个可打开的
        candidates = []
        for sd in subdatasets:
            if not sd.open_ok:
                continue
            try:
                sub_ds = gdal.OpenEx(sd.name, gdal.OF_RASTER)
                if sub_ds is None:
                    continue
                
                raster_count = sub_ds.RasterCount
                if raster_count <= 0:
                    sub_ds = None
                    continue
                
                # 记录候选项及其优先级
                priority = self._compute_subdataset_priority(raster_count, sd.name)
                candidates.append((priority, sub_ds, sd.name))
            except Exception as e:
                diagnostics.append(f"subdataset_resolve_failed:{sd.name}:{e}")
        
        if not candidates:
            return ds, None
        
        # 按优先级排序，选择最佳
        candidates.sort(key=lambda x: x[0], reverse=True)
        priority, sub_ds, sd_name = candidates[0]
        
        # 把子数据集句柄挂到 ds 上避免被 GC
        setattr(ds, "_subds_handle", sub_ds)
        diagnostics.append(f"subdataset_selected:{sd_name}:priority={priority}")
        return sub_ds, sd_name

    def _compute_subdataset_priority(self, band_count: int, subdataset_name: str) -> float:
        """计算子数据集优先级。
        
        优先选择：
        - 单波段 (1): 分类/索引数据
        - 多波段 (4-13): 遥感影像
        - 排除元数据 (>100 或很小的数值)
        """
        # 检查名字中的提示信息
        name_lower = subdataset_name.lower()
        if any(x in name_lower for x in ["metadata", "qa", "qa_band", "flag", "attribute"]):
            return 0.1  # 元数据优先级最低
        
        # 按波段数评分
        if band_count == 1:
            return 10.0  # 单波段优先 (分类/索引数据)
        elif 4 <= band_count <= 13:
            return 20.0  # 多波段最优 (多数遥感影像)
        elif 2 <= band_count <= 3:
            return 15.0  # 次优 (双频极化、真彩色)
        elif 14 <= band_count <= 100:
            return 8.0  # 高光谱
        else:
            return 0.5  # 异常波段数

    def _extract_raster_summary(self, ds, diagnostics: List[str]) -> Dict[str, Any]:
        try:
            return {
                "width": int(ds.RasterXSize),
                "height": int(ds.RasterYSize),
                "band_count": int(ds.RasterCount),
            }
        except Exception as e:
            diagnostics.append(f"raster_summary_failed:{e}")
            return {"width": 0, "height": 0, "band_count": 0}

    def _extract_bands(self, ds, diagnostics: List[str]) -> List[BandFeature]:
        bands: List[BandFeature] = []
        try:
            n = int(ds.RasterCount)
        except Exception:
            return bands

        for i in range(1, n + 1):
            try:
                b = ds.GetRasterBand(i)
                if b is None:
                    continue
                bands.append(self._band_to_feature(b, i, diagnostics))
            except Exception as e:
                diagnostics.append(f"band_read_failed:{i}:{e}")
        return bands

    def _band_to_feature(self, b, i: int, diagnostics: List[str]) -> BandFeature:
        dtype = "Unknown"
        try:
            dtype = gdal.GetDataTypeName(b.DataType)
        except Exception:
            pass

        color = None
        try:
            ci = b.GetColorInterpretation()
            color = gdal.GetColorInterpretationName(ci) if ci is not None else None
        except Exception:
            pass

        try:
            block_x, block_y = b.GetBlockSize()
            block_size = (int(block_x), int(block_y))
        except Exception:
            block_size = (0, 0)

        nodata = None
        try:
            nd = b.GetNoDataValue()
            nodata = float(nd) if nd is not None else None
        except Exception:
            pass

        scale = None
        offset = None
        try:
            s = b.GetScale()
            o = b.GetOffset()
            scale = float(s) if s is not None else None
            offset = float(o) if o is not None else None
        except Exception:
            pass

        unit = None
        try:
            unit = b.GetUnitType() or None
        except Exception:
            pass

        s_min = s_max = s_mean = s_std = None
        approx = False
        if self.compute_stats:
            try:
                # GetStatistics(approx_ok, force) - use approximation only, never force full computation
                stats = b.GetStatistics(int(self.stats_approx), 0)
                if stats and len(stats) == 4:
                    s_min, s_max, s_mean, s_std = (float(x) for x in stats)
                    approx = bool(self.stats_approx)
                # NOTE: Removed ComputeStatistics fallback - it reads entire raster band into memory
                # which is catastrophic for large rasters. Use approximation or skip statistics.
            except Exception as e:
                diagnostics.append(f"band_stats_failed:{i}:{e}")

        ovr_count = 0
        ovr_factors: List[int] = []
        try:
            ovr_count = int(b.GetOverviewCount() or 0)
            for o_i in range(ovr_count):
                ovr = b.GetOverview(o_i)
                if ovr is None:
                    continue
                try:
                    factor = round(b.XSize / max(1, ovr.XSize))
                    if factor > 1:
                        ovr_factors.append(int(factor))
                except Exception:
                    continue
        except Exception:
            pass

        try:
            band_md = b.GetMetadata() or {}
            band_md = {str(k): str(v) for k, v in band_md.items()}
        except Exception:
            band_md = {}

        return BandFeature(
            index=i,
            data_type=dtype,
            color_interp=color,
            block_size=block_size,
            nodata=nodata,
            has_nodata=nodata is not None,
            scale=scale,
            offset=offset,
            unit_type=unit,
            stats_min=s_min,
            stats_max=s_max,
            stats_mean=s_mean,
            stats_stddev=s_std,
            stats_approximate=approx,
            overview_count=ovr_count,
            overview_factors=ovr_factors,
            metadata=band_md,
        )

    def _extract_projection(self, ds, diagnostics: List[str]) -> ProjectionFeature:
        wkt = ""
        try:
            wkt = ds.GetProjectionRef() or ""
        except Exception as e:
            diagnostics.append(f"projection_read_failed:{e}")

        epsg = None
        is_proj = False
        is_geo = False
        is_polar = False
        is_sino = False
        is_utm = False
        datum = None
        unit = None
        proj_name = None

        if wkt and osr is not None:
            try:
                sr = osr.SpatialReference()
                if sr.ImportFromWkt(wkt) == 0:
                    # S1-RS-003: 统一设置坐标轴映射策略
                    if hasattr(sr, "SetAxisMappingStrategy") and hasattr(osr, "OAMS_TRADITIONAL_GIS_ORDER"):
                        try:
                            sr.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
                        except Exception as e:
                            diagnostics.append(f"axis_mapping_failed:{e}")
                    
                    if hasattr(sr, "AutoIdentifyEPSG"):
                        try:
                            sr.AutoIdentifyEPSG()
                            code = sr.GetAuthorityCode(None)
                            if code and code.isdigit():
                                epsg = int(code)
                        except Exception:
                            pass
                    is_proj = bool(sr.IsProjected())
                    is_geo = bool(sr.IsGeographic())
                    try:
                        proj_name = sr.GetAttrValue("PROJECTION") or None
                    except Exception:
                        proj_name = None
                    try:
                        datum = sr.GetAttrValue("DATUM") or None
                    except Exception:
                        datum = None
                    try:
                        unit = sr.GetLinearUnitsName() if is_proj else "degree"
                    except Exception:
                        unit = None

                    if proj_name:
                        lower = proj_name.lower()
                        is_polar = "polar_stereographic" in lower or "stereographic" in lower
                        is_sino = "sinusoidal" in lower
                        is_utm = "transverse_mercator" in lower or "utm" in lower
            except Exception as e:
                diagnostics.append(f"projection_parse_failed:{e}")

        return ProjectionFeature(
            wkt=wkt,
            epsg=epsg,
            is_projected=is_proj,
            is_geographic=is_geo,
            is_polar=is_polar,
            is_sinusoidal=is_sino,
            is_utm=is_utm,
            datum=datum,
            linear_unit=unit,
            projection_name=proj_name,
        )

    def _extract_spatial(
        self, ds, proj: ProjectionFeature, diagnostics: List[str]
    ) -> SpatialFeature:
        try:
            width = int(ds.RasterXSize)
            height = int(ds.RasterYSize)
        except Exception:
            width = height = 0

        gt = None
        try:
            raw = ds.GetGeoTransform(can_return_null=True)
            if raw:
                gt = tuple(float(x) for x in raw)
        except Exception as e:
            diagnostics.append(f"geotransform_failed:{e}")

        if not gt:
            return SpatialFeature(
                geotransform=None, width=width, height=height,
                pixel_size_x_native=0.0, pixel_size_y_native=0.0,
                pixel_size_x_m=None, pixel_size_y_m=None,
                extent_native=None, extent_wgs84=None, extent_span_km=None,
            )

        # S1-RS-002: 处理旋转矩阵，计算实际像素大小
        # Geotransform: (x0, px_xx, px_xy, y0, px_yx, px_yy)
        # 其中 (px_xx, px_xy, px_yx, px_yy) 形成旋转/缩放矩阵
        has_rotation = abs(gt[2]) > 1e-10 or abs(gt[4]) > 1e-10
        
        if has_rotation:
            # 使用矩阵范数计算实际像素大小
            px_x = math.sqrt(gt[1] ** 2 + gt[2] ** 2)
            px_y = math.sqrt(gt[4] ** 2 + gt[5] ** 2)
            diagnostics.append(f"geotransform_rotated:rotation_detected")
        else:
            px_x = abs(gt[1])
            px_y = abs(gt[5])

        # Native extent - 计算四个角点以处理旋转
        corners_x = [gt[0], gt[0] + width * gt[1], gt[0] + height * gt[2],
                     gt[0] + width * gt[1] + height * gt[2]]
        corners_y = [gt[3], gt[3] + width * gt[4], gt[3] + height * gt[5],
                     gt[3] + width * gt[4] + height * gt[5]]
        extent_native = (min(corners_x), min(corners_y), max(corners_x), max(corners_y))

        extent_wgs84 = self._reproject_extent(extent_native, proj.wkt, diagnostics)

        # 米级分辨率
        if proj.is_projected and proj.linear_unit and "metre" in proj.linear_unit.lower():
            px_x_m = px_x
            px_y_m = px_y
        elif proj.is_geographic and extent_wgs84:
            mid_lat = (extent_wgs84[1] + extent_wgs84[3]) / 2.0
            px_x_m = px_x * 111320.0 * max(0.01, math.cos(math.radians(mid_lat)))
            px_y_m = px_y * 110540.0
        else:
            px_x_m = None
            px_y_m = None

        span_km = None
        if extent_wgs84:
            span_km = self._haversine_diag_km(*extent_wgs84)

        return SpatialFeature(
            geotransform=gt,
            width=width,
            height=height,
            pixel_size_x_native=px_x,
            pixel_size_y_native=px_y,
            pixel_size_x_m=round(px_x_m, 6) if px_x_m else None,
            pixel_size_y_m=round(px_y_m, 6) if px_y_m else None,
            extent_native=extent_native,
            extent_wgs84=extent_wgs84,
            extent_span_km=round(span_km, 3) if span_km else None,
        )

    def _reproject_extent(
        self, extent: Tuple[float, float, float, float], wkt: str, diagnostics: List[str]
    ) -> Optional[Tuple[float, float, float, float]]:
        if not wkt or osr is None:
            return None
        try:
            src = osr.SpatialReference()
            if src.ImportFromWkt(wkt) != 0:
                return None
            tgt = osr.SpatialReference()
            tgt.SetWellKnownGeogCS("WGS84")
            if hasattr(src, "SetAxisMappingStrategy") and hasattr(osr, "OAMS_TRADITIONAL_GIS_ORDER"):
                src.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
                tgt.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            if src.IsGeographic():
                vals = list(extent)
                if not all(math.isfinite(v) for v in vals):
                    return None
                result = (
                    min(extent[0], extent[2]),
                    min(extent[1], extent[3]),
                    max(extent[0], extent[2]),
                    max(extent[1], extent[3]),
                )
                # S1-RS-001: 检查地理坐标范围有效性
                if not self._validate_geographic_extent(result, diagnostics):
                    return None
                return result
            ct = osr.CoordinateTransformation(src, tgt)
            corners = [
                (extent[0], extent[1]),
                (extent[2], extent[1]),
                (extent[0], extent[3]),
                (extent[2], extent[3]),
            ]
            lons, lats = [], []
            for cx, cy in corners:
                try:
                    lon, lat, _ = ct.TransformPoint(cx, cy)
                    if math.isfinite(lon) and math.isfinite(lat):
                        lons.append(lon)
                        lats.append(lat)
                except Exception:
                    continue
            if not lons:
                return None
            min_lon, max_lon = min(lons), max(lons)
            min_lat, max_lat = min(lats), max(lats)
            
            # S1-RS-001: 验证转换后 extent 的物理合理性
            result = (min_lon, min_lat, max_lon, max_lat)
            if not self._validate_geographic_extent(result, diagnostics):
                return None
            return result
        except Exception as e:
            diagnostics.append(f"reproject_failed:{e}")
            return None

    def _validate_geographic_extent(
        self, extent: Tuple[float, float, float, float], diagnostics: List[str]
    ) -> bool:
        """验证 WGS84 geographic extent 的物理合理性。
        
        检查:
        1. 纬度在 [-90, 90] 范围
        2. 经度在 [-180, 180] 范围  
        3. min ≤ max (拓扑合理)
        """
        min_lon, min_lat, max_lon, max_lat = extent
        
        # 检查纬度范围
        if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
            diagnostics.append(f"extent_invalid:latitude_out_of_range:{min_lat},{max_lat}")
            return False
        
        # 检查经度范围
        if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
            diagnostics.append(f"extent_invalid:longitude_out_of_range:{min_lon},{max_lon}")
            return False
        
        # 检查拓扑合理性 (min ≤ max)
        if min_lat > max_lat:
            diagnostics.append(f"extent_invalid:latitude_inverted:{min_lat}>{max_lat}")
            return False
        
        # 注意: 经线跨越 ±180 的情况 (min_lon > max_lon) 是合理的
        # 但需要在后续处理中特殊处理
        if min_lon > max_lon:
            lon_span = (max_lon + 360) - min_lon
            if lon_span <= 180:
                # 这是跨越 ±180 的合理情况
                diagnostics.append(f"extent_crosses_dateline:span={lon_span:.1f}deg")
            else:
                diagnostics.append(f"extent_invalid:longitude_span_suspicious:{min_lon},{max_lon}")
                return False
        
        return True

    def _haversine_diag_km(
        self, min_lon: float, min_lat: float, max_lon: float, max_lat: float
    ) -> float:
        lat1, lat2 = math.radians(min_lat), math.radians(max_lat)
        dlat = lat2 - lat1
        dlon = math.radians(max_lon - min_lon)
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        c = 2 * math.asin(min(1.0, math.sqrt(a)))
        return _EARTH_RADIUS_M * c / 1000.0

    def _extract_compression(
        self, ds, bands: List[BandFeature], diagnostics: List[str]
    ) -> CompressionFeature:
        algo = None
        predictor = None
        tiled = False
        block_size: Optional[Tuple[int, int]] = None
        interleave = None

        try:
            md = ds.GetMetadata("IMAGE_STRUCTURE") or {}
            algo = md.get("COMPRESSION") or None
            interleave = md.get("INTERLEAVE") or None
            pred = md.get("PREDICTOR")
            if pred and str(pred).isdigit():
                predictor = int(pred)
        except Exception as e:
            diagnostics.append(f"compression_read_failed:{e}")

        if bands:
            block_size = bands[0].block_size
            tiled = bool(block_size and block_size[1] != ds.RasterYSize)

        return CompressionFeature(
            algorithm=algo,
            predictor=predictor,
            tiled=tiled,
            block_size=block_size,
            interleave=interleave,
        )

    def _extract_overview_summary(self, bands: List[BandFeature]) -> Dict[str, Any]:
        if not bands:
            return {"any": False, "all": False, "max_levels": 0, "factors": []}
        counts = [b.overview_count for b in bands]
        all_factors = sorted({f for b in bands for f in b.overview_factors})
        return {
            "any": any(c > 0 for c in counts),
            "all": all(c > 0 for c in counts),
            "max_levels": max(counts) if counts else 0,
            "factors": all_factors,
        }

    def _extract_nodata_summary(self, bands: List[BandFeature]) -> Dict[str, Any]:
        if not bands:
            return {"any_have": False, "all_have": False, "values": []}
        values = sorted({b.nodata for b in bands if b.nodata is not None}, key=lambda x: x)
        return {
            "any_have": any(b.has_nodata for b in bands),
            "all_have": all(b.has_nodata for b in bands),
            "values": values,
        }

    def _empty_vector(self, file_meta: FileMetaFeature, diagnostics: List[str], folder_context: Optional['FolderContext'] = None) -> FeatureVector:
        return FeatureVector(
            file_meta=file_meta,
            driver={"short": "UNKNOWN", "long": ""},
            raster={"width": 0, "height": 0, "band_count": 0},
            bands=[],
            projection=ProjectionFeature(
                wkt="", epsg=None, is_projected=False, is_geographic=False,
                is_polar=False, is_sinusoidal=False, is_utm=False,
                datum=None, linear_unit=None,
            ),
            spatial=SpatialFeature(
                geotransform=None, width=0, height=0,
                pixel_size_x_native=0.0, pixel_size_y_native=0.0,
                pixel_size_x_m=None, pixel_size_y_m=None,
                extent_native=None, extent_wgs84=None, extent_span_km=None,
            ),
            compression=CompressionFeature(
                algorithm=None, predictor=None, tiled=False,
                block_size=None, interleave=None,
            ),
            metadata_domains={},
            subdatasets=[],
            has_overviews=False,
            overview_summary={"any": False, "all": False, "max_levels": 0, "factors": []},
            nodata_summary={"any_have": False, "all_have": False, "values": []},
            diagnostics=diagnostics,
            folder_context=folder_context or FolderContext(),
        )
