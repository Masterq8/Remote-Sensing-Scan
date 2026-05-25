<template>
  <section class="card-panel block">
    <div class="heading">
      <h2 class="section-title">进度展示区</h2>
      <span class="progress-pct">{{ progress }}%</span>
    </div>

    <el-progress :percentage="progress" :stroke-width="14" :show-text="false" color="var(--color-primary)" />

    <div class="stats-grid">
      <div class="stat-box">
        <p>已处理 / 总文件</p>
        <h3>{{ progressStats.scanned }} / {{ progressStats.total_files || '—' }}</h3>
      </div>
      <div class="stat-box">
        <p>已识别影像数</p>
        <h3>{{ progressStats.identified }}</h3>
      </div>
      <div class="stat-box">
        <p>跳过文件数</p>
        <h3>{{ progressStats.skipped }}</h3>
      </div>
    </div>

    <div class="current-file" v-if="progressStats.current_file">
      <span class="cf-label">当前处理:</span>
      <el-tooltip :content="progressStats.current_file" placement="bottom" :show-after="400">
        <span class="cf-path mono">{{ progressStats.current_file }}</span>
      </el-tooltip>
    </div>
  </section>
</template>

<script setup>
defineProps({
  progress: {
    type: Number,
    default: 0
  },
  progressStats: {
    type: Object,
    default: () => ({ scanned: 0, identified: 0, skipped: 0, total_files: 0, current_file: '' })
  }
});
</script>

<style scoped>
.block {
  padding: 16px;
}

.heading {
  display: flex;
  justify-content: space-between;
  margin-bottom: 12px;
  align-items: center;
}

.progress-pct {
  font-weight: 700;
  font-size: 20px;
  color: var(--color-primary);
  font-family: ui-monospace, monospace;
}

.stats-grid {
  margin-top: 14px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.stat-box {
  background: var(--bg-elevated);
  border-radius: 12px;
  padding: 14px;
  box-shadow: 0 2px 12px rgba(28, 53, 92, 0.04);
  transition: box-shadow 0.2s;
}
.stat-box:hover {
  box-shadow: 0 4px 18px rgba(28, 53, 92, 0.07);
}

.stat-box p {
  margin: 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.stat-box h3 {
  margin: 8px 0 0;
  font-size: 22px;
  color: var(--text-title);
}

.current-file {
  margin-top: 12px;
  padding: 8px 12px;
  background: var(--bg-elevated);
  border-radius: 6px;
  font-size: 12px;
  display: flex;
  gap: 8px;
  align-items: center;
}

.cf-label {
  color: var(--text-secondary);
  flex-shrink: 0;
}

.cf-path {
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}
</style>
