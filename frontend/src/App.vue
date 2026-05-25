<template>
  <div class="page-shell">
    <TopNav :theme="currentTheme" @toggle-theme="toggleTheme" @open-help="openHelp" />

    <main class="layout-grid fade-in" v-loading="busy && scanStatus.status === 'running'" element-loading-text="正在同步扫描状态...">
      <div class="left-col">
        <ScanControlCard
          :status="scanStatus.status"
          :busy="busy"
          :scan-root="scanForm.scanRoot"
          :exclude-dirs="scanForm.excludeDirs"
          @start="handleStart"
          @pause="handlePause"
          @stop="handleStop"
          @reset="handleReset"
        />
        <ProgressCard :progress="scanStatus.progress" :progress-stats="progressStats" />
        <AlertCard :alerts="alerts" />
      </div>

      <div class="right-col" v-loading="busy" element-loading-text="正在加载图表...">
        <StatsChartsCard :type-distribution="typeDistribution" :level-distribution="levelDistribution" />
      </div>
    </main>

    <section class="ledger-wrap fade-in" v-loading="busy" element-loading-text="正在更新台账...">
      <LedgerTableCard :rows="tableRows" @export="handleExportCsv" />
    </section>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import TopNav from "./components/TopNav.vue";
import ScanControlCard from "./components/ScanControlCard.vue";
import ProgressCard from "./components/ProgressCard.vue";
import StatsChartsCard from "./components/StatsChartsCard.vue";
import LedgerTableCard from "./components/LedgerTableCard.vue";
import AlertCard from "./components/AlertCard.vue";
import { useTheme } from "./composables/useTheme";
import {
  exportCsv,
  fetchAlerts,
  fetchLedger,
  fetchScanStatus,
  fetchStats,
  pauseScan,
  startScan,
  stopScan
} from "./api/rsScanApi";

const { currentTheme, toggleTheme } = useTheme();

const busy = ref(false);
const timer = ref(null);

const scanForm = reactive({
  scanRoot: "F:/RemoteSensingData",
  excludeDirs: "temp,backup"
});

const scanStatus = reactive({
  status: "idle",
  progress: 0,
  scanned: 0,
  identified: 0,
  skipped: 0,
  total_files: 0,
  current_file: ""
});

const ledgerRows = ref([]);
const alerts = ref([]);

const progressStats = computed(() => ({
  scanned: scanStatus.scanned,
  identified: scanStatus.identified,
  skipped: scanStatus.skipped,
  total_files: scanStatus.total_files,
  current_file: scanStatus.current_file
}));

const tableRows = computed(() => {
  return ledgerRows.value.map((r) => ({
    ...r,
    production_stage: r.production_stage || deriveStageFromRecord(r),
    data_usage: r.data_usage || deriveUsageFromRecord(r),
  }));
});

function deriveStageFromRecord(r) {
  const cat = r.image_category || "";
  if (cat.includes("Training_Sample")) return "分割样本/训练数据";
  if (cat.includes("Classification")) return "分类结果";
  if (cat.includes("Mask")) return "掩膜产品";
  if (cat.includes("Fusion")) return "融合影像";
  if (cat.includes("Mosaic")) return "拼接影像";
  if (cat.includes("MultiTemporal")) return "多时相合成";
  if (cat.includes("Resample")) return "重采样产品";
  if (cat.includes("Crop")) return "裁剪产品";
  if (cat.includes("Index")) return "指数产品";
  if (cat.includes("Raw") || cat.includes("Sentinel") || cat.includes("Landsat") || cat.includes("MODIS") || cat.includes("Gaofen")) return "原始影像";
  if (cat.includes("DEM")) return "DEM/高程";
  if (cat.includes("SAR")) return "SAR产品";
  if (cat.includes("Hyperspectral")) return "高光谱原始数据";
  return cat === "Unknown" ? "未识别" : cat;
}

function deriveUsageFromRecord(r) {
  const cat = r.image_category || "";
  if (cat.includes("Training_Sample")) return "深度学习训练";
  if (cat.includes("Classification")) return "土地覆盖分析";
  if (cat.includes("Index")) return "植被/指数监测";
  if (cat.includes("Mask")) return "质量控制";
  if (cat.includes("DEM")) return "地形分析";
  if (cat.includes("Fusion") || cat.includes("Mosaic")) return "高分辨率制图";
  if (cat.includes("MultiTemporal")) return "时间序列分析";
  if (cat.includes("SAR")) return "雷达遥感分析";
  return "通用遥感分析";
}

const typeDistribution = computed(() => {
  // 动态聚合 - 适配新分类引擎产出的任意类别
  const dist = {};
  ledgerRows.value.forEach((row) => {
    const cat = row.image_category || "Unknown";
    dist[cat] = (dist[cat] || 0) + 1;
  });
  return dist;
});

const levelDistribution = computed(() => {
  const dist = {};
  ledgerRows.value.forEach((row) => {
    const lvl = row.product_level || "Unknown";
    dist[lvl] = (dist[lvl] || 0) + 1;
  });
  return dist;
});

// mapFeatures removed — 地图可视化区已移除

async function refreshAll() {
  try {
    const [statusRes, ledgerRes, statsRes, alertsRes] = await Promise.all([
      fetchScanStatus(),
      fetchLedger({ page: 1, page_size: 5000 }),
      fetchStats(),
      fetchAlerts()
    ]);

    Object.assign(scanStatus, {
      status: statusRes.data.status,
      progress: statusRes.data.progress,
      scanned: statusRes.data.scanned,
      identified: statusRes.data.identified,
      skipped: statusRes.data.skipped,
      total_files: statusRes.data.total_files || 0,
      current_file: statusRes.data.current_file || ""
    });

    ledgerRows.value = ledgerRes.data.items || [];
    alerts.value = alertsRes.data.items || [];
  } catch (error) {
    // 后端不可用时保持空数据
  }
}

function startPolling() {
  if (timer.value) return;
  timer.value = window.setInterval(refreshAll, 3000);
}

function stopPolling() {
  if (!timer.value) return;
  window.clearInterval(timer.value);
  timer.value = null;
}

// 扫描完成弹窗
let prevStatus = "idle";
watch(
  () => scanStatus.status,
  (newStatus) => {
    if (prevStatus === "running" && newStatus === "completed") {
      stopPolling();
      ElMessageBox.alert(
        `扫描任务已完成\n\n已扫描文件数：${scanStatus.scanned}\n有效影像数：${scanStatus.identified}\n跳过文件数：${scanStatus.skipped}`,
        "扫描完成",
        {
          confirmButtonText: "确定",
          type: "success",
          center: true,
        }
      );
    } else if (newStatus === "error") {
      ElMessage.error("扫描过程出现异常，请查看异常提示区");
    }
    prevStatus = newStatus;
  }
);

async function handleStart(form) {
  busy.value = true;
  scanForm.scanRoot = form.scanRoot;
  scanForm.excludeDirs = form.excludeDirs;

  try {
    await startScan({
      scan_root: form.scanRoot,
      exclude_dirs: form.excludeDirs
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean)
    });
    scanStatus.status = "running";
    startPolling();
    ElMessage.success("扫描任务已启动");
  } catch {
    ElMessage.warning("未连接后端，当前为前端演示模式");
    scanStatus.status = "running";
    startPolling();
  } finally {
    busy.value = false;
  }
}

async function handlePause() {
  busy.value = true;
  try {
    await pauseScan();
    scanStatus.status = "paused";
    ElMessage.success("扫描已暂停");
  } catch {
    scanStatus.status = "paused";
    ElMessage.warning("后端不可用，已切换本地演示状态");
  } finally {
    busy.value = false;
  }
}

async function handleStop() {
  busy.value = true;
  try {
    await stopScan();
    scanStatus.status = "completed";
    stopPolling();
    ElMessage.success("扫描已终止");
  } catch {
    scanStatus.status = "completed";
    stopPolling();
    ElMessage.warning("后端不可用，已切换本地演示状态");
  } finally {
    busy.value = false;
  }
}

async function handleReset() {
  busy.value = true;
  try {
    // 先终止后端扫描
    await stopScan();
  } catch {
    // 忽略后端不可用
  }
  stopPolling();
  // 清空所有状态
  Object.assign(scanStatus, {
    status: "idle",
    progress: 0,
    scanned: 0,
    identified: 0,
    skipped: 0,
    total_files: 0,
    current_file: ""
  });
  ledgerRows.value = [];
  alerts.value = [];
  busy.value = false;
  ElMessage.success("已重置");
}

function handleExportCsv() {
  try {
    exportCsv();
  } catch {
    ElMessage.warning("后端导出接口不可用");
  }
}

function openHelp() {
  window.open("https://example.com/rsscan-help", "_blank");
}

onMounted(() => {
  refreshAll();
});

onBeforeUnmount(() => {
  stopPolling();
});
</script>

<style scoped>
.layout-grid {
  margin-top: 14px;
  display: grid;
  grid-template-columns: minmax(340px, 460px) minmax(680px, 1fr);
  gap: 14px;
}

.left-col,
.right-col {
  display: grid;
  gap: 14px;
  align-content: start;
}

.ledger-wrap {
  margin-top: 14px;
}

@media (max-width: 1400px) {
  .layout-grid {
    grid-template-columns: 1fr;
  }
}
</style>
