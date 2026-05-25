<template>
  <section class="card-panel block">
    <div class="heading">
      <h2 class="section-title">地图可视化区</h2>
      <span class="subtle-text">影像地理覆盖范围标注</span>
    </div>
    <div ref="mapRef" class="map-box"></div>
  </section>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import L from "leaflet";

const props = defineProps({
  features: {
    type: Array,
    default: () => []
  }
});

const mapRef = ref(null);
let map;
let featureLayer;

function initMap() {
  map = L.map(mapRef.value, {
    zoomControl: true
  }).setView([34.2, 108.9], 4);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "© OpenStreetMap"
  }).addTo(map);

  featureLayer = L.layerGroup().addTo(map);
}

function drawFeatures() {
  if (!featureLayer) return;
  featureLayer.clearLayers();

  let unionBounds = null;
  props.features.forEach((feature) => {
    const [minX, minY, maxX, maxY] = feature.extent;
    if ([minX, minY, maxX, maxY].some((v) => Number.isNaN(v))) {
      return;
    }

    const bounds = [
      [minY, minX],
      [maxY, maxX]
    ];

    const rect = L.rectangle(bounds, {
      color: "#1f4e79",
      weight: 1.2,
      fillColor: "#6f8fb3",
      fillOpacity: 0.22
    });

    rect.bindPopup(`
      <b>${feature.file_name}</b><br/>
      类型: ${feature.image_category}<br/>
      分类: ${feature.product_level}<br/>
      波段: ${feature.band_count}
    `);

    rect.addTo(featureLayer);
    const latLngBounds = L.latLngBounds(bounds);
    if (!unionBounds) {
      unionBounds = latLngBounds;
    } else {
      unionBounds.extend(latLngBounds);
    }
  });

  if (unionBounds) {
    map.fitBounds(unionBounds, { padding: [16, 16] });
  }
}

onMounted(() => {
  initMap();
  drawFeatures();
});

watch(() => props.features, drawFeatures, { deep: true });

onBeforeUnmount(() => {
  map?.remove();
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

.map-box {
  width: 100%;
  height: 360px;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--border-color);
  background: var(--map-bg);
}
</style>
