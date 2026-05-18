<script setup lang="ts">
import AppShell from '../layouts/AppShell.vue'
</script>

<template>
  <AppShell>
    <div class="auth-layout">
      <section class="auth-copy">
        <p class="eyebrow">开发占位登录</p>
        <h2>当前后端使用固定开发用户</h2>
        <p>登录注册接口接入后，这里会替换为真实账号流程。</p>
      </section>

      <el-form class="auth-form" label-position="top">
        <el-form-item label="邮箱">
          <el-input model-value="creator@example.com" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input model-value="dev-password" type="password" show-password />
        </el-form-item>
        <el-button type="primary" class="full-width">进入工作区</el-button>
      </el-form>
    </div>
  </AppShell>
</template>
