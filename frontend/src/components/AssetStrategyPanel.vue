<script setup lang="ts">
import { Icon } from '@iconify/vue'

const strategies = [
  { name: 'Pexels', icon: 'lucide:image', state: '候选 12' },
  { name: 'Mermaid', icon: 'lucide:git-branch', state: '流程图 2' },
  { name: 'Iconify', icon: 'lucide:shapes', state: '图标 8' },
  { name: 'SVG 概念图', icon: 'lucide:panel-top', state: '模板 3' },
  { name: 'Nano Banana', icon: 'lucide:sparkles', state: 'Pro' },
]
</script>

<template>
  <section class="panel asset-panel">
    <div class="section-heading">
      <span>配图策略</span>
      <el-tag effect="plain">5 类</el-tag>
    </div>

    <div class="asset-grid">
      <button v-for="strategy in strategies" :key="strategy.name" class="asset-option" type="button">
        <Icon :icon="strategy.icon" />
        <span>{{ strategy.name }}</span>
        <small>{{ strategy.state }}</small>
      </button>
    </div>
  </section>
</template>
