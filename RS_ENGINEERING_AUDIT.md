# 遥感工程角度深度审计报告

**审计时间**: 2025-01-XX  
**审计角度**: 遥感数据处理正确性、元数据完整性、几何转换准确性  
**重点关注**: Silent failure（无声失败）- 代码不崩溃但返回错误结果

---

## 严重问题总览

找到 **6 个 S1-级致命问题** 和 **8 个 S2-级高风险问题**，可能导致遥感数据误判、投影错误、几何偏移、产品级别错误识别。

---

# S1-CRITICAL（遥感数据处理致命错误）

## S1-RS-001: Extent 计算中的浮点精度陷阱与无效坐标接受

### 风险

Extent 计算接受任意浮点值，无有效性检查。特别是在 `_reproject_extent()` 中，虽有 `math.isfinite()` 检查，但该检查仅在单个坐标后执行，不检查 **坐标对本身的物理合理性**。

**关键问题**:
1. 地理坐标 NaN/Inf 被 `math.isfinite()` 拦截 → 返回 None ✓ (正确)
2. **但是**: Extent 的 min/max 计算使用 Python `min()/max()` 直接作用在原始坐标上
3. 无检查这些坐标是否在 **地球坐标范围内**（纬度 [-90, 90], 经度 [-180, 180]）
4. **无检查** Extent 的拓扑合理性：extent 边界是否反向？(minX > maxX)

### 触发场景

```python
# 案例 1: 极地投影到 WGS84 出现 NaN
# 某些极地投影（如 EASE2）的 4 个角落坐标在坐标转换时产生边界异常
# TransformPoint 返回 (NaN, NaN) → math.isfinite 拦截 → return None ✓
# 但如果只有 2-3 个角返回 NaN，其他返回有效坐标
# min_lons/max_lons/min_lats/max_lats 会包含正常值
# → 返回错误的 Extent，且无警告

# 案例 2: 反向投影
# 某个驱动返回投影坐标系统为 (0, 0, 100, 100)，但实际应该是 (100, 100, 0, 0)（反向）
# min/max 计算会得到 (0, 0, 100, 100)
# 代码无检查这是否违反了 "min ≤ max" 原则

# 案例 3: 诡异的经纬度坐标
# 坐标转换返回 (145.5, -95.3, 126.3, 88.2)  # 纬度超出范围 [-90, 90]
# math.isfinite(145.5) == True, math.isfinite(-95.3) == True
# → 接受并返回给客户端
```

### 代码位置

**File**: `rs_scan/features/extractor.py`

**函数**: `_reproject_extent()` - 行 567-612

```python
def _reproject_extent(
    self, extent: Tuple[float, float, float, float], wkt: str, diagnostics: List[str]
) -> Optional[Tuple[float, float, float, float]]:
    # ... 行 599-609
    lons, lats = [], []
    for cx, cy in corners:
        try:
            lon, lat, _ = ct.TransformPoint(cx, cy)
            if math.isfinite(lon) and math.isfinite(lat):  # ✓ 检查 NaN/Inf
                lons.append(lon)
                lats.append(lat)
        except Exception:
            continue
    if not lons:
        return None
    # ❌ 关键问题: 无检查输出 extent 的物理合理性
    return min(lons), min(lats), max(lons), max(lats)
```

### 影响

1. **地理坐标错误**: 返回超出 ±90° 纬度范围的 extent
2. **投影错误**: 不检查极地投影是否正确转换
3. **规则引擎误判**: Extent span 用于判定产品级别/分辨率，错误 extent → 错误分类
4. **数据库污染**: 错误坐标写入数据库，后续查询和可视化失败

### 修复建议

```python
def _reproject_extent(
    self, extent: Tuple[float, float, float, float], wkt: str, diagnostics: List[str]
) -> Optional[Tuple[float, float, float, float]]:
    # ... 存在代码
    
    # ✅ 修复: 增加物理合理性检查
    if not lons:
        return None
    
    min_lon, max_lon = min(lons), max(lons)
    min_lat, max_lat = min(lats), max(lats)
    
    # 检查 1: 地理坐标范围
    if not (-90 <= min_lat <= 90 and -90 <= max_lat <= 90):
        diagnostics.append("reproject_invalid:extent_latitude_out_of_range")
        return None
    if not (-180 <= min_lon <= 180 and -180 <= max_lon <= 180):
        diagnostics.append("reproject_invalid:extent_longitude_out_of_range")
        return None
    
    # 检查 2: 拓扑合理性
    if min_lat > max_lat or min_lon > max_lon:
        diagnostics.append("reproject_invalid:extent_inverted")
        return None
    
    # 检查 3: 异常大的跨度（可能是经线穿越 ±180）
    lon_span = max_lon - min_lon
    if lon_span > 180:
        diagnostics.append("reproject_warning:extent_longitude_span_suspicious")
    
    return min_lon, min_lat, max_lon, max_lat
```

### 涉及文件

- `rs_scan/features/extractor.py::_reproject_extent()` - 行 567-612

---

## S1-RS-002: 分辨率计算中的轴混淆 - 非正交投影风险

### 风险

Extent 和分辨率计算假设 Geotransform 中的 gt[2] 和 gt[4] 为 0（无旋转、无斜切）。但这是 **非强制性的**，GDAL 允许任意旋转矩阵。

当影像存在旋转（gt[2] ≠ 0 或 gt[4] ≠ 0）时：
- 当前代码直接用 `abs(gt[1])` 和 `abs(gt[5])` 作为分辨率
- 忽略了旋转分量，导致 **分辨率计算严重错误**
- 特别是 SAR 影像常见旋转（相位中心对齐）

### 触发场景

```python
# SAR 影像与旋转矩阵
# Geotransform: (100, 10, 2, 200, 1, -10)  # 存在旋转分量
# gt[1] = 10, gt[5] = -10  → 假设分辨率为 (10, 10)m
# 但实际像素大小应该为 sqrt(10^2 + 2^2) ≈ 10.2m
# 错误分辨率导致产品级别误判

# 另一个案例: 高分矫正产品存在微小旋转 (±0.01 rad)
# gt[2], gt[4] 很小但非 0
# Sentinel-1 GRD 处理后可能出现旋转
```

### 代码位置

**File**: `rs_scan/features/extractor.py`

**函数**: `_extract_spatial()` - 行 501-565

```python
def _extract_spatial(self, ds, proj: ProjectionFeature, diagnostics: List[str]) -> SpatialFeature:
    # ... 行 526-527
    px_x = abs(gt[1])  # ❌ 忽略旋转
    px_y = abs(gt[5])  # ❌ 忽略旋转
    
    # Native extent 计算使用这些错误值
    corners_x = [gt[0], gt[0] + width * gt[1], gt[0] + height * gt[2], ...]  # ❌ 不精确
    corners_y = [gt[3], gt[3] + width * gt[4], gt[3] + height * gt[5], ...]  # ❌ 不精确
```

### 影响

1. **SAR 分辨率错误**: SAR 特别容易有旋转矩阵
2. **Sentinel-1 SLC 产品级别误判**: SLC 常见轻微旋转
3. **融合产品分辨率计算错误**: 多传感器融合产品可能带旋转
4. **规则引擎误判**: 分辨率用于分类（VHR/HR/MR），错误分辨率 → 错误分类

### 修复建议

```python
def _extract_spatial(self, ds, proj: ProjectionFeature, diagnostics: List[str]) -> SpatialFeature:
    # ... 获取 gt
    
    # ✅ 修复: 检查旋转，计算真实分辨率
    has_rotation = abs(gt[2]) > 1e-6 or abs(gt[4]) > 1e-6
    if has_rotation:
        diagnostics.append(f"geotransform_rotated:{gt[2]:.6f},{gt[4]:.6f}")
    
    # 真实像素大小（考虑旋转）
    if has_rotation:
        px_x = math.sqrt(gt[1]**2 + gt[2]**2)
        px_y = math.sqrt(gt[4]**2 + gt[5]**2)
    else:
        px_x = abs(gt[1])
        px_y = abs(gt[5])
    
    # Extent 计算需要考虑所有 4 个角
    corners = [
        (0, 0), (width, 0), (0, height), (width, height)
    ]
    corners_world = []
    for px, py in corners:
        wx = gt[0] + px * gt[1] + py * gt[2]
        wy = gt[3] + px * gt[4] + py * gt[5]
        corners_world.append((wx, wy))
    
    xs = [c[0] for c in corners_world]
    ys = [c[1] for c in corners_world]
    extent_native = (min(xs), min(ys), max(xs), max(ys))
    
    # ... 继续投影
```

### 涉及文件

- `rs_scan/features/extractor.py::_extract_spatial()` - 行 501-565

---

## S1-RS-003: 坐标轴顺序混淆 - EPSG 代码识别失败

### 风险

代码在 EPSG 识别时调用 `AutoIdentifyEPSG()`，但 **不检查坐标轴顺序** (CRS Axis Mapping)。

OGC WGS 84 标准规定地理 CRS 使用 (lat, lon) 顺序，但许多工具（包括 GIS）默认使用 (lon, lat)。GDAL 提供 `SetAxisMappingStrategy()` 来处理这个，但当前代码不一致地应用。

### 触发场景

```python
# EPSG:4326 WGS 84 Geographic
# 标准 OGC 顺序: (latitude, longitude) = (lat, lon)
# GIS 传统顺序: (longitude, latitude) = (lon, lat)

# 如果 GDAL 版本或 GDAL 配置不同，axis mapping 会不同
# 导致：
# - Extent 中的坐标被错误解释
# - 投影转换使用错误的轴顺序
# - Bounding box 反向

# 代码中只在 reproject_extent 时设置 axis mapping
# 但在 project_parse 时不设置
```

### 代码位置

**File**: `rs_scan/features/extractor.py`

**函数**: `_extract_projection()` - 行 436-499

```python
def _extract_projection(self, ds, diagnostics: List[str]) -> ProjectionFeature:
    # ... 行 453-466
    if wkt and osr is not None:
        try:
            sr = osr.SpatialReference()
            if sr.ImportFromWkt(wkt) == 0:
                if hasattr(sr, "AutoIdentifyEPSG"):
                    try:
                        sr.AutoIdentifyEPSG()  # ❌ 未设置 axis mapping
                        code = sr.GetAuthorityCode(None)
                        # ...
    # ✓ 但在 _reproject_extent 中有设置
    # 这种不一致很危险
```

### 影响

1. **Extent 坐标交换**: (lon, lat) vs (lat, lon) 混淆
2. **投影转换错误**: 某些坐标被用错轴
3. **跨系统数据交换失败**: 不同 GDAL 版本行为不同
4. **后续空间查询失败**: 数据库中存储的 extent 可能是反向的

### 修复建议

```python
def _extract_projection(self, ds, diagnostics: List[str]) -> ProjectionFeature:
    wkt = ""
    try:
        wkt = ds.GetProjectionRef() or ""
    except Exception as e:
        diagnostics.append(f"projection_read_failed:{e}")

    # ... 其他代码
    
    if wkt and osr is not None:
        try:
            sr = osr.SpatialReference()
            if sr.ImportFromWkt(wkt) == 0:
                # ✅ 修复: 统一设置 axis mapping
                if hasattr(sr, "SetAxisMappingStrategy") and hasattr(osr, "OAMS_TRADITIONAL_GIS_ORDER"):
                    sr.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
                
                if hasattr(sr, "AutoIdentifyEPSG"):
                    try:
                        sr.AutoIdentifyEPSG()
                        code = sr.GetAuthorityCode(None)
                        # ...
                        diagnostics.append(f"epsg_identified:{code}")
```

### 涉及文件

- `rs_scan/features/extractor.py::_extract_projection()` - 行 436-499
- `rs_scan/features/extractor.py::_reproject_extent()` - 行 567-612

---

## S1-RS-004: 子数据集选择 - 静默地取第一个可打开的，可能错选

### 风险

当 Extent 或元数据判断失败时，系统自动选择 **第一个可打开的子数据集**。但对于复杂的 HDF/NetCDF 文件：

1. 第一个可打开的子数据集 **不一定是主产品**
2. HDF-EOS 中，第一个条目通常是元数据或维度信息，不是数据
3. NetCDF 中，变量顺序任意，第一个可能是辅助变量
4. **无警告无错误** - 静默返回错误的子数据集特征

### 触发场景

```python
# MODIS HDF 文件: MOD02HKM.A2024001.hhhh.006.2024001hhmm.hdf
# 子数据集顺序 (GDAL SUBDATASETS 元数据):
# [0] HDF4_EOS:EOS_GRID:"MOD02HKM...":MODIS_SWATH_Type_L1B:EV_500_Aggr1km_RefSB
# [1] HDF4_EOS:EOS_GRID:"MOD02HKM...":MODIS_SWATH_Type_L1B:EV_250_Aggr1km_RefSB
# [2] HDF4_EOS:EOS_GRID:"MOD02HKM...":MODIS_SWATH_Type_L1B:EV_Emissive

# 当主数据集 RasterCount==0 时（HDF 容器型）
# 代码会取 [0]，可能是对的
# 但对于某些文件组织方式，正确的是 [1] 或 [2]
# 无法知道 → 静默选错

# 另一个案例: 某 NetCDF 气候数据
# 子数据集 [0]: time (一维)
# 子数据集 [1]: lat (一维)
# 子数据集 [2]: temperature (三维: time, lat, lon)
# 代码会取 [0]，返回完全错误的产品类型
```

### 代码位置

**File**: `rs_scan/features/extractor.py`

**函数**: `_resolve_primary_dataset()` - 行 275-306

```python
def _resolve_primary_dataset(self, ds, path: Path, subdatasets: List[SubdatasetFeature], diagnostics: List[str]):
    # ...
    # 选第一个 open_ok 的子数据集
    for sd in subdatasets:
        if not sd.open_ok:
            continue
        try:
            sub_ds = gdal.OpenEx(sd.name, gdal.OF_RASTER)
            if sub_ds is not None and sub_ds.RasterCount > 0:
                # ❌ 选了第一个可打开的，无检查是否是主产品
                setattr(ds, "_subds_handle", sub_ds)
                return sub_ds, sd.name
            sub_ds = None
        except Exception as e:
            diagnostics.append(f"subdataset_resolve_failed:{sd.name}:{e}")
    return ds, None
```

### 影响

1. **HDF/NetCDF 产品误识别**: 打开错误的子数据集
2. **波段数误判**: 一维辅助变量被当成二维栅格
3. **分辨率错误**: 元数据变量的 "分辨率" 完全无意义
4. **规则引擎级联误判**: 所有后续分类都基于错数据

### 修复建议

```python
def _resolve_primary_dataset(self, ds, path: Path, subdatasets: List[SubdatasetFeature], diagnostics: List[str]):
    try:
        if ds.RasterCount > 0:
            return ds, None
    except Exception:
        pass

    # ✅ 修复: 智能选择主子数据集
    
    # 启发式 1: 优先选择波段数最多的
    best_sd = None
    best_band_count = 0
    for sd in subdatasets:
        if not sd.open_ok:
            continue
        try:
            sub_ds = gdal.OpenEx(sd.name, gdal.OF_RASTER)
            if sub_ds is not None:
                bc = sub_ds.RasterCount
                # 跳过一维或很小的数据集（可能是辅助变量）
                if bc >= 1 and bc > best_band_count:
                    if best_sd:
                        best_sd[1] = None  # 关闭前一个
                    best_sd = (sd.name, sub_ds)
                    best_band_count = bc
                else:
                    sub_ds = None  # 不是最好的
        except Exception as e:
            diagnostics.append(f"subdataset_resolve_failed:{sd.name}:{e}")
    
    if best_sd:
        diagnostics.append(f"subdataset_selected_heuristic:band_count_based:{best_sd[0]}")
        setattr(ds, "_subds_handle", best_sd[1])
        return best_sd[1], best_sd[0]
    
    return ds, None
```

### 涉及文件

- `rs_scan/features/extractor.py::_resolve_primary_dataset()` - 行 275-306

---

## S1-RS-005: NoData 值处理缺失 - 统计数据污染

### 风险

虽然代码提取了 NoData 值，但 **未在后续分析中使用**。

当计算波段统计 (stats_min, stats_max, stats_mean) 时：
- GDAL `GetStatistics()` 返回的统计值 **包含 NoData**
- 对于大量 NoData 像素的文件（如覆盖大部分海洋的陆地影像），统计严重偏差
- 例如: 所有有效陆地像素都是 50-200，但包括海洋 NoData (-9999) 后，min=-9999

这导致：
- 热红外影像 NoData=-32768 时，stats_min 错误判为极端低温
- 可能被误判为 "单波段热红外" → `SingleBandThermalRule`

### 触发场景

```python
# Landsat 热红外单波段产品
# 实际有效值: 273-320 K (0-47 °C)
# 但 NoData = -32768
# 统计显示: min=-32768, max=320, mean≈-100
# 规则引擎检查 b.stats_min is not None and b.stats_max is not None
# 然后检查 (200 <= min <= 340 and 200 <= max <= 340) 
# -32768 不在 [200, 340] → 不匹配
# 但 max=320 还是在范围内 → 规则可能误判

# 另一个风险: 融合产品的背景像素值为 0
# 如果 NoData 也是 0，统计会严重偏差
# mean 会被误计为 0
```

### 代码位置

**File**: `rs_scan/features/extractor.py`

**函数**: `_extract_nodata_summary()` - 行提取

**问题**: 虽然提取了 NoData，但规则引擎中的 `SingleBandThermalRule` 不用它

```python
class SingleBandThermalRule(BaseRule):
    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        b = fv.bands[0]
        if b.stats_min is None or b.stats_max is None:
            return None
        # ❌ 无检查 NoData 是否影响了 stats_min/max
        if 200 <= b.stats_min <= 340 and 200 <= b.stats_max <= 340:
            return RuleHit(...)
```

### 影响

1. **单波段产品误判**: 热红外/LST 可能被错分类
2. **统计数据污染**: 后续所有基于统计的规则都可能出错
3. **融合产品背景值错误**: 二值掩码产品统计错误

### 修复建议

```python
# 在 extractor.py 中计算统计时，应该排除 NoData
def _band_to_feature(self, b, i: int, diagnostics: List[str]) -> BandFeature:
    # ... 现有代码
    
    s_min = s_max = s_mean = s_std = None
    nodata = b.GetNoDataValue()
    
    if self.compute_stats:
        # ... 获取统计
        if stats and len(stats) == 4:
            # 警告: 如果 NoData 很多，统计可能被污染
            if nodata is not None:
                # 尝试使用 GDAL 的 "ignore nodata" 功能（如果可用）
                try:
                    # GDAL 高版本支持此参数
                    stats = b.GetStatistics(int(self.stats_approx), 0, skipNoData=True)
                except TypeError:
                    # 低版本不支持，只能用默认
                    pass
    
    # ... 其他代码

# 在规则引擎中使用 NoData
class SingleBandThermalRule(BaseRule):
    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        b = fv.bands[0]
        if b.stats_min is None or b.stats_max is None:
            return None
        
        # ✅ 修复: 检查 NoData 是否污染了统计
        nodata = fv.nodata_summary.get(0) if fv.nodata_summary else None
        if nodata is not None and (b.stats_min == nodata or b.stats_max == nodata):
            # 统计可能被 NoData 污染，不可信
            return RuleHit(
                rule_id=self.id,
                weight=0.3,  # 降低权重
                votes={},
                reason=f"stats unreliable: nodata value {nodata} present",
                warnings=[f"stats_contaminated_by_nodata:{nodata}"],
            )
        
        # ... 继续检查
```

### 涉及文件

- `rs_scan/features/extractor.py::_band_to_feature()` - 统计计算
- `rs_scan/rules/builtin/band_rules.py::SingleBandThermalRule::evaluate()` - 热红外判断

---

## S1-RS-006: 文件名分类器的 Silent Failure - 无属性处理

### 风险

`classifier.py` 中的 `_classify_image_type()` 函数使用文件名关键词进行初级分类，但：

1. **关键词匹配太宽松**: `_contains_any()` 会匹配包含关键词的任何字符串
2. **无多步验证**: 匹配到关键词就直接返回，不检查其他特征是否一致
3. **Silent failure**: 如果关键词误匹配（如文件名包含"L1A"但实际是 L2），直接返回错误结果，无警告

### 触发场景

```python
# 文件名: "archive_L1A_backup_sentinel2_processed_L2A_2024.tif"
# 代码会匹配到 "L1A" → 返回 L1A
# 但实际从元数据来看是 L2A
# 无二次验证，直接返回

# 另一个案例: "GF1_PMS1_20230101_sample.tif"
# 匹配到 "gf1_pms1" → 假设是多光谱 4 波段
# 但实际这是全色产品 1 波段
# 代码未验证波段数是否与载荷表一致
```

### 代码位置

**File**: `rs_scan/classifier.py`

**函数**: `_classify_image_type()` - 行 69-150+ 和 `_contains_any()` - 行 44-57

```python
def _classify_image_type(...) -> str:
    # 行 94-96
    payload_key = _detect_satellite_payload(file_name)
    if payload_key:
        payload = SATELLITE_PAYLOADS[payload_key]
        # ❌ 仅基于名字，不验证波段数
        if payload.get("is_sar"):
            return "SAR雷达影像"  # 直接返回，无验证

# _contains_any 太宽松
def _contains_any(value: str, keywords: list[str]) -> bool:
    # 这会匹配 "Landsat_L1_processed_L2A" 时返回 True for "L1"
    # 因为 "L1" 在字符串中（虽然是 "L1A" 的一部分）
```

### 影响

1. **产品级别误判**: L1/L2/L3 级别识别错误
2. **卫星载荷误识别**: Sentinel-1 SAR 被当成 Sentinel-2 光学
3. **多源数据混淆**: Landsat 8/9 波段数不同，文件名不够区分

### 修复建议

```python
def _classify_image_type(...) -> str:
    # ... 现有代码
    
    # 当从文件名判断时，增加验证
    payload_key = _detect_satellite_payload(file_name)
    if payload_key:
        payload = SATELLITE_PAYLOADS[payload_key]
        
        # ✅ 修复: 验证波段数是否一致
        expected_bands_ms = payload.get("multispectral_bands")
        if expected_bands_ms and band_count > 0:
            if abs(band_count - expected_bands_ms) > 2:  # 允许 ±2 的容差（可能有 QA 波段）
                # 不匹配，降级为文件名提示而非确定
                # 继续走其他规则
                pass
            else:
                # 波段数吻合，更有信心
                if payload.get("is_sar"):
                    return "SAR雷达影像"
        else:
            # 无法验证波段数，发出诊断但不返回
            if payload.get("is_sar"):
                return "SAR雷达影像"

# 改进 _contains_any 以支持词边界匹配
def _contains_any_strict(value: str, keywords: list[str]) -> bool:
    """Strict keyword matching with word boundary checks."""
    v = value.lower()
    for kw in keywords:
        k = str(kw).strip().lower()
        if not k:
            continue
        # 所有关键词都应该用词边界匹配
        pattern = rf"(?<![a-z0-9_]){re.escape(k)}(?![a-z0-9_])"
        if re.search(pattern, v):
            return True
    return False
```

### 涉及文件

- `rs_scan/classifier.py::_classify_image_type()` - 行 69-150+
- `rs_scan/classifier.py::_contains_any()` - 行 44-57

---

# S2-HIGH（高风险问题）

## S2-RS-001: 投影名称字符串匹配 - 拼写错误风险

### 风险

`_extract_projection()` 使用 `"polar_stereographic" in lower` 进行投影识别，但：
- GDAL 返回的投影名称格式不统一
- 某些版本可能返回 "Polar_Stereographic" (下划线)，某些版本 "Polar Stereographic" (空格)
- 大小写也可能不同

### 代码

```python
if proj_name:
    lower = proj_name.lower()
    is_polar = "polar_stereographic" in lower or "stereographic" in lower  # ❌ 容易失配
```

### 修复

```python
if proj_name:
    lower = proj_name.lower().replace("_", " ").replace("-", " ")
    is_polar = "polar" in lower and "stereographic" in lower
    is_sino = "sinusoidal" in lower
    is_utm = "transverse" in lower and "mercator" in lower or "utm" in lower
```

---

## S2-RS-002: 元数据域截断无警告

### 风险

`_extract_metadata_domains()` 限制每个域最多 200 个键，超过时静默截断：

```python
if len(md) > self.max_metadata_keys_per_domain:
    diagnostics.append(f"metadata_truncated:{d or 'DEFAULT'}:{len(md)}")
    md = dict(list(md.items())[:self.max_metadata_keys_per_domain])
```

对于 HDF-EOS，重要的元数据往往在后面（因为 GDAL 按字母顺序）。

### 影响

- MODIS 元数据可能被截断
- 产品级别、时间戳等关键信息丢失

### 修复

排序优先级：已知关键词优先保留

---

## S2-RS-003: 子数据集打开检查未关闭句柄

### 代码

```python
try:
    sds = gdal.OpenEx(sd_name, gdal.OF_RASTER)
    open_ok = sds is not None
    sds = None  # 仅是赋值，不是关闭
except Exception:
    pass
```

`sds = None` 无法立即关闭 GDAL 句柄，只是删除 Python 引用。

---

## S2-RS-004: Extent 跨越 ±180° 经线的隐性假设

### 风险

当影像跨越国际日期变更线 (±180° 经线) 时，Extent 可能出现 (150, -90, -160, 90) 的情况。但代码无特殊处理。

### 影响

- 太平洋岛屿数据处理错误
- 影像搜索/过滤失效

---

## S2-RS-005: SAR 与光学数据混淆风险

### 代码

```python
class ComplexDtypeRule(BaseRule):
    def evaluate(self, fv: FeatureVector, kb: Any) -> Optional[RuleHit]:
        complex_types = [d for d in fv.dtype_set() if d.startswith("C")]
        if not complex_types:
            return None
        return RuleHit(..., votes={"SAR_SLC": 1.0, "SAR": 0.6})
```

复数类型是 SAR SLC 的强特征，但某些处理后的光学产品也可能有复数波段（如相位数据）。

---

## S2-RS-006: Landsat vs Sentinel 分辨率混淆

### 风险

Sentinel-2 和 Landsat 的多光谱波段分辨率不同（10m vs 30m），但规则引擎仅根据分辨率判断。

当用户将 Sentinel-2 进行模糊采样到 30m 并重新命名时，可能被误判为 Landsat。

---

## S2-RS-007: 坐标转换异常处理太宽松

### 代码

```python
for cx, cy in corners:
    try:
        lon, lat, _ = ct.TransformPoint(cx, cy)
        if math.isfinite(lon) and math.isfinite(lat):
            lons.append(lon)
            lats.append(lat)
    except Exception:  # ❌ 吃掉所有异常
        continue
```

某些坐标转换异常（如投影参数不完整）会被忽略，导致 Extent 基于不完整的角点集合。

---

## S2-RS-008: Haversine 计算的极地退化

### 代码

```python
def _haversine_diag_km(self, min_lon, min_lat, max_lon, max_lat) -> float:
    # ...
    c = 2 * math.asin(min(1.0, math.sqrt(a)))
    return _EARTH_RADIUS_M * c / 1000.0
```

当影像在极地（lat ≈ ±90°）时，使用简单的 Haversine 公式会产生大误差。

---

# 总结表

| 级别 | 问题 | 影响 | 修复难度 |
|------|------|------|--------|
| S1 | Extent 浮点精度 | 坐标范围错误 | 简单 |
| S1 | 分辨率计算旋转混淆 | SAR 产品误判 | 中等 |
| S1 | 坐标轴顺序不一致 | 投影转换错误 | 中等 |
| S1 | 子数据集选择启发式差 | HDF/NetCDF 误判 | 中等 |
| S1 | NoData 统计污染 | 热红外误判 | 简单 |
| S1 | 文件名分类 Silent Failure | 产品级别错误 | 中等 |
| S2 | 投影名称匹配不稳定 | 极地投影识别失效 | 简单 |
| S2 | 元数据截断无警告 | HDF 元数据丢失 | 简单 |
| S2 | 句柄关闭不完整 | 资源泄漏 | 简单 |
| S2 | ±180° 经线跨越 | 太平洋数据错误 | 中等 |
| S2 | SAR/光学混淆 | 传感器误判 | 简单 |
| S2 | Sentinel vs Landsat | 卫星误判 | 简单 |
| S2 | 异常处理太宽松 | Extent 不完整 | 简单 |
| S2 | 极地 Haversine 退化 | 极地 span 计算错误 | 简单 |

---

## 修复优先级

**立即修复（24小时）**:
1. S1-RS-001: Extent 有效性检查
2. S1-RS-005: NoData 污染
3. S1-RS-006: 文件名分类验证

**本周修复**:
4. S1-RS-002: 旋转矩阵处理
5. S1-RS-003: 坐标轴顺序一致
6. S1-RS-004: 子数据集启发式

**计划修复**:
7-14. S2 级问题

---

## 建议

1. **增加单元测试**: 针对各种投影、子数据集、极地数据的测试集
2. **添加诊断模式**: 当产品分类为"可疑"时输出详细诊断
3. **遥感工程 Review**: 在 Sentinel、MODIS、Landsat 真实数据上验证
4. **建立反馈机制**: 用户反馈错误分类时更新规则
