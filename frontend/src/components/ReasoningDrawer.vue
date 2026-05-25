<template>
  <el-drawer
    v-model="visible"
    :title="title"
    direction="rtl"
    size="560px"
    :destroy-on-close="true"
  >
    <template v-if="detail">
      <div class="block">
        <div class="row">
          <span class="label">文件:</span>
          <span class="value mono">{{ detail.file_name }}</span>
        </div>
        <div class="row">
          <span class="label">分类结果:</span>
          <el-tag :type="categoryTagType" size="large">{{ detail.category }}</el-tag>
          <span class="confidence" :class="confidenceClass">
            置信度 {{ (detail.confidence * 100).toFixed(1) }}%
          </span>
          <el-tag v-if="detail.ambiguous" type="warning" effect="plain" size="small">歧义</el-tag>
        </div>
      </div>

      <div class="block" v-if="detail.runner_ups && detail.runner_ups.length">
        <div class="block-title">候选类别 (Top-N)</div>
        <div class="runners">
          <el-tag
            v-for="(r, i) in detail.runner_ups"
            :key="i"
            type="info"
            effect="plain"
            class="runner"
          >
            {{ r[0] }} <span class="score">{{ r[1].toFixed(2) }}</span>
          </el-tag>
        </div>
      </div>

      <div class="block">
        <div class="block-title">推理依据 ({{ detail.reasons.length }} 条规则命中)</div>
        <el-collapse>
          <el-collapse-item
            v-for="(reason, idx) in sortedReasons"
            :key="idx"
            :name="idx"
          >
            <template #title>
              <div class="reason-head">
                <el-tag size="small" effect="plain">{{ reason.rule_id }}</el-tag>
                <span class="weight">w={{ reason.weight }}</span>
                <span class="reason-text">{{ reason.reason }}</span>
              </div>
            </template>
            <div class="reason-body">
              <div class="kv">
                <span class="kv-key">votes:</span>
                <span class="mono">{{ JSON.stringify(reason.votes) }}</span>
              </div>
              <div class="kv" v-if="reason.evidence">
                <span class="kv-key">evidence:</span>
                <pre class="mono">{{ JSON.stringify(reason.evidence, null, 2) }}</pre>
              </div>
            </div>
          </el-collapse-item>
        </el-collapse>
      </div>

      <div class="block" v-if="detail.warnings && detail.warnings.length">
        <div class="block-title">异常与告警</div>
        <ul class="warnings">
          <li v-for="(w, i) in detail.warnings" :key="i" class="mono">{{ w }}</li>
        </ul>
      </div>

      <div class="block" v-if="hasScores">
        <div class="block-title">类别得分</div>
        <div class="score-grid">
          <div v-for="(s, k) in detail.scores" :key="k" class="score-row">
            <span class="score-cat">{{ k }}</span>
            <el-progress
              :percentage="Math.min(100, (s / maxScore) * 100)"
              :stroke-width="8"
              :show-text="false"
            />
            <span class="score-val">{{ s.toFixed(2) }}</span>
          </div>
        </div>
      </div>
    </template>

    <el-empty v-else description="暂无推理详情" />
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

const title = computed(() => "智能判读详情");

const categoryTagType = computed(() => {
  const cat = props.detail?.category || "";
  if (cat === "Unknown") return "info";
  if (cat.includes("SAR")) return "danger";
  if (cat.includes("Hyperspectral")) return "warning";
  if (cat.includes("DEM") || cat.includes("Thermal")) return "success";
  return "primary";
});

const confidenceClass = computed(() => {
  const c = props.detail?.confidence ?? 0;
  if (c >= 0.6) return "high";
  if (c >= 0.35) return "mid";
  return "low";
});

const sortedReasons = computed(() => {
  const arr = props.detail?.reasons || [];
  return [...arr].sort((a, b) => (b.weight || 0) - (a.weight || 0));
});

const hasScores = computed(() => {
  const s = props.detail?.scores;
  return s && Object.keys(s).length > 0;
});

const maxScore = computed(() => {
  const s = props.detail?.scores || {};
  const vals = Object.values(s);
  return vals.length ? Math.max(...vals) : 1;
});
</script>

<style scoped>
.block {
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter, #ebeef5);
}
.block-title {
  font-weight: 600;
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--el-text-color-primary);
}
.row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 6px;
  flex-wrap: wrap;
}
.label {
  color: var(--el-text-color-secondary);
  font-size: 12px;
  min-width: 70px;
}
.value {
  color: var(--el-text-color-primary);
  font-size: 13px;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  word-break: break-all;
}
.confidence {
  font-weight: 600;
  font-size: 13px;
}
.confidence.high { color: #67c23a; }
.confidence.mid  { color: #e6a23c; }
.confidence.low  { color: #f56c6c; }
.runners {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.runner .score {
  margin-left: 6px;
  opacity: 0.7;
  font-family: ui-monospace, monospace;
}
.reason-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1;
}
.weight {
  color: var(--el-text-color-secondary);
  font-family: ui-monospace, monospace;
  font-size: 12px;
}
.reason-text {
  color: var(--el-text-color-regular);
  font-size: 12px;
  flex: 1;
}
.reason-body {
  background: var(--el-fill-color-light);
  padding: 8px 12px;
  border-radius: 4px;
}
.kv {
  margin: 4px 0;
  font-size: 12px;
}
.kv-key {
  color: var(--el-text-color-secondary);
  margin-right: 6px;
}
.kv pre {
  margin: 4px 0 0 0;
  white-space: pre-wrap;
}
.warnings {
  margin: 0;
  padding-left: 20px;
  color: #e6a23c;
}
.warnings li {
  margin: 3px 0;
  font-size: 12px;
}
.score-grid {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.score-row {
  display: grid;
  grid-template-columns: 160px 1fr 50px;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}
.score-cat {
  font-family: ui-monospace, monospace;
  color: var(--el-text-color-regular);
  word-break: break-all;
}
.score-val {
  text-align: right;
  color: var(--el-text-color-secondary);
  font-family: ui-monospace, monospace;
}
</style>
