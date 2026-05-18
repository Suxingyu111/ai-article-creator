<script setup lang="ts">
import { onMounted, reactive } from 'vue'
import { ElMessage } from 'element-plus'

import AppShell from '../layouts/AppShell.vue'
import { useAuthStore } from '../stores/auth'

const auth = useAuthStore()

const profileForm = reactive({
  display_name: '',
  locale: 'zh-CN',
  timezone: 'Asia/Shanghai',
})

const passwordForm = reactive({
  current_password: '',
  new_password: '',
})

onMounted(async () => {
  await auth.initialize()
  profileForm.display_name = auth.user?.display_name ?? ''
  profileForm.locale = auth.user?.locale ?? 'zh-CN'
  profileForm.timezone = auth.user?.timezone ?? 'Asia/Shanghai'
  await auth.loadSessions()
})

async function saveProfile() {
  await auth.updateProfile(profileForm)
  ElMessage.success('账户资料已保存。')
}

async function savePassword() {
  await auth.changePassword(passwordForm)
  passwordForm.current_password = ''
  passwordForm.new_password = ''
  ElMessage.success('密码已更新，其他登录设备已失效。')
}
</script>

<template>
  <AppShell>
    <div class="page-header">
      <div>
        <p class="eyebrow">Account</p>
        <h2>账户设置</h2>
      </div>
    </div>

    <div class="workspace-grid two-column settings-grid">
      <section class="panel form-panel">
        <div class="section-heading">个人资料</div>
        <el-form label-position="top" @submit.prevent="saveProfile">
          <el-form-item label="显示名称">
            <el-input v-model="profileForm.display_name" />
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="语言">
              <el-select v-model="profileForm.locale">
                <el-option label="简体中文" value="zh-CN" />
                <el-option label="English" value="en-US" />
              </el-select>
            </el-form-item>
            <el-form-item label="时区">
              <el-select v-model="profileForm.timezone">
                <el-option label="Asia/Shanghai" value="Asia/Shanghai" />
                <el-option label="UTC" value="UTC" />
              </el-select>
            </el-form-item>
          </div>
          <el-button type="primary" @click="saveProfile">保存资料</el-button>
        </el-form>
      </section>

      <section class="panel form-panel">
        <div class="section-heading">安全设置</div>
        <el-form label-position="top" @submit.prevent="savePassword">
          <el-form-item label="当前密码">
            <el-input v-model="passwordForm.current_password" type="password" show-password />
          </el-form-item>
          <el-form-item label="新密码">
            <el-input v-model="passwordForm.new_password" type="password" show-password />
          </el-form-item>
          <el-button type="primary" @click="savePassword">更新密码</el-button>
        </el-form>

        <div class="session-list">
          <div class="section-heading">登录设备</div>
          <article v-for="session in auth.sessions" :key="session.id" class="session-row">
            <span>{{ session.current ? '当前设备' : '其他设备' }}</span>
            <small>最近访问 {{ new Date(session.last_seen_at).toLocaleString() }}</small>
          </article>
        </div>
      </section>
    </div>
  </AppShell>
</template>
