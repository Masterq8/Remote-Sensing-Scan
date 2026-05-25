<template>
  <header class="top-nav fade-in">
    <div class="brand-block">
      <h1>RSScan 遥影巡检</h1>
      <p>Remote Sensing Scan Intelligence Console</p>
    </div>
    <div class="actions">
      <el-button text @click="$emit('open-help')">
        <el-icon><QuestionFilled /></el-icon>
        帮助文档
      </el-button>
      <el-dropdown>
        <span class="entry-btn">
          <el-icon><UserFilled /></el-icon>
          用户入口
        </span>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item>个人设置</el-dropdown-item>
            <el-dropdown-item>权限管理</el-dropdown-item>
            <el-dropdown-item divided>退出登录</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
      <el-switch
        :model-value="theme === 'dark'"
        inline-prompt
        active-text="深"
        inactive-text="浅"
        @change="$emit('toggle-theme')"
      />
    </div>
  </header>
</template>

<script setup>
defineProps({
  theme: {
    type: String,
    required: true
  }
});

defineEmits(["toggle-theme", "open-help"]);
</script>

<style scoped>
.top-nav {
  min-height: 84px;
  padding: 14px 24px;
  background: var(--gradient-header);
  -webkit-backdrop-filter: blur(20px);
  backdrop-filter: blur(20px);
  border-radius: 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  color: #eef5ff;
  box-shadow: 0 6px 28px rgba(15, 39, 66, 0.35), 0 1px 4px rgba(15, 39, 66, 0.2);
}

.brand-block h1 {
  margin: 0;
  font-size: 24px;
  letter-spacing: 0.3px;
  font-weight: 700;
}

.brand-block p {
  margin: 2px 0 0;
  opacity: 0.72;
  font-size: 13px;
  letter-spacing: 0.2px;
}

.actions {
  display: flex;
  gap: 14px;
  align-items: center;
}

.entry-btn {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  color: #eef5ff;
  cursor: pointer;
  opacity: 0.88;
  transition: opacity 0.2s;
}
.entry-btn:hover {
  opacity: 1;
}

:deep(.el-button.is-text) {
  color: #eef5ff;
  opacity: 0.85;
}
:deep(.el-button.is-text:hover) {
  opacity: 1;
}

:deep(.el-switch__core) {
  --el-switch-on-color: rgba(180, 200, 230, 0.85);
  --el-switch-off-color: rgba(95, 111, 130, 0.6);
}
</style>
