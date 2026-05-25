# RSScan遥影巡检 前端（Vue3）

面向科研场景的遥感影像扫描分析控制台，风格为现代简约 + 科研专业。

## 1. 技术栈

- Vue 3 + Vite
- Element Plus（组件与表格）
- ECharts（统计图表）
- Leaflet（地图可视化）
- Axios（后端接口通信）

## 2. 目录结构

```text
frontend/
├─ index.html
├─ package.json
├─ vite.config.js
├─ .env.example
└─ src/
   ├─ App.vue
   ├─ main.js
   ├─ api/
   │  ├─ client.js
   │  └─ rsScanApi.js
   ├─ components/
   │  ├─ TopNav.vue
   │  ├─ ScanControlCard.vue
   │  ├─ ProgressCard.vue
   │  ├─ StatsChartsCard.vue
   │  ├─ LedgerTableCard.vue
   │  ├─ MapViewCard.vue
   │  └─ AlertCard.vue
   ├─ composables/
   │  └─ useTheme.js
   ├─ styles/
   │  ├─ base.css
   │  └─ themes.css
   └─ mock/
      └─ mockData.js
```

## 3. 安装与运行

### 3.1 安装依赖

```bash
cd frontend
npm install
```

### 3.2 启动开发环境

```bash
npm run dev
```

默认访问：`http://localhost:5173`

### 3.3 构建生产包

```bash
npm run build
npm run preview
```

## 4. 后端接口对接说明

前端接口统一定义在 `src/api/rsScanApi.js`，默认基地址在：

- `.env`：`VITE_API_BASE_URL=http://127.0.0.1:8000/api`
- 对应 axios 客户端：`src/api/client.js`

预留接口：

- `POST /scan/start`：开始扫描
- `POST /scan/pause`：暂停扫描
- `POST /scan/stop`：终止扫描
- `GET /scan/status`：扫描状态与进度
- `GET /scan/ledger`：台账数据
- `GET /scan/stats`：统计数据
- `GET /scan/map-features`：地图覆盖范围
- `GET /scan/alerts`：异常信息
- `GET /scan/export-csv`：报表导出

> 当前前端已内置无后端回退（mock 数据），便于单独验收 UI。

## 5. 主题与风格配置

主题变量集中在 `src/styles/themes.css`：

- 浅色科研主题：深空蓝 + 浅青灰 + 米白
- 深色科研主题：夜间办公低亮对比方案
- 强调色控制在 2 种以内

切换入口：顶部导航右侧开关（浅/深）。

## 6. 模块说明

- 顶部导航：项目名、用户入口、帮助入口、主题切换
- 扫描控制区：目录输入、排除目录、开始/暂停/终止
- 进度展示区：线性进度条 + 实时计数
- 数据统计区：类型分布柱状图 + 原始/融合占比环图
- 台账区：搜索、筛选、排序、分页、导出
- 地图区：覆盖范围矩形标注，点击查看详情
- 异常区：损坏/异常文件告警卡片

## 7. 与 Python 后端（FastAPI/Flask）联调建议

1. 后端启用 CORS，允许前端域名（如 `http://localhost:5173`）。
2. 台账字段建议与当前后端 CSV 字段保持一致：
   - `file_name`、`file_path`、`file_size_mb`、`band_count`
   - `resolution_x`、`resolution_y`
   - `extent_min_x`、`extent_min_y`、`extent_max_x`、`extent_max_y`
   - `image_category`、`product_level`、`status`、`message`
3. 扫描状态建议结构：
   - `status`、`progress`、`scanned`、`identified`、`skipped`

## 8. 可扩展方向

- 影像预览抽屉（多波段 quick-look）
- 批量操作（批量标注、批量导出）
- 多任务队列（并行扫描管理）
