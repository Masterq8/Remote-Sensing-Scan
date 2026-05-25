<template>
  <section class="card-panel block">
    <div class="heading">
      <h2 class="section-title">数据统计区</h2>
      <span class="subtle-text">影像类型分布与原始/融合占比</span>
    </div>
    <div class="charts-grid">
      <div ref="typeChartRef" class="chart-box"></div>
      <div ref="levelChartRef" class="chart-box"></div>
    </div>
  </section>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts";

const props = defineProps({
  typeDistribution: {
    type: Object,
    default: () => ({ Optical: 0, Multispectral: 0, SAR: 0, Hyperspectral: 0, Unknown: 0 })
  },
  levelDistribution: {
    type: Object,
    default: () => ({ Original: 0, MosaicOrFusion: 0 })
  }
});

const typeChartRef = ref(null);
const levelChartRef = ref(null);
let typeChart;
let levelChart;

const scientificPalette = ["#1f4e79", "#6f8fb3", "#8494c4", "#5f7a9e", "#9fb0c8"];

function renderTypeChart() {
  if (!typeChart) return;
  typeChart.setOption({
    color: scientificPalette,
    grid: { left: 30, right: 20, top: 30, bottom: 30, containLabel: true },
    xAxis: {
      type: "category",
      data: Object.keys(props.typeDistribution),
      axisLabel: { color: "#76879a" }
    },
    yAxis: {
      type: "value",
      axisLabel: { color: "#76879a" },
      splitLine: { lineStyle: { color: "rgba(127, 141, 163, 0.26)" } }
    },
    series: [
      {
        type: "bar",
        data: Object.values(props.typeDistribution),
        barWidth: 34,
        itemStyle: { borderRadius: [6, 6, 0, 0] },
        label: { show: true, position: "top", color: "#5f6f82" }
      }
    ]
  });
}

function renderLevelChart() {
  if (!levelChart) return;
  levelChart.setOption({
    color: ["#1f4e79", "#8494c4"],
    tooltip: { trigger: "item" },
    legend: { bottom: 0, textStyle: { color: "#76879a" } },
    series: [
      {
        name: "影像分类",
        type: "pie",
        radius: ["45%", "72%"],
        avoidLabelOverlap: false,
        label: { color: "#5f6f82" },
        data: Object.entries(props.levelDistribution).map(([name, value]) => ({ name, value }))
      }
    ]
  });
}

function resizeCharts() {
  typeChart?.resize();
  levelChart?.resize();
}

onMounted(() => {
  typeChart = echarts.init(typeChartRef.value);
  levelChart = echarts.init(levelChartRef.value);
  renderTypeChart();
  renderLevelChart();
  window.addEventListener("resize", resizeCharts);
});

watch(() => props.typeDistribution, renderTypeChart, { deep: true });
watch(() => props.levelDistribution, renderLevelChart, { deep: true });

onBeforeUnmount(() => {
  window.removeEventListener("resize", resizeCharts);
  typeChart?.dispose();
  levelChart?.dispose();
});
</script>

<style scoped>
.block {
  padding: 16px;
}

.heading {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  margin-bottom: 14px;
}

.charts-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(260px, 1fr));
  gap: 14px;
}

.chart-box {
  width: 100%;
  height: 300px;
  border-radius: 10px;
  border: 1px solid var(--border-color);
  background: var(--bg-elevated);
}
</style>
