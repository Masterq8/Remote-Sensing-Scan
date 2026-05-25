# RSScan遥影巡检

基于 Python + GDAL 的遥感影像智能扫描分析系统，提供 CLI 与 FastAPI 后端两种运行方式。

## 1. 功能说明

- 自动遍历指定磁盘目录，递归检索遥感影像文件
- 支持格式：`.tif`、`.tiff`、`.img`、`.jp2`、`.hdf`、`.nc`
- 自动提取信息：
  - 文件大小
  - 存储路径
  - 影像宽高
  - 波段数量
  - 空间分辨率
  - 地理坐标范围
  - 投影坐标系
  - 文件创建时间
- 智能分类：
  - 光学影像（Optical）
  - 多光谱影像（Multispectral）
  - SAR雷达影像（SAR）
  - 高光谱影像（Hyperspectral）
  - 原始影像（Original）与融合拼接影像（MosaicOrFusion）
- 异常处理：
  - 自动跳过损坏文件、不可识别文件
  - 不中断整体扫描流程
- 后端任务控制：
  - 启动 / 暂停 / 停止扫描
  - 实时进度、统计、地图范围与异常列表查询
- 输出：自动生成 UTF-8 BOM (`utf-8-sig`) 编码 CSV，Excel 可直接打开

## 2. 项目结构

```text
Remote-Sensing-Scan/
├─ main.py
├─ requirements.txt
├─ config.example.json
├─ backend/
│  ├─ __init__.py
│  ├─ main.py
│  ├─ config.py
│  ├─ scan_manager.py
│  └─ schemas.py
└─ rs_scan/
   ├─ __init__.py
   ├─ config.py
   ├─ models.py
   ├─ classifier.py
   ├─ scanner.py
   └─ csv_exporter.py
```

## 3. 运行环境

- Python 3.9+
- GDAL 3.4+
- Windows / Linux 服务器

## 4. 部署步骤

### 4.1 创建虚拟环境（推荐）

Windows PowerShell:

```powershell
cd f:\VScodeProject\Remote-Sensing-Scan
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Linux / macOS:

```bash
cd /path/to/Remote-Sensing-Scan
python3 -m venv .venv
source .venv/bin/activate
```

### 4.2 安装依赖

```bash
pip install -r requirements.txt
```

> 如果 `pip install GDAL` 失败，请先安装系统级 GDAL，再安装与其版本匹配的 Python 包。

## 5. 快速开始

### 方式 A：命令行直接传参

```bash
python main.py --scan-root "F:/RemoteSensingData" --output-csv "./output/rs_scan_report.csv"
```

### 方式 B：使用 JSON 配置文件

1. 复制 `config.example.json` 为你自己的配置文件，例如 `config.json`
2. 修改其中的 `scan_root`、`exclude_dirs`、分类规则
3. 执行：

```bash
python main.py --config config.json
```

### 方式 C：启动后端 API（FastAPI）

```bash
python -m backend.main
```

默认监听 `http://0.0.0.0:8000`，核心接口示例：

- `POST /api/scan/start`
- `POST /api/scan/pause`
- `POST /api/scan/stop`
- `GET /api/scan/status`
- `GET /api/images/list`
- `GET /api/images/statistics`
- `GET /api/export/csv`

### 可选参数

- `--scan-root`：扫描根目录
- `--output-csv`：输出 CSV 路径
- `--config`：JSON 配置文件路径
- `--non-recursive`：关闭递归扫描

## 6. 配置说明（可自由修改）

在 `config.example.json` 或你自定义的 `config.json` 中可调整：

- 扫描目录：`scan_root`
- 输出路径：`output_csv`
- 排除目录：`exclude_dirs`
- 支持后缀：`supported_extensions`
- 递归开关：`recursive`
- 影像判定规则：`classification`

关键分类规则字段：

- `hyperspectral_band_threshold`：高光谱最小波段阈值（默认 100）
- `multispectral_band_min/max`：多光谱波段范围（默认 4-20）
- `sar_name_keywords`：文件名包含这些关键词时判定为 SAR
- `mosaic_name_keywords`：文件名包含这些关键词时判定为融合拼接结果

## 7. 输出字段说明

CSV 字段如下：

- `file_name`：文件名
- `file_path`：完整路径
- `file_size_mb`：文件大小（MB）
- `width`：宽度（像素）
- `height`：高度（像素）
- `band_count`：波段数
- `resolution_x` / `resolution_y`：分辨率
- `extent_min_x` / `extent_min_y` / `extent_max_x` / `extent_max_y`：地理范围
- `projection`：投影信息（WKT）
- `created_time`：创建时间（Windows）或修改时间（Linux）
- `image_category`：影像类型分类
- `product_level`：原始或融合拼接判定
- `driver_name`：GDAL 驱动名
- `status`：`OK` 或 `SKIPPED`
- `message`：异常信息（若被跳过）
- `data_product_level`：产品级别识别结果（L1A/L2A/正射等）
- `anomaly_flag`：交叉校验异常标记（分辨率/波段/地理坐标）

## 8. 稳定性与异常处理设计

- 仅扫描指定扩展名，降低非影像干扰
- 使用 `gdal.OpenEx(..., gdal.OF_RASTER)` 进行栅格安全打开
- 单文件异常不会中止全局任务，错误会记录到 CSV
- 对缺失地理参考的影像，地理范围与分辨率写入 `0`
- GDAL 资源在单文件处理后立即释放，避免句柄泄漏
- 扫描线程状态读写加锁，避免并发读取时数据不一致
- GDAL3+ 坐标转换强制传统 GIS 轴顺序（lon/lat），避免经纬度颠倒
- 短关键词按边界匹配，降低 SAR/产品级别误判率

## 9. 服务器部署建议

- 使用计划任务（Windows Task Scheduler / Linux cron）定时执行
- 建议按日期输出 CSV，例如 `rs_scan_report_20260518.csv`
- 数据量较大时，按一级目录拆分扫描任务并并行调度

## 10. 常见问题

### Q1: 扫描结果为空？

- 检查 `scan_root` 是否正确
- 检查目录下是否存在受支持后缀
- 检查是否被 `exclude_dirs` 误排除

### Q2: 某些文件被标记 SKIPPED？

- 可能是损坏文件或当前 GDAL 驱动不支持
- 查看 CSV 的 `message` 字段定位具体原因

### Q3: 分类不符合业务规则？

- 直接调整 `classification` 下的关键词和阈值
- 推荐结合你们的命名规范完善关键词

---

如需继续扩展，可增加：

- 写入数据库（PostgreSQL / MySQL）
- 统计图表报表
- Web API 服务化（FastAPI）
- 多进程并发扫描
