<script setup lang="ts">
import AppShell from '../layouts/AppShell.vue'
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Account</p>
        <h2>账户设置</h2>
      </div>
    </div>

    <section class="panel form-panel narrow">
      <el-form label-position="top">
        <el-form-item label="显示名称">
          <el-input model-value="自媒体创作者" />
        </el-form-item>
        <el-form-item label="默认语气">
          <el-select model-value="professional">
            <el-option label="专业但易懂" value="professional" />
            <el-option label="口语化" value="casual" />
            <el-option label="克制观点型" value="opinion" />
          </el-select>
        </el-form-item>
        <el-form-item label="默认平台">
          <el-select model-value="wechat_longform">
            <el-option label="公众号长文" value="wechat_longform" />
            <el-option label="博客文章" value="blog" />
          </el-select>
        </el-form-item>
        <el-button type="primary">保存设置</el-button>
      </el-form>
    </section>
  </AppShell>
</template>
