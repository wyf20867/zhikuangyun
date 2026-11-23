<template>
  <div class="page-head">
    <div class="ph-main">
      <div class="page-head-label">ZhiKuang Yun</div>
      <h1 class="page-head-title">{{ title }}</h1>
      <p v-if="sub" class="page-head-sub">{{ sub }}</p>
    </div>
    <div class="ph-actions"><slot /></div>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  sub: { type: String, default: '' },
})
</script>

<style scoped>
.page-head {
  display: flex; align-items: flex-end; justify-content: space-between;
  gap: 16px; margin-bottom: 18px;
}
.ph-main { min-width: 0; }
.ph-actions { display: flex; align-items: center; gap: 10px; flex: none; }
</style>
