# RSScan 遥感影像智能资产管理系统

> **项目路径**: `f:\VScodeProject\Remote-Sensing-Scan`
> **目标**: 自动识别遥感影像在**遥感生产流程中的阶段**，而非简单文件类型分类。
> **核心理念**: 多特征联合推理 = 文件名 + GDAL元数据 + Raster特征 + 空间信息

---

## 1. 系统架构总览

```
┌─────────────────────────────────────────────────────────────┐
│                    前端 (Vue 3 + Vite)                        │
│   port 5173                                                  │
│   Element Plus UI / 响应式布局 / 主题切换                      │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP REST API
┌──────────────────────────▼──────────────────────────────────┐
│                  后端 (FastAPI + Uvicorn)                     │
│   port 8000                                                  │
│   backend/scan_manager.py  — 扫描生命周期管理                  │
└──────────────────────────┬──────────────────────────────────┘
                           │
┌──────────────────────────▼──────────────────────────────────┐
│              核心引擎 rs_scan/ (纯 Python 计算)               │
│                                                              │
│  Scanner ──▶ FeatureExtractor ──▶ RuleEngine ──▶ 结果        │
│  (找文件)     (提特征)            (规则推理)                   │
│                   │                    ▲                     │
│                   │              ┌─────┴──────┐              │
│                   │              │ KnowledgeBase│              │
│                   │              │ (产品指纹库)  │              │
│                   │              └────────────┘              │
│                   ▼                                          │
│            FeatureVector                                     │
│         (统一特征数据结构)                                     │
└─────────────────────────────────────────────────────────────┘
```

**四层职责严格分离**:
1. **Scanner** — 只负责找到文件（不打开、不读 GDAL）
2. **FeatureExtractor** — 只负责提取特征向量（不做分类）
3. **RuleEngine** — 只负责规则推理（多规则加权投票）
4. **KnowledgeBase** — 只负责遥感产品知识库（指纹匹配）

---

## 2. 目录结构

```
Remote-Sensing-Scan/
├── backend/                    # FastAPI 后端服务
│   ├── main.py                 # API 路由定义 (启动入口)
│   ├── scan_manager.py         # 扫描生命周期管理 (核心编排)
│   ├── schemas.py              # Pydantic 请求/响应模型
│   ├── config.py               # 后端配置
│   └── __init__.py
│
├── rs_scan/                    # 核心遥感分析引擎
│   ├── scanner/scanner.py      # 文件扫描器 (仅遍历目录)
│   ├── features/
│   │   ├── extractor.py        # 特征提取器 (GDAL → FeatureVector)
│   │   └── schema.py           # FeatureVector 及子特征数据结构
│   ├── rules/
│   │   ├── engine.py           # 规则引擎 (多规则加权推理)
│   │   ├── types.py            # Rule/RuleHit/ReasoningResult 协议
│   │   └── builtin/
│   │       ├── __init__.py     # default_rules() 注册所有规则
│   │       ├── base.py         # BaseRule 抽象基类
│   │       ├── band_rules.py   # 波段/数据类型/统计规则 (6条)
│   │       ├── kb_rules.py     # KB指纹匹配 + 文件名辅助规则 (2条)
│   │       ├── spatial_rules.py# 投影/分辨率/空间范围规则 (7条)
│   │       ├── metadata_rules.py # 元数据/子数据集/压缩规则 (6条)
│   │       └── production_rules.py # 生产流程阶段识别规则 (8条)
│   ├── kb/
│   │   ├── knowledge_base.py   # 产品指纹知识库
│   │   └── products.yaml       # 外部产品指纹YAML (可选)
│   ├── pipeline/pipeline.py    # 流水线编排 (Scanner→Extractor→Engine)
│   ├── models.py               # ImageRecord 数据类
│   └── config.py               # 扫描配置/阈值常量
│
├── frontend/                   # Vue 3 前端
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js
│   └── src/
│       ├── App.vue             # 主布局 + 轮询/状态管理
│       ├── main.js             # Vue 入口
│       ├── api/
│       │   ├── client.js       # Axios 客户端
│       │   └── rsScanApi.js    # API 方法封装
│       ├── components/
│       │   ├── TopNav.vue      # 顶栏导航
│       │   ├── ScanControlCard.vue  # 扫描控制面板
│       │   ├── ProgressCard.vue     # 进度展示 (含当前文件)
│       │   ├── StatsChartsCard.vue  # 统计图表
│       │   ├── LedgerTableCard.vue  # 影像台账表格
│       │   ├── ImageDetailDrawer.vue # 遥感影像详情抽屉
│       │   └── AlertCard.vue   # 异常提示
│       ├── composables/
│       │   └── useTheme.js     # 主题切换
│       └── styles/
│           ├── base.css
│           └── themes.css
│
├── logs/                       # 扫描日志 & SQLite 数据库
├── requirements.txt
└── README.md
```

---

## 3. 核心数据流

### 3.1 扫描流程（两阶段）

```
阶段1: 快速扫描目录
  Scanner.iter_files_robust() → 收集所有目标文件路径 → total_files 计数

阶段2: 逐文件处理
  for each file:
    Pipeline.classify_file(file) → RSResult
    ├── FeatureExtractor.extract(file) → FeatureVector
    │     ├── _extract_file_meta()      → FileMetaFeature (名称/大小/时间/目录)
    │     ├── _probe_driver()           → driver {short, long}
    │     ├── _extract_metadata_domains()→ metadata_domains{domain: {k:v}}
    │     ├── _extract_subdatasets()    → [SubdatasetFeature]
    │     ├── _resolve_primary_dataset()→ HDF/NetCDF子数据集选择
    │     ├── _extract_raster_summary() → {width, height, band_count}
    │     ├── _extract_bands()          → [BandFeature] (每波段详情)
    │     ├── _extract_projection()     → ProjectionFeature (EPSG/WKT)
    │     ├── _extract_spatial()        → SpatialFeature (extent/分辨率)
    │     ├── _extract_compression()    → CompressionFeature
    │     ├── _extract_overview_summary()→ 金字塔信息
    │     └── _extract_nodata_summary() → NoData 汇总
    │
    └── RuleEngine.reason(fv) → ReasoningResult
          for each Rule (共30条):
            if rule.applicable(fv):
              RuleHit = rule.evaluate(fv, kb)
              scores[category] += RuleHit.weight × RuleHit.votes[category]
          └── 加权聚合 → {category, confidence, reasons, warnings, scores}

  进度更新: self.progress = processed / total_files × 100
```

### 3.2 FeatureVector 数据结构

```python
FeatureVector:
  file_meta: FileMetaFeature      # 路径/名称/大小/扩展名/父目录/filename_hint
  driver: {short, long}           # GDAL Driver (GTiff/HDF4/netCDF/...)
  raster: {width, height, band_count}
  bands: [BandFeature]            # 每波段: dtype/NoData/统计值/金字塔/元数据
  projection: ProjectionFeature   # WKT/EPSG/is_projected/is_utm/is_sinusoidal/...
  spatial: SpatialFeature         # geotransform/extent_WGS84/像素分辨率(米)
  compression: CompressionFeature # algorithm/tiled/block_size/interleave
  metadata_domains: {domain: {k: v}}  # GDAL 全部元数据域
  subdatasets: [SubdatasetFeature]    # HDF/NetCDF 子数据集列表
  has_overviews: bool
  overview_summary: {any, all, max_levels, factors}
  nodata_summary: {any_have, all_have, values}
  diagnostics: [str]              # 提取过程中的异常/警告
```

### 3.3 ReasoningResult 数据结构

```python
ReasoningResult:
  category: str                # 最终分类 (如 "Sentinel2_L1C", "Training_Sample")
  confidence: float            # 0~1 置信度
  reasons: [{rule_id, weight, votes, reason, evidence}]  # 每条命中规则
  warnings: [str]              # 异常/告警
  runner_ups: [(category, score)]  # Top-2/3 候选
  ambiguous: bool              # 是否存在歧义
  scores: {category: score}    # 所有类别得分
```

---

## 4. 规则体系 (30条规则)

### 4.1 生产流程阶段识别规则 (8条, 高权重)

| 规则 ID | 权重 | 识别目标 |
|---------|------|---------|
| `PATCH_TILE_DETECTION` | 0.85 | 分割样本/AI训练样本 (小尺寸+固定尺寸+目录名+文件名) |
| `CLASSIFICATION_RESULT` | 0.8 | 分类结果 (单波段Byte+ColorTable+范围0-255) |
| `MASK_PRODUCT` | 0.75 | 掩膜产品 (Byte二值0/1或0/255) |
| `FUSION_PANSHARPEN` | 0.7 | 融合/全色锐化 (元数据pansharp+3-4波段+高分辨率) |
| `MOSAIC_PRODUCT` | 0.65 | 拼接/镶嵌 (元数据mosaic+大范围) |
| `MULTI_TEMPORAL` | 0.6 | 多时相合成 (元数据composite/temporal) |
| `RESAMPLED_PRODUCT` | 0.55 | 重采样产品 (元数据resample/warp+整数分辨率) |
| `CROPPED_PRODUCT` | 0.5 | 裁剪产品 (元数据subset/clip/crop) |

### 4.2 波段/数据类型规则 (6条)

| 规则 ID | 权重 | 触发条件 |
|---------|------|---------|
| `BAND_DTYPE_COMPLEX` | 0.95 | 复数数据类型 → SAR SLC |
| `BAND_COUNT_HYPER` | 0.9 | ≥60波段+一致dtype → 高光谱 |
| `BAND_COUNT_MS` | 0.6 | 4-20波段+非复数 → 多光谱 |
| `STATS_THERMAL_RANGE` | 0.7 | 单波段Float32+180-360K → 热红外 |
| `STATS_INDEX_RANGE` | 0.7 | 单波段Float32+[-1,1] → 指数产品 |
| `STATS_DEM_RANGE` | 0.65 | 单波段Int16+高程范围 → DEM |

### 4.3 投影/空间规则 (7条)

| 规则 ID | 权重 | 触发条件 |
|---------|------|---------|
| `PROJ_SINUSOIDAL` | 0.85 | 正弦投影 → MODIS |
| `PROJ_POLAR` | 0.7 | 极射投影 → 极地产品 |
| `RES_VHR` | 0.45 | ≤1m → 甚高分辨率 |
| `RES_HR` | 0.4 | 1-10m → 高分辨率 |
| `RES_MR` | 0.4 | 10-60m → 中分辨率 |
| `RES_COARSE` | 0.5 | ≥250m → 粗分辨率 |
| `EXTENT_GLOBAL` | 0.6 | ≥10000km → 全球产品 |

### 4.4 元数据规则 (6条)

| 规则 ID | 权重 | 触发条件 |
|---------|------|---------|
| `META_HDFEOS` | 0.9 | HDFEOS元数据 → EOS产品 |
| `META_NETCDF_CF` | 0.8 | CF Conventions → 气候NetCDF |
| `META_RPC_PRESENT` | 0.7 | RPC域 → VHR L1产品 |
| `META_GEOLOCATION` | 0.6 | GEOLOCATION域 → swath数据 |
| `META_SUBDS_PATTERN` | 0.85 | 子数据集名含MOD/MYD/VIIRS |
| `OVERVIEW_PRESENT` | 0.35 | 金字塔存在 → 已加工产品 |
| `COMPRESSION_HINT` | 0.2 | 压缩方式提示 |

### 4.5 知识库+文件名规则 (2条)

| 规则 ID | 权重 | 触发条件 |
|---------|------|---------|
| `KB_FINGERPRINT_MATCH` | 0.95 | KnowledgeBase 产品指纹匹配 |
| `FILENAME_HINT` | 0.35 | 文件名关键词 (Sentinel/Landsat/MODIS/GF/FY3/SIC/NDVI/mosaic/fusion/resample等) |

### 规则引擎推理逻辑

```
1. 遍历所有规则：if applicable(fv) → evaluate(fv, kb) → RuleHit
2. 加权聚合: scores[cat] += hit.weight × hit.votes[cat]
3. 排序: ranked = sorted(scores, by score desc)
4. 置信度计算: confidence = 0.6 × margin + 0.4 × coverage
   - margin = (top_score - runner_score) / top_score
   - coverage = total_applied_weight / target_weight_sum
5. 歧义检测: margin < 0.15 → ambiguous
6. 互斥校验: 同组内多个类别同时高分 → warning
```

---

## 5. API 接口

Base URL: `http://127.0.0.1:8000`

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/api/scan/start` | 启动扫描 `{scan_root, exclude_dirs}` |
| POST | `/api/scan/pause` | 暂停扫描 |
| POST | `/api/scan/stop` | 终止扫描 |
| GET | `/api/scan/status` | 状态 `{status, progress, scanned, identified, skipped, total_files, current_file}` |
| GET | `/api/scan/ledger?page&page_size&search&image_type` | 分页查询影像台账 |
| GET | `/api/scan/reasoning?file_path=` | 获取单个影像的完整详情 |
| GET | `/api/scan/stats` | 统计 `{distribution, level}` |
| GET | `/api/scan/alerts` | 告警列表 |
| GET | `/api/export/csv` | 导出CSV |

---

## 6. 前端 UI 布局

```
┌──────────────────────────────────────────────┐
│  TopNav (RSScan遥影巡检 / 帮助 / 主题切换)      │
├──────────────────────┬───────────────────────┤
│   左栏               │   右栏                 │
│  ┌────────────────┐  │  ┌─────────────────┐  │
│  │ 扫描控制区      │  │  │ 数据统计区       │  │
│  │ (目录/排除/按钮) │  │  │ (类型分布图      │  │
│  └────────────────┘  │  │  原始/融合占比)   │  │
│  ┌────────────────┐  │  └─────────────────┘  │
│  │ 进度展示区      │  │                       │
│  │ (进度条/已处理/  │  │                       │
│  │  总文件/当前文件) │  │                       │
│  └────────────────┘  │                       │
│  ┌────────────────┐  │                       │
│  │ 异常提示区      │  │                       │
│  └────────────────┘  │                       │
├──────────────────────┴───────────────────────┤
│  影像台账 (表格)                              │
│  列: 文件名|格式|大小|波段|尺寸|生产阶段|分类标签│
│       |数据用途|详情按钮                       │
└──────────────────────────────────────────────┘
```

### 影像详情抽屉 (ImageDetailDrawer)

点击表格中的"详情"按钮打开，包含以下分区：

```
┌─ 基础信息 ────────────────────────────────┐
│ 文件名 | 路径 | 大小 | 格式 | 创建时间      │
├─ Raster信息 ──────────────────────────────┤
│ 行列数 | 波段数 | 数据类型 | NoData        │
│ 压缩方式 | 金字塔 | 分块                  │
├─ 空间信息 ────────────────────────────────┤
│ 投影 | EPSG | 范围(WGS84) | 中心经纬度      │
│ 分辨率(原始) | 分辨率(米)                  │
├─ 遥感产品信息 ────────────────────────────┤
│ 生产阶段 | 数据用途 | 卫星 | 传感器         │
│ 产品级别 | 处理痕迹                       │
│ 是否原始/融合/重采样/分类结果/训练样本      │
├─ 统计信息 (波段表格) ─────────────────────┤
│ 波段 | 类型 | Min | Max | Mean | Std | NoData│
├─ GDAL Metadata (折叠面板) ────────────────┤
├─ 子数据集 (HDF/NetCDF) ──────────────────┤
└─ 分类推理详情 (折叠, 低优先级参考) ───────┘
```

---

## 7. 分类体系（遥感生产流程阶段）

系统输出以下分类类别，聚焦遥感生产流程：

| 分类标签 | 含义 | 典型特征 |
|---------|------|---------|
| `Training_Sample` | 分割样本/AI训练样本 | 小尺寸(256/512)、正方形、sample/train/chip目录 |
| `Classification_Result` | 土地覆盖分类结果 | 单波段Byte+ColorTable+值0-255 |
| `Mask_Product` | 掩膜产品 | 单波段Byte+二值模式 |
| `Fusion_Product` | 融合/全色锐化 | 4波段+高分辨率+元数据pansharp |
| `Mosaic_Product` | 拼接/镶嵌 | 大范围+元数据mosaic |
| `MultiTemporal_Composite` | 多时相合成 | 元数据composite/temporal |
| `Resampled_Product` | 重采样产品 | 整数分辨率+元数据resample/warp |
| `Cropped_Product` | 裁剪/子集 | 元数据subset/clip/crop |
| `Index_Product` | 指数产品 (NDVI/SIC等) | 单波段Float32+[-1,1]范围 |
| `SAR_SLC` / `SAR_Product` | SAR产品 | 复数dtype / 1-2波段+SAR元数据 |
| `DEM` | 数字高程模型 | 单波段Int16+高程范围 |
| `Hyperspectral` | 高光谱数据 | ≥60波段+一致数据类型 |
| `Sentinel2_L1C/L2A` | Sentinel-2产品 | KB指纹+文件名 |
| `Landsat_Raw` | Landsat产品 | KB指纹+文件名 |
| `MODIS_Raw` | MODIS产品 | 正弦投影+HDFEOS |
| `Gaofen_Raw` | 高分系列 | RPC元数据+VHR分辨率 |
| `Climate_NC` | 气候NetCDF | NetCDF+CF Conventions |
| `Unknown` | 无法识别 | 无规则命中（应尽量减少） |

---

## 8. 关键设计决策

### 8.1 文件名权重策略
- 文件名权重从旧版的 **0.1** 提升到 **0.35**
- 原因：遥感卫星产品命名规则（如 Sentinel-2 的 `T50TMK_20240101T030541`）具有强信息价值
- 但文件名仍不能单独决定分类，必须与 GDAL 特征联合判断

### 8.2 分割样本识别
- 小尺寸影像（256×256, 512×512）不再标记为"异常小文件"
- 通过目录名（sample/train/label/chip/tile/patch）+ 文件名 + 固定尺寸联合识别为 `Training_Sample`

### 8.3 进度条设计
- 两阶段：先快速扫描目录计总数 → 再逐文件处理
- 进度 = `processed / total_files × 100`
- 显示：已处理/总文件数、当前处理文件路径

### 8.4 规则权重与冲突处理
- 生产流程阶段规则（0.5-0.85权重）优先于通用分类规则
- 互斥组校验：SAR与Multispectral、DEM与Multispectral不能同时高分
- KB指纹匹配权重最高 0.95（硬约束失败则规则完全失效）

---

## 9. 启动方式

```bash
# 后端 (conda geo 环境)
conda run -n geo --no-capture-output python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# 前端
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```

- 后端: http://127.0.0.1:8000
- 前端: http://127.0.0.1:5173

依赖 (`requirements.txt`): `fastapi>=0.95`, `uvicorn[standard]>=0.22`, `pandas>=2.0`, `GDAL>=3.4`, `aiofiles>=23.1.0`

---

## 10. 扩展指南

### 添加新规则
1. 在 `rs_scan/rules/builtin/` 新建或编辑规则文件
2. 继承 `BaseRule`，实现 `applicable(fv)` 和 `evaluate(fv, kb)`
3. 在 `builtin/__init__.py` 的 `default_rules()` 中注册

### 添加新产品指纹
1. 编辑 `rs_scan/kb/products.yaml`（或在内置 `_DEFAULT_PRODUCTS` 列表中添加）
2. 指纹字段支持: `band_count_in`, `dtypes_any`, `pixel_size_m_range`, `driver_in`, `projection_is_*`, `metadata_keys_any`, `metadata_value_match`, `subdataset_pattern`

### 扩展特征提取
- 在 `rs_scan/features/extractor.py` 中添加新的 `_extract_*` 方法
- 在 `rs_scan/features/schema.py` 中扩展 `FeatureVector` 字段
