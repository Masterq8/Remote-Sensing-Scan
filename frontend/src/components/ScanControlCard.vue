<template>
  <section class="card-panel block">
    <div class="heading">
      <h2 class="section-title">扫描控制区</h2>
      <el-tag :type="statusTagType" effect="plain">{{ statusText }}</el-tag>
    </div>

    <el-form label-width="98px" size="default" class="form-grid">
      <el-form-item label="扫描目录">
        <el-input v-model="localForm.scanRoot" placeholder="例如: F:/RemoteSensingData" clearable />
      </el-form-item>
      <el-form-item label="排除目录">
        <el-input
          v-model="localForm.excludeDirs"
          placeholder="多个目录用英文逗号分隔，如: temp,backup"
          clearable
        />
      </el-form-item>
    </el-form>

    <div class="btns">
      <el-button type="primary" :disabled="busy" @click="emitStart">开始扫描</el-button>
      <el-button :disabled="!canPause" @click="$emit('pause')">暂停扫描</el-button>
      <el-button type="danger" plain :disabled="!canStop" @click="$emit('stop')">终止扫描</el-button>
      <el-button type="warning" plain @click="$emit('reset')">重置</el-button>
    </div>

    <p class="subtle-text">当前扫描状态：{{ statusText }}</p>
  </section>
</template>

<script setup>
import { computed, reactive, watch } from "vue";

const props = defineProps({
  status: {
    type: String,
    default: "idle"
  },
  busy: {
    type: Boolean,
    default: false
  },
  scanRoot: {
    type: String,
    default: ""
  },
  excludeDirs: {
    type: String,
    default: ""
  }
});

const emit = defineEmits(["start", "pause", "stop", "reset"]);

const localForm = reactive({
  scanRoot: props.scanRoot,
  excludeDirs: props.excludeDirs
});

watch(
  () => [props.scanRoot, props.excludeDirs],
  ([scanRoot, excludeDirs]) => {
    localForm.scanRoot = scanRoot;
    localForm.excludeDirs = excludeDirs;
  }
);

const statusText = computed(() => {
  const map = {
    idle: "未开始",
    running: "扫描中",
    paused: "已暂停",
    completed: "已完成",
    error: "异常"
  };
  return map[props.status] || "未知";
});

const statusTagType = computed(() => {
  const map = {
    idle: "info",
    running: "primary",
    paused: "warning",
    completed: "success",
    error: "danger"
  };
  return map[props.status] || "info";
});

const canPause = computed(() => props.status === "running" && !props.busy);
const canStop = computed(() => ["running", "paused"].includes(props.status) && !props.busy);

const emitStart = () => {
  emit("start", {
    scanRoot: localForm.scanRoot,
    excludeDirs: localForm.excludeDirs
  });
};
</script>

<style scoped>
.block {
  padding: 16px;
}

.heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10px;
}

.form-grid {
  margin-top: 14px;
}

.btns {
  display: flex;
  gap: 10px;
  margin: 6px 0 12px;
}
</style>
