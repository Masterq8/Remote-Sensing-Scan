<template>
  <section class="card-panel block">
    <div class="head-tools">
      <h2 class="section-title">影像台账</h2>
      <div class="tool-row">
        <el-input v-model="keyword" placeholder="搜索文件名称/路径" clearable class="search-input" />
        <el-select v-model="typeFilter" clearable placeholder="生产阶段" class="select-input">
          <el-option v-for="opt in stageOptions" :key="opt" :label="opt" :value="opt" />
        </el-select>
        <el-button type="primary" plain @click="$emit('export')">导出CSV</el-button>
      </div>
    </div>

    <el-table :data="pagedData" stripe border height="430" @sort-change="onSortChange">
      <el-table-column prop="file_name" label="文件名称" min-width="200" sortable="custom" show-overflow-tooltip />
      <el-table-column prop="driver_name" label="格式" width="85" />
      <el-table-column prop="file_size_mb" label="大小" width="85" sortable="custom">
        <template #default="{ row }">{{ formatSize(row.file_size_mb) }}</template>
      </el-table-column>
      <el-table-column prop="band_count" label="波段" width="65" sortable="custom" />
      <el-table-column label="分辨率(米)" width="105">
        <template #default="{ row }">
          <span class="mono small">{{ formatResolution(row) }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="width" label="尺寸" width="105">
        <template #default="{ row }">{{ row.width }}×{{ row.height }}</template>
      </el-table-column>
      <el-table-column label="物理属性" width="105">
        <template #default="{ row }">
          <el-tag
            :type="physicalTagType(row.physical_type || derivePhysicalType(row))"
            size="small"
            effect="plain"
          >
            {{ row.physical_type || derivePhysicalType(row) || '—' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="业务属性" min-width="140">
        <template #default="{ row }">
          <el-tag
            :type="stageTagType(row.production_stage || deriveStage(row))"
            :color="stageCustomColor(row.production_stage || deriveStage(row))"
            :effect="stageTagEffect(row.production_stage || deriveStage(row))"
            size="small"
          >
            {{ row.production_stage || deriveStage(row) || '未识别' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="data_usage" label="用途" width="110" show-overflow-tooltip>
        <template #default="{ row }">
          <span class="usage-text">{{ row.data_usage || deriveUsage(row) || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" width="70" fixed="right">
        <template #default="{ row }">
          <el-button text type="primary" size="small" @click="openDetail(row)">详情</el-button>
        </template>
      </el-table-column>
    </el-table>

    <div class="pager-wrap">
      <el-pagination
        v-model:current-page="currentPage"
        v-model:page-size="pageSize"
        layout="total, prev, pager, next, sizes"
        :total="filteredData.length"
        :page-sizes="[10, 20, 50]"
      />
    </div>

    <ImageDetailDrawer v-model="drawerVisible" :detail="detailData" />
  </section>
</template>

<script setup>
import { computed, ref } from "vue";
import { ElMessage } from "element-plus";
import ImageDetailDrawer from "./ImageDetailDrawer.vue";
import { fetchReasoning } from "../api/rsScanApi";

const props = defineProps({
  rows: { type: Array, default: () => [] }
});
defineEmits(["export"]);

const keyword = ref("");
const typeFilter = ref("");
const sortState = ref({ prop: "", order: "" });
const currentPage = ref(1);
const pageSize = ref(10);

const drawerVisible = ref(false);
const detailData = ref(null);

const stageOptions = computed(() => {
  const set = new Set();
  props.rows.forEach((r) => {
    const stage = r.production_stage || deriveStage(r);
    if (stage) set.add(stage);
  });
  return Array.from(set).sort();
});

function deriveStage(row) {
  // 优先用后端返回的 production_stage, 但排除旧版残余值
  const ps = row.production_stage || '';
  if (ps && ps !== '原始遥感影像' && ps !== '未识别' && ps !== 'Unknown') {
    return ps;
  }
  const cat = row.image_category || "";
  if (cat.includes("Training_Sample")) return "训练样本切片";
  if (cat.includes("Classification")) return "分类结果";
  if (cat.includes("Mask")) return "掩膜产品";
  if (cat.includes("Fusion")) return "融合影像";
  if (cat.includes("Mosaic")) return "拼接影像";
  if (cat.includes("MultiTemporal")) return "多时相合成";
  if (cat.includes("Resample")) return "重采样产品";
  if (cat.includes("Crop")) return "裁剪产品";
  if (cat.includes("Index")) return "指数产品";
  if (cat.includes("Raw") || cat.includes("Sentinel") || cat.includes("Landsat") || cat.includes("MODIS")) return "原始影像";
  if (cat.includes("DEM")) return "DEM/高程";
  if (cat.includes("SAR")) return "SAR产品";
  if (cat.includes("Hyperspectral")) return "高光谱原始数据";
  return cat === "Unknown" ? "未识别" : (ps || cat || "未识别");
}

function deriveUsage(row) {
  const cat = row.image_category || "";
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

function derivePhysicalType(row) {
  const cat = row.image_category || "";
  const pt = row.physical_type || "";
  if (pt) return pt;
  if (cat.includes("Multispectral")) return "多光谱";
  if (cat.includes("Hyperspectral")) return "高光谱";
  if (cat.includes("SAR")) return "SAR";
  if (cat.includes("DEM")) return "DEM";
  if (cat.includes("Index")) return "指数";
  if (cat.includes("Thermal")) return "热红外";
  const bc = row.band_count || 0;
  if (bc >= 60) return "高光谱";
  if (bc >= 4) return "多光谱";
  if (bc === 3) return "RGB";
  if (bc === 2) return "双波段";
  if (bc === 1) return "单波段";
  return "";
}

function physicalTagType(pt) {
  if (!pt) return 'info';
  if (pt.includes('多光谱')) return 'primary';
  if (pt.includes('高光谱')) return 'warning';
  if (pt.includes('SAR')) return 'danger';
  if (pt.includes('DEM')) return 'success';
  if (pt.includes('指数')) return '';
  if (pt.includes('热红外')) return 'danger';
  if (pt.includes('RGB')) return 'primary';
  return 'info';
}

const filteredData = computed(() => {
  const key = keyword.value.trim().toLowerCase();
  const type = typeFilter.value;

  let data = props.rows.filter((item) => {
    const textHit = !key
      || (item.file_name || "").toLowerCase().includes(key)
      || (item.file_path || "").toLowerCase().includes(key);
    const stage = item.production_stage || deriveStage(item);
    const typeHit = !type || stage === type;
    return textHit && typeHit;
  });

  if (sortState.value.prop && sortState.value.order) {
    const { prop, order } = sortState.value;
    const factor = order === "ascending" ? 1 : -1;
    data = [...data].sort((a, b) => {
      const av = a[prop];
      const bv = b[prop];
      if (av === bv) return 0;
      return av > bv ? factor : -factor;
    });
  }

  return data;
});

const pagedData = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value;
  return filteredData.value.slice(start, start + pageSize.value);
});

function onSortChange({ prop, order }) {
  sortState.value = { prop, order };
}

function formatSize(mb) {
  if (!mb && mb !== 0) return '—';
  if (mb >= 1024) return (mb / 1024).toFixed(1) + ' GB';
  if (mb < 0.01) return '<0.01 MB';
  return mb.toFixed(2) + ' MB';
}

function formatResolution(row) {
  const px = row.pixel_size_m != null ? row.pixel_size_m : row.resolution_x;
  if (px == null || px === 0) return '—';
  if (px < 1) return px.toFixed(2) + ' m';
  if (px < 1000) return px.toFixed(1) + ' m';
  return (px / 1000).toFixed(1) + ' km';
}

function stageTagType(stage) {
  if (!stage) return 'info';
  const s = stage.toLowerCase();
  if (s.includes('原始')) return 'primary';
  if (s.includes('融合') || s.includes('拼接')) return 'success';
  if (s.includes('分类')) return 'warning';
  if (s.includes('训练') || s.includes('样本')) return 'success';
  if (s.includes('指数')) return '';
  if (s.includes('掩膜')) return 'info';
  if (s.includes('sar')) return 'danger';
  if (s.includes('dem')) return '';
  if (s.includes('高光谱')) return 'warning';
  if (s.includes('重采样')) return 'info';
  if (s.includes('裁剪')) return '';
  return 'info';
}

function stageCustomColor(stage) {
  if (!stage) return null;
  const s = stage.toLowerCase();
  if (s.includes('原始')) return null;           // use default primary
  if (s.includes('融合') || s.includes('拼接')) return null;  // default success
  if (s.includes('分类')) return null;           // default warning
  if (s.includes('训练') || s.includes('样本')) return '#52c41a'; // 绿色
  if (s.includes('指数')) return '#722ed1';       // 紫色
  if (s.includes('掩膜')) return null;           // default info
  if (s.includes('sar')) return '#eb2f96';       // 品红
  if (s.includes('dem')) return '#13c2c2';       // 青色
  if (s.includes('高光谱')) return '#fa8c16';     // 橙色
  if (s.includes('重采样')) return '#2f54eb';     // 靛蓝
  if (s.includes('裁剪')) return '#faad14';       // 金色
  return null;
}

function stageTagEffect(stage) {
  if (!stage) return 'light';
  const s = stage.toLowerCase();
  if (s.includes('训练') || s.includes('样本')) return 'dark';
  if (s.includes('sar')) return 'dark';
  if (s.includes('指数')) return 'dark';
  if (s.includes('dem')) return 'dark';
  if (s.includes('高光谱')) return 'dark';
  return 'light';
}

async function openDetail(row) {
  try {
    const { data } = await fetchReasoning(row.file_path);
    detailData.value = {
      ...data,
      // 从行数据补充可能缺失的字段
      file_name: data.file_name || row.file_name,
      file_path: data.file_path || row.file_path,
      file_size_mb: data.file_size_mb || row.file_size_mb,
      driver_name: data.driver_name || row.driver_name,
      width: data.width || row.width,
      height: data.height || row.height,
      band_count: data.band_count || row.band_count,
      created_time: data.created_time || row.created_time,
      resolution_x: data.resolution_x || row.resolution_x,
      resolution_y: data.resolution_y || row.resolution_y,
      production_stage: data.production_stage || deriveStage(row),
      data_usage: data.data_usage || deriveUsage(row),
    };
    drawerVisible.value = true;
  } catch {
    // 后端不可用，使用行数据展示基础信息
    detailData.value = {
      file_name: row.file_name,
      file_path: row.file_path,
      file_size_mb: row.file_size_mb,
      driver_name: row.driver_name,
      width: row.width,
      height: row.height,
      band_count: row.band_count,
      created_time: row.created_time,
      resolution_x: row.resolution_x,
      resolution_y: row.resolution_y,
      image_category: row.image_category,
      production_stage: deriveStage(row),
      data_usage: deriveUsage(row),
      confidence: row.confidence || 0,
      reasons: row.reasons || [],
      scores: row.scores || {},
      warnings: row.warnings || [],
    };
    drawerVisible.value = true;
    ElMessage.warning("后端不可用,展示本地缓存的影像信息");
  }
}
</script>

<style scoped>
.block {
  padding: 16px;
}
.head-tools {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
  gap: 12px;
  flex-wrap: wrap;
}
.tool-row {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
}
.search-input {
  width: 240px;
}
.select-input {
  width: 160px;
}
.pager-wrap {
  margin-top: 12px;
  display: flex;
  justify-content: flex-end;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.small {
  font-size: 11px;
}
.usage-text {
  font-size: 12px;
  color: var(--el-text-color-regular);
}
</style>
