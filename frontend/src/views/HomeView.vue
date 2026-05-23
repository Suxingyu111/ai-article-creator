<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { MagicStick } from '@element-plus/icons-vue'

import AppShell from '../layouts/AppShell.vue'

const router = useRouter()
const topic = ref('')

function startCreation() {
  const trimmed = topic.value.trim()
  if (!trimmed) return
  void router.push({
    path: '/workspace',
    query: { topic: trimmed },
  })
}
</script>

<template>
  <AppShell>
    <section class="home-page">
      <div class="home-hero">
        <div class="home-copy">
          <p class="eyebrow">Article Production Desk</p>
          <h2>输入一个选题，生成可发布的图文稿</h2>
          <p>
            把角度判断、结构组织、正文成稿和配图素材串成一条编辑流水线；从灵感到交付，只保留你真正需要确认的节点。
          </p>
          <div class="home-process-mark" aria-label="选题到成稿流程图">
            <span>选题</span>
            <span>标题</span>
            <span>大纲</span>
            <span>正文</span>
            <span>配图</span>
          </div>
        </div>

        <div class="home-composer-row">
          <div class="home-composer">
            <el-input
              v-model="topic"
              data-test="home-topic-input"
              class="home-topic-input"
              placeholder="输入你想写的选题，例如：AI 如何改变个人知识管理"
              maxlength="200"
              @keyup.enter="startCreation"
            />
            <el-button
              type="primary"
              :icon="MagicStick"
              :disabled="!topic.trim()"
              data-test="home-start-button"
              @click="startCreation"
            >
              开始创作
            </el-button>
          </div>
        </div>
      </div>
    </section>
  </AppShell>
</template>
