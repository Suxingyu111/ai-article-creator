import { createApp } from 'vue'
import {
  ElButton,
  ElButtonGroup,
  ElCheckbox,
  ElCheckboxButton,
  ElCheckboxGroup,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElInputNumber,
  ElLoading,
  ElOption,
  ElProgress,
  ElRadio,
  ElRadioButton,
  ElRadioGroup,
  ElSelect,
  ElSwitch,
  ElTable,
  ElTableColumn,
  ElTag,
} from 'element-plus'
import { createPinia } from 'pinia'

import 'element-plus/dist/index.css'
import './style.css'
import App from './App.vue'
import { router } from './router'
import { startWorkspaceHeadingCleanup } from './utils/removeWorkspaceHeadings'

startWorkspaceHeadingCleanup()

const app = createApp(App)
const pinia = createPinia()

const elementComponents = [
  ElButton,
  ElButtonGroup,
  ElCheckbox,
  ElCheckboxButton,
  ElCheckboxGroup,
  ElEmpty,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElInputNumber,
  ElOption,
  ElProgress,
  ElRadio,
  ElRadioButton,
  ElRadioGroup,
  ElSelect,
  ElSwitch,
  ElTable,
  ElTableColumn,
  ElTag,
]

for (const component of elementComponents) {
  if (component.name) {
    app.component(component.name, component)
  }
}

app.use(pinia)
app.use(router)
app.use(ElLoading)

app.mount('#app')
