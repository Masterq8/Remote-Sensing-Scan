<template>
  <section class="card-panel block">
    <div class="heading">
      <h2 class="section-title">异常提示区</h2>
      <span class="subtle-text">损坏文件或异常文件记录</span>
    </div>

    <el-empty v-if="!alerts.length" description="当前无异常文件" :image-size="80" />

    <div v-else class="alert-list">
      <div v-for="(item, idx) in alerts" :key="`${item.file_path}-${idx}`" class="warn-card">
        <el-icon><Warning /></el-icon>
        <div>
          <strong>{{ item.file_name }}</strong>
          <p>{{ item.message }}</p>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
defineProps({
  alerts: {
    type: Array,
    default: () => []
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
  margin-bottom: 10px;
}

.alert-list {
  display: grid;
  gap: 10px;
  max-height: 220px;
  overflow: auto;
}

.warn-card {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px;
  border-radius: 8px;
  border: 1px solid #f1d4ad;
  background: var(--warning-bg);
  color: var(--warning-text);
}

.warn-card p {
  margin: 4px 0 0;
  font-size: 13px;
  line-height: 1.4;
}
</style>
