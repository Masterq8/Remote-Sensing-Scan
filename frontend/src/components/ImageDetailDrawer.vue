<template>
  <el-drawer
    v-model="visible"
    :title="'遥感影像详情'"
    direction="rtl"
    size="680px"
    :destroy-on-close="true"
  >
    <template v-if="detail">
      <!-- 缩略图 -->
      <div class="thumb-section" v-if="detail.thumb_url">
        <img :src="detail.thumb_url" class="thumb-img" alt="预览" />
      </div>

      <!-- 基础信息 -->
      <div class="section">
        <div class="section-title">基础信息</div>
        <div class="info-grid">
          <div class="info-item"><span class="label">文件名</span><span class="value mono">{{ detail.file_name }}</span></div>
          <div class="info-item"><span class="label">路径</span><span class="value mono small">{{ detail.file_path }}</span></div>
          <div class="info-item"><span class="label">大小</span><span class="value">{{ formatSize(detail.file_size_mb) }}</span></div>
          <div class="info-item"><span class="label">格式</span><span class="value">{{ detail.driver_name || '未知' }}</span></div>
          <div class="info-item"><span class="label">创建时间</span><span class="value">{{ detail.created_time }}</span></div>
        </div>
      </div>

      <!-- Raster信息 -->
      <div class="section">
        <div class="section-title">Raster 信息</div>
        <div class="info-grid">
          <div class="info-item"><span class="label">行列数</span><span class="value">{{ detail.width }} × {{ detail.height }}</span></div>
          <div class="info-item"><span class="label">波段数</span><span class="value">{{ detail.band_count }}</span></div>
          <div class="info-item"><span class="label">数据类型</span><span class="value mono">{{ detail.data_type || '—' }}</span></div>
          <div class="info-item"><span class="label">NoData</span><span class="value mono">{{ detail.nodata_value ?? '—' }}</span></div>
          <div class="info-item"><span class="label">压缩方式</span><span class="value">{{ detail.compression || '无' }}</span></div>
          <div class="info-item"><span class="label">金字塔</span><span class="value">{{ detail.has_overviews ? '有 (' + (detail.overview_factors || []).join(', ') + ')' : '无' }}</span></div>
          <div class="info-item"><span class="label">分块</span><span class="value">{{ detail.tiled ? '是 (Block: ' + (detail.block_size || []).join('×') + ')' : '否' }}</span></div>
        </div>
      </div>

      <!-- 空间信息 -->
      <div class="section">
        <div class="section-title">空间信息</div>
        <div class="info-grid">
          <div class="info-item"><span class="label">投影</span><span class="value mono small">{{ detail.projection_name || '—' }}</span></div>
          <div class="info-item"><span class="label">EPSG</span><span class="value mono">{{ detail.epsg || '—' }}</span></div>
          <div class="info-item"><span class="label">范围 (WGS84)</span><span class="value mono small">{{ formatExtent(detail.extent_wgs84) }}</span></div>
          <div class="info-item"><span class="label">中心经纬度</span><span class="value mono">{{ formatCenter(detail.extent_wgs84) }}</span></div>
          <div class="info-item"><span class="label">分辨率 (原始)</span><span class="value mono">{{ detail.resolution_x }} × {{ detail.resolution_y }}</span></div>
          <div class="info-item"><span class="label">分辨率 (米)</span><span class="value mono">{{ detail.pixel_size_m ? detail.pixel_size_m + ' m' : '—' }}</span></div>
        </div>
      </div>

      <!-- 遥感产品信息 -->
      <div class="section">
        <div class="section-title">遥感产品信息</div>
        <div class="info-grid">
          <div class="info-item"><span class="label">生产阶段</span>
            <el-tag :type="stageTag(detail.production_stage)" size="small">{{ detail.production_stage || '未识别' }}</el-tag>
          </div>
          <div class="info-item"><span class="label">数据用途</span><span class="value">{{ detail.data_usage || '—' }}</span></div>
          <div class="info-item"><span class="label">卫星</span><span class="value">{{ detail.satellite || '—' }}</span></div>
          <div class="info-item"><span class="label">传感器</span><span class="value">{{ detail.sensor || '—' }}</span></div>
          <div class="info-item"><span class="label">产品级别</span><span class="value mono">{{ detail.data_product_level || '—' }}</span></div>
          <div class="info-item"><span class="label">处理痕迹</span><span class="value">{{ formatTraces(detail.processing_traces) }}</span></div>
          <div class="info-item"><span class="label">是否原始产品</span><span class="value">{{ detail.is_raw ? '是' : '否' }}</span></div>
          <div class="info-item"><span class="label">是否融合</span><span class="value">{{ detail.is_fusion ? '是' : '否' }}</span></div>
          <div class="info-item"><span class="label">是否重采样</span><span class="value">{{ detail.is_resampled ? '是' : '否' }}</span></div>
          <div class="info-item"><span class="label">是否分类结果</span><span class="value">{{ detail.is_classification ? '是' : '否' }}</span></div>
          <div class="info-item"><span class="label">是否训练样本</span><span class="value">{{ detail.is_training_sample ? '是' : '否' }}</span></div>
        </div>
      </div>

      <!-- 统计信息 -->
      <div class="section" v-if="detail.band_stats && detail.band_stats.length">
        <div class="section-title">统计信息</div>
        <el-table :data="detail.band_stats" size="small" border stripe max-height="260">
          <el-table-column prop="index" label="波段" width="60" />
          <el-table-column prop="data_type" label="类型" width="90" />
          <el-table-column prop="min" label="Min" width="90">
            <template #default="{ row }">{{ row.min != null ? row.min.toFixed(4) : '—' }}</template>
          </el-table-column>
          <el-table-column prop="max" label="Max" width="90">
            <template #default="{ row }">{{ row.max != null ? row.max.toFixed(4) : '—' }}</template>
          </el-table-column>
          <el-table-column prop="mean" label="Mean" width="90">
            <template #default="{ row }">{{ row.mean != null ? row.mean.toFixed(4) : '—' }}</template>
          </el-table-column>
          <el-table-column prop="std" label="Std" width="90">
            <template #default="{ row }">{{ row.std != null ? row.std.toFixed(4) : '—' }}</template>
          </el-table-column>
          <el-table-column prop="nodata" label="NoData" width="80">
            <template #default="{ row }">{{ row.nodata ?? '—' }}</template>
          </el-table-column>
        </el-table>
      </div>

      <!-- GDAL Metadata -->
      <div class="section" v-if="detail.metadata_domains && Object.keys(detail.metadata_domains).length">
        <div class="section-title">GDAL Metadata</div>
        <el-collapse>
          <el-collapse-item
            v-for="(md, domain) in detail.metadata_domains"
            :key="domain"
            :title="domain || '默认域'"
            :name="domain"
          >
            <div class="meta-grid">
              <div v-for="(v, k) in md" :key="k" class="meta-row">
                <span class="meta-key mono">{{ k }}</span>
                <span class="meta-val mono">{{ v }}</span>
              </div>
            </div>
          </el-collapse-item>
        </el-collapse>
      </div>

      <!-- 子数据集 (HDF/netCDF) -->
      <div class="section" v-if="detail.subdatasets && detail.subdatasets.length">
        <div class="section-title">子数据集 ({{ detail.subdatasets.length }})</div>
        <el-table :data="detail.subdatasets" size="small" border stripe max-height="260">
          <el-table-column prop="var_name" label="变量名" min-width="140" />
          <el-table-column prop="shape_hint" label="维度" width="120">
            <template #default="{ row }">{{ row.shape_hint ? row.shape_hint.join('×') : '—' }}</template>
          </el-table-column>
          <el-table-column prop="description" label="描述" min-width="200" show-overflow-tooltip />
          <el-table-column prop="open_ok" label="可读" width="60">
            <template #default="{ row }">{{ row.open_ok ? '✓' : '✗' }}</template>
          </el-table-column>
        </el-table>
      </div>

      <!-- 推理详情 (折叠, 低优先级) -->
      <div class="section" v-if="detail.confidence != null">
        <div class="section-title">分类推理 (参考)</div>
        <div class="info-grid">
          <div class="info-item"><span class="label">分类结果</span><el-tag size="small">{{ detail.category }}</el-tag></div>
          <div class="info-item"><span class="label">置信度</span><span class="value mono">{{ ((detail.confidence || 0) * 100).toFixed(1) }}%</span></div>
        </div>
        <el-collapse style="margin-top: 8px">
          <el-collapse-item title="推理详情" name="reasoning">
            <div v-for="(r, i) in (detail.reasons || [])" :key="i" class="reason-row">
              <el-tag size="small" effect="plain">{{ r.rule_id }}</el-tag>
              <span class="reason-text">{{ r.reason }}</span>
              <span class="reason-weight">w={{ r.weight }}</span>
            </div>
          </el-collapse-item>
        </el-collapse>
      </div>
    </template>

    <el-empty v-else description="暂无影像详情" />
  </el-drawer>
</template>

<script setup>
import { computed } from "vue";

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  detail: { type: Object, default: null }
});
const emit = defineEmits(["update:modelValue"]);

const visible = computed({
  get: () => props.modelValue,
  set: (v) => emit("update:modelValue", v)
});

function formatSize(mb) {
  if (!mb && mb !== 0) return '—';
  if (mb >= 1024) return (mb / 1024).toFixed(2) + ' GB';
  return mb.toFixed(2) + ' MB';
}

function formatExtent(ext) {
  if (!ext || ext.length < 4) return '—';
  return `${ext[0].toFixed(6)}, ${ext[1].toFixed(6)}, ${ext[2].toFixed(6)}, ${ext[3].toFixed(6)}`;
}

function formatCenter(ext) {
  if (!ext || ext.length < 4) return '—';
  const cx = (ext[0] + ext[2]) / 2;
  const cy = (ext[1] + ext[3]) / 2;
  return `${cy.toFixed(6)}, ${cx.toFixed(6)}`;
}

function formatTraces(traces) {
  if (!traces || !traces.length) return '—';
  return traces.join(', ');
}

function stageTag(stage) {
  if (!stage) return 'info';
  const s = stage.toLowerCase();
  if (s.includes('raw') || s.includes('原始')) return '';
  if (s.includes('fusion') || s.includes('融合')) return 'success';
  if (s.includes('mosaic') || s.includes('拼接')) return 'success';
  if (s.includes('classification') || s.includes('分类')) return 'warning';
  if (s.includes('training') || s.includes('训练') || s.includes('样本')) return 'danger';
  if (s.includes('index') || s.includes('指数')) return 'primary';
  if (s.includes('mask') || s.includes('掩膜')) return 'info';
  if (s.includes('crop') || s.includes('裁剪')) return '';
  if (s.includes('resample') || s.includes('重采样')) return 'warning';
  return 'info';
}
</script>

<style scoped>
.section {
  padding: 14px 18px;
  border-bottom: 1px solid var(--el-border-color-lighter, #ebeef5);
}
.section:last-child {
  border-bottom: none;
}
.section-title {
  font-weight: 600;
  font-size: 14px;
  color: var(--el-text-color-primary);
  margin-bottom: 10px;
  padding-left: 4px;
  border-left: 3px solid var(--el-color-primary);
}
.thumb-section {
  padding: 12px 18px;
  text-align: center;
  background: var(--el-fill-color-light);
}
.thumb-img {
  max-width: 100%;
  max-height: 260px;
  border-radius: 6px;
  border: 1px solid var(--el-border-color-lighter);
}
.info-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px 20px;
}
.info-item {
  display: flex;
  gap: 8px;
  align-items: baseline;
  font-size: 13px;
}
.info-item .label {
  color: var(--el-text-color-secondary);
  min-width: 80px;
  flex-shrink: 0;
  font-size: 12px;
}
.info-item .value {
  color: var(--el-text-color-primary);
  word-break: break-all;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
.small {
  font-size: 11px;
}
.meta-grid {
  display: flex;
  flex-direction: column;
  gap: 4px;
  max-height: 300px;
  overflow-y: auto;
}
.meta-row {
  display: flex;
  gap: 8px;
  font-size: 11px;
  padding: 2px 0;
  border-bottom: 1px dashed var(--el-border-color-extra-light);
}
.meta-key {
  color: var(--el-color-primary);
  min-width: 180px;
  flex-shrink: 0;
  word-break: break-all;
}
.meta-val {
  color: var(--el-text-color-regular);
  word-break: break-all;
}
.reason-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 0;
  font-size: 12px;
}
.reason-text {
  flex: 1;
  color: var(--el-text-color-regular);
}
.reason-weight {
  color: var(--el-text-color-secondary);
  font-family: ui-monospace, monospace;
  font-size: 11px;
}
</style>
