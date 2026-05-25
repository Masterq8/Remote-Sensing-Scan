"""冒烟测试 - 不依赖真实文件,通过手工构造 FeatureVector 验证规则引擎流水线。

直接运行: python -m rs_scan.pipeline.smoke_test
"""
from __future__ import annotations

import json

from rs_scan.features.schema import (
    BandFeature,
    CompressionFeature,
    FeatureVector,
    FileMetaFeature,
    ProjectionFeature,
    SpatialFeature,
    SubdatasetFeature,
)
from rs_scan.kb import KnowledgeBase
from rs_scan.rules import RuleEngine, default_rules


def _empty_compression() -> CompressionFeature:
    return CompressionFeature(
        algorithm=None, predictor=None, tiled=False, block_size=None, interleave=None
    )


def _make_fv(**overrides) -> FeatureVector:
    fm = FileMetaFeature(
        path="/synthetic", name="synthetic.tif", ext=".tif",
        size_mb=10.0, mtime="", parent_dirs=[], filename_hint={},
    )
    proj = ProjectionFeature(
        wkt="", epsg=None, is_projected=True, is_geographic=False,
        is_polar=False, is_sinusoidal=False, is_utm=True,
        datum="WGS_1984", linear_unit="metre", projection_name="Transverse_Mercator",
    )
    spatial = SpatialFeature(
        geotransform=(0, 30, 0, 0, 0, -30),
        width=1000, height=1000,
        pixel_size_x_native=30, pixel_size_y_native=30,
        pixel_size_x_m=30.0, pixel_size_y_m=30.0,
        extent_native=(0, 0, 30000, 30000),
        extent_wgs84=(116.0, 39.0, 116.3, 39.3),
        extent_span_km=40.0,
    )
    fv = FeatureVector(
        file_meta=fm,
        driver={"short": "GTiff", "long": "GeoTIFF"},
        raster={"width": 1000, "height": 1000, "band_count": 7},
        bands=[
            BandFeature(
                index=i, data_type="UInt16", color_interp=None, block_size=(256, 256),
                nodata=0, has_nodata=True, scale=None, offset=None, unit_type=None,
                stats_min=0, stats_max=10000, stats_mean=2500, stats_stddev=1500,
                stats_approximate=True, overview_count=4, overview_factors=[2, 4, 8, 16],
                metadata={},
            )
            for i in range(1, 8)
        ],
        projection=proj,
        spatial=spatial,
        compression=_empty_compression(),
        metadata_domains={"": {"LANDSAT_PRODUCT_ID": "LC08_L1TP_..."}},
        subdatasets=[],
        has_overviews=True,
        overview_summary={"any": True, "all": True, "max_levels": 4, "factors": [2, 4, 8, 16]},
        nodata_summary={"any_have": True, "all_have": True, "values": [0]},
        diagnostics=[],
    )
    for k, v in overrides.items():
        setattr(fv, k, v)
    return fv


def _case_landsat() -> FeatureVector:
    return _make_fv()


def _case_sentinel2() -> FeatureVector:
    fv = _make_fv()
    fv.raster["band_count"] = 13
    fv.bands = [
        BandFeature(
            index=i, data_type="UInt16", color_interp=None, block_size=(512, 512),
            nodata=0, has_nodata=True, scale=None, offset=None, unit_type=None,
            stats_min=0, stats_max=10000, stats_mean=1500, stats_stddev=900,
            stats_approximate=True, overview_count=3, overview_factors=[2, 4, 8],
            metadata={},
        )
        for i in range(1, 14)
    ]
    fv.spatial.pixel_size_x_m = 10.0
    fv.spatial.pixel_size_y_m = 10.0
    fv.metadata_domains = {"": {"PROCESSING_LEVEL": "Level-1C", "TILE_ID": "T50SMG"}}
    return fv


def _case_sar_slc() -> FeatureVector:
    fv = _make_fv()
    fv.raster["band_count"] = 1
    fv.bands = [
        BandFeature(
            index=1, data_type="CFloat32", color_interp=None, block_size=(1024, 1024),
            nodata=None, has_nodata=False, scale=None, offset=None, unit_type=None,
            stats_min=None, stats_max=None, stats_mean=None, stats_stddev=None,
            stats_approximate=False, overview_count=0, overview_factors=[], metadata={},
        )
    ]
    fv.spatial.pixel_size_x_m = 5.0
    fv.spatial.pixel_size_y_m = 20.0
    fv.metadata_domains = {"": {"MISSION_ID": "S1A", "PRODUCT_TYPE": "SLC"}}
    return fv


def _case_modis_lst() -> FeatureVector:
    fv = _make_fv()
    fv.driver = {"short": "HDF4Image", "long": "HDF4 Subdataset"}
    fv.raster["band_count"] = 1
    fv.bands = [
        BandFeature(
            index=1, data_type="Float32", color_interp=None, block_size=(1200, 10),
            nodata=0, has_nodata=True, scale=0.02, offset=0, unit_type="kelvin",
            stats_min=250.0, stats_max=315.0, stats_mean=290.0, stats_stddev=10.0,
            stats_approximate=True, overview_count=0, overview_factors=[], metadata={},
        )
    ]
    fv.projection.is_sinusoidal = True
    fv.projection.is_utm = False
    fv.projection.projection_name = "Sinusoidal"
    fv.spatial.pixel_size_x_m = 1000.0
    fv.spatial.pixel_size_y_m = 1000.0
    fv.spatial.extent_span_km = 1200.0
    fv.metadata_domains = {"": {"HDFEOSVersion": "HDFEOS_V2.20"}}
    fv.subdatasets = [
        SubdatasetFeature(
            name='HDF4_EOS:EOS_GRID:"MOD11A1.A2024.hdf":MODIS_Grid:LST_Day_1km',
            description="1200x1200 [Float32]", var_name="LST_Day_1km",
            shape_hint=(1200, 1200), open_ok=True,
        )
    ]
    fv.has_overviews = False
    return fv


def _case_dem() -> FeatureVector:
    fv = _make_fv()
    fv.raster["band_count"] = 1
    fv.bands = [
        BandFeature(
            index=1, data_type="Int16", color_interp=None, block_size=(512, 512),
            nodata=-32768, has_nodata=True, scale=None, offset=None, unit_type="metre",
            stats_min=-50.0, stats_max=4500.0, stats_mean=1200.0, stats_stddev=800.0,
            stats_approximate=True, overview_count=0, overview_factors=[], metadata={},
        )
    ]
    fv.spatial.pixel_size_x_m = 30.0
    fv.spatial.pixel_size_y_m = 30.0
    return fv


def _case_ndvi() -> FeatureVector:
    fv = _make_fv()
    fv.raster["band_count"] = 1
    fv.bands = [
        BandFeature(
            index=1, data_type="Float32", color_interp=None, block_size=(256, 256),
            nodata=-9999, has_nodata=True, scale=None, offset=None, unit_type=None,
            stats_min=-0.2, stats_max=0.95, stats_mean=0.4, stats_stddev=0.2,
            stats_approximate=True, overview_count=0, overview_factors=[], metadata={},
        )
    ]
    fv.spatial.pixel_size_x_m = 250.0
    fv.spatial.pixel_size_y_m = 250.0
    return fv


CASES = {
    "Landsat-like (UInt16, 7-band, 30m, UTM)": _case_landsat,
    "Sentinel-2 L1C (13-band, 10m)": _case_sentinel2,
    "Sentinel-1 SLC (CFloat32)": _case_sar_slc,
    "MODIS LST (Sinusoidal, Float32 K)": _case_modis_lst,
    "DEM (Int16 elevation)": _case_dem,
    "NDVI (Float32 [-1,1])": _case_ndvi,
}


def main() -> int:
    kb = KnowledgeBase()
    engine = RuleEngine(default_rules(), kb)

    print(f"KnowledgeBase signatures: {len(kb.signatures)}")
    print(f"Rules loaded: {len(engine.rules)}\n")

    for name, factory in CASES.items():
        fv = factory()
        result = engine.reason(fv)
        print(f"━━ {name} ━━")
        print(f"  category   : {result.category}")
        print(f"  confidence : {result.confidence}")
        print(f"  ambiguous  : {result.ambiguous}")
        print(f"  runner_ups : {result.runner_ups}")
        print(f"  warnings   : {result.warnings[:3]}")
        print(f"  scores     : {dict(list(result.scores.items())[:5])}")
        print(f"  reasons    :")
        for r in result.reasons[:5]:
            votes_preview = dict(list(r['votes'].items())[:3])
            print(f"    - [{r['rule_id']:<22}] w={r['weight']:.2f} votes={votes_preview} :: {r['reason']}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
