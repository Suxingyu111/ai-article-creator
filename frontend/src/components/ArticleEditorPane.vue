<script setup lang="ts">
import Image from '@tiptap/extension-image'
import Placeholder from '@tiptap/extension-placeholder'
import StarterKit from '@tiptap/starter-kit'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import { computed, reactive, ref, watch } from 'vue'
import { onBeforeUnmount } from 'vue'
import { ElMessage } from 'element-plus'

import {
  applyArticleAssistantAction,
  createArticleAssistantAction,
} from '../api/articles'
import { useAuthStore } from '../stores/auth'
import type {
  ArticleAssistAction,
  ArticleAssistantSuggestion,
} from '../types/articles'

const props = defineProps<{
  markdown?: string | null
  articleId?: string | null
  versionId?: string | null
}>()

const emit = defineEmits<{
  applied: [payload: { versionId: string; contentMarkdown: string }]
}>()

const auth = useAuthStore()

type RenderedMarkdownBlock =
  | { type: 'h1' | 'h2' | 'h3'; text: string }
  | { type: 'paragraph'; text: string }
  | { type: 'image'; alt: string; src: string; caption: string }

const localMarkdown = ref(props.markdown?.trim() ?? '')
const selectedText = ref('')
const selectedBlockId = ref<string | null>(null)
const customInstruction = ref('')
const assistant = reactive<{
  isLoading: boolean
  suggestion: ArticleAssistantSuggestion | null
}>({
  isLoading: false,
  suggestion: null,
})

watch(
  () => props.markdown,
  (value) => {
    localMarkdown.value = value?.trim() ?? ''
    selectedText.value = ''
    selectedBlockId.value = null
    assistant.suggestion = null
  },
)

const markdownContent = computed(() => localMarkdown.value.trim())
const renderedBlocks = computed(() => parseMarkdownBlocks(markdownContent.value))
const assistantAllowed = computed(
  () => Boolean(
    auth.membership?.entitlements.includes('ai_edit_assistant') ||
    auth.entitlements.includes('ai_edit_assistant') ||
    auth.membership?.tier === 'admin',
  ),
)
const assistantPanelVisible = computed(() => Boolean(selectedText.value.trim() || assistant.suggestion))

const editor = useEditor({
  extensions: [
    StarterKit,
    Image,
    Placeholder.configure({
      placeholder: '开始整理正文、配图说明和局部重写结果。',
    }),
  ],
  content: `
    <h2>AI 如何重塑个人知识管理</h2>
    <p>当收藏夹越来越像仓库，真正稀缺的已经不是信息，而是把信息转化为行动的能力。</p>
    <blockquote>首版编辑器以 Tiptap JSON 为内部结构，后续可接入版本保存、Markdown 导出和 HTML 导出。</blockquote>
    <h3>从信息收集到任务闭环</h3>
    <p>创作者需要的是一个能理解选题、组织结构、补齐素材并留下可追踪过程的协作系统。</p>
  `,
  editorProps: {
    attributes: {
      class: 'article-editor',
    },
  },
})

onBeforeUnmount(() => {
  editor.value?.destroy()
})

function parseMarkdownBlocks(markdown: string): RenderedMarkdownBlock[] {
  const blocks: RenderedMarkdownBlock[] = []
  const lines = markdown.split(/\r?\n/)
  let paragraph: string[] = []

  function flushParagraph() {
    const text = paragraph.join(' ').trim()
    if (text) blocks.push({ type: 'paragraph', text: stripInlineMarkdown(text) })
    paragraph = []
  }

  for (let index = 0; index < lines.length; index += 1) {
    const line = lines[index].trim()
    if (!line) {
      flushParagraph()
      continue
    }
    if (line.startsWith('<!--')) {
      flushParagraph()
      continue
    }
    const image = line.match(/^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)$/)
    if (image) {
      flushParagraph()
      const caption = nextCaption(lines, index + 1)
      blocks.push({
        type: 'image',
        alt: image[1],
        src: image[2],
        caption: caption.text,
      })
      if (caption.lineIndex >= 0) index = caption.lineIndex
      continue
    }
    if (line.startsWith('### ')) {
      flushParagraph()
      blocks.push({ type: 'h3', text: line.slice(4).trim() })
      continue
    }
    if (line.startsWith('## ')) {
      flushParagraph()
      blocks.push({ type: 'h2', text: line.slice(3).trim() })
      continue
    }
    if (line.startsWith('# ')) {
      flushParagraph()
      blocks.push({ type: 'h1', text: line.slice(2).trim() })
      continue
    }
    paragraph.push(line)
  }
  flushParagraph()
  return blocks
}

function isPreviewableImageUrl(value: string) {
  return value.startsWith('/generated-assets/') || value.startsWith('https://')
}

function nextCaption(lines: string[], startIndex: number) {
  for (let index = startIndex; index < Math.min(lines.length, startIndex + 3); index += 1) {
    const line = lines[index]?.trim()
    if (!line) continue
    if (line.startsWith('*') && line.endsWith('*')) {
      return { text: stripInlineMarkdown(line), lineIndex: index }
    }
    return { text: '', lineIndex: -1 }
  }
  return { text: '', lineIndex: -1 }
}

function stripInlineMarkdown(value: string) {
  return value.replace(/^\*+|\*+$/g, '').trim()
}

function selectRenderedBlock(block: RenderedMarkdownBlock, index: number) {
  if (block.type !== 'paragraph') return
  selectedText.value = block.text
  selectedBlockId.value = `block_${index}`
  assistant.suggestion = null
}

async function requestAssistant(action: ArticleAssistAction) {
  if (!selectedText.value.trim()) {
    ElMessage.warning('请先选择一段正文。')
    return
  }
  if (!assistantAllowed.value) {
    ElMessage.warning('AI 编辑助手为 VIP 权益。')
    return
  }
  if (!props.articleId) {
    assistant.suggestion = localSuggestion(action)
    return
  }
  assistant.isLoading = true
  try {
    assistant.suggestion = await createArticleAssistantAction(props.articleId, {
      version_id: props.versionId ?? null,
      action,
      selection: {
        text: selectedText.value,
        block_ids: selectedBlockId.value ? [selectedBlockId.value] : [],
        anchor_hash: selectedBlockId.value,
        start_offset: 0,
        end_offset: selectedText.value.length,
      },
      instruction: customInstruction.value.trim() || null,
      tone: null,
      output_mode: 'suggestion',
    })
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : 'AI 编辑建议生成失败。')
  } finally {
    assistant.isLoading = false
  }
}

async function applyAssistantSuggestion() {
  const suggestion = assistant.suggestion
  if (!suggestion) return
  const nextMarkdown = replaceFirst(
    localMarkdown.value,
    suggestion.original_text,
    suggestion.suggested_text,
  )
  if (props.articleId) {
    try {
      const result = await applyArticleAssistantAction(
        props.articleId,
        suggestion.suggestion_id,
        {
          base_version_id: suggestion.version_id,
          content_markdown: nextMarkdown,
          content_json: {
            type: 'markdown',
            markdown: nextMarkdown,
          },
        },
      )
      emit('applied', {
        versionId: result.version_id,
        contentMarkdown: nextMarkdown,
      })
      ElMessage.success('AI 建议已保存为新版本。')
    } catch (error) {
      ElMessage.error(error instanceof Error ? error.message : 'AI 建议应用失败。')
      return
    }
  }
  localMarkdown.value = nextMarkdown
  selectedText.value = suggestion.suggested_text
  assistant.suggestion = null
}

function rejectAssistantSuggestion() {
  assistant.suggestion = null
  ElMessage.info('已放弃本次 AI 修改建议。')
}

function localSuggestion(action: ArticleAssistAction): ArticleAssistantSuggestion {
  const text = selectedText.value.trim()
  const suggested =
    action === 'shorten'
      ? `${text.slice(0, Math.max(20, Math.floor(text.length / 2))).replace(/[，。；、]$/, '')}。`
      : `${text} 这句话可以更清晰地表达为：真正重要的不是占有更多信息，而是把信息转化为可执行的行动。`
  return {
    suggestion_id: 'assist_local',
    article_id: props.articleId ?? 'local',
    version_id: props.versionId ?? null,
    action,
    status: 'ready',
    original_text: text,
    suggested_text: suggested,
    change_summary: '本地兜底建议。',
    patch: { operation: 'replace_selection', block_ids: selectedBlockId.value ? [selectedBlockId.value] : [] },
    risk_flags: [],
    usage: { model: 'local-ui-fallback' },
  }
}

function replaceFirst(source: string, from: string, to: string) {
  const index = source.indexOf(from)
  if (index < 0) return source
  return `${source.slice(0, index)}${to}${source.slice(index + from.length)}`
}
</script>

<template>
  <section class="editor-panel">
    <div class="editor-toolbar">
      <el-button-group>
        <el-button size="small" @click="editor?.chain().focus().toggleBold().run()">B</el-button>
        <el-button size="small" @click="editor?.chain().focus().toggleItalic().run()">I</el-button>
        <el-button size="small" @click="editor?.chain().focus().toggleBulletList().run()">列表</el-button>
        <el-button size="small" @click="editor?.chain().focus().toggleBlockquote().run()">引用</el-button>
      </el-button-group>
      <el-button
        size="small"
        type="primary"
        plain
        data-test="assistant-optimize"
        :loading="assistant.isLoading"
        :disabled="assistant.isLoading || undefined"
        @click="requestAssistant('optimize')"
      >
        优化选中段落
      </el-button>
      <el-button
        size="small"
        plain
        data-test="assistant-shorten"
        :loading="assistant.isLoading"
        :disabled="assistant.isLoading || undefined"
        @click="requestAssistant('shorten')"
      >
        压缩
      </el-button>
      <el-button
        size="small"
        plain
        data-test="assistant-expand"
        :loading="assistant.isLoading"
        :disabled="assistant.isLoading || undefined"
        @click="requestAssistant('expand')"
      >
        扩写
      </el-button>
    </div>

    <aside
      v-if="assistantPanelVisible"
      class="assistant-panel"
      data-test="assistant-review-panel"
    >
      <div class="assistant-panel__header">
        <strong>{{ assistant.suggestion ? '待确认修改' : 'AI 编辑助手' }}</strong>
        <small>{{ assistantAllowed ? (selectedText ? `${selectedText.length} 字已选中` : '未选择段落') : 'VIP 权益' }}</small>
      </div>
      <el-input
        v-model="customInstruction"
        type="textarea"
        :rows="2"
        placeholder="可选：补充改写要求"
      />
      <div v-if="assistant.suggestion" class="assistant-review">
        <small>{{ assistant.suggestion.change_summary }}</small>
        <div class="assistant-compare">
          <section>
            <strong>原文</strong>
            <p>{{ assistant.suggestion.original_text }}</p>
          </section>
          <section>
            <strong>建议</strong>
            <p>{{ assistant.suggestion.suggested_text }}</p>
          </section>
        </div>
        <p class="assistant-save-note">修改不会自动保存，确认后会保存为新版本。</p>
        <div class="assistant-actions">
          <el-button
            size="small"
            type="primary"
            data-test="assistant-apply"
            @click="applyAssistantSuggestion"
          >
            确认应用并保存新版本
          </el-button>
          <el-button size="small" data-test="assistant-reject" @click="rejectAssistantSuggestion">
            放弃建议
          </el-button>
        </div>
      </div>
      <p v-else class="assistant-save-note">AI 修改会先生成建议，不会自动保存。</p>
    </aside>

    <article v-if="markdownContent" class="rendered-article">
      <template v-for="(block, index) in renderedBlocks" :key="`${block.type}-${index}`">
        <h1 v-if="block.type === 'h1'">{{ block.text }}</h1>
        <h2 v-else-if="block.type === 'h2'">{{ block.text }}</h2>
        <h3 v-else-if="block.type === 'h3'">{{ block.text }}</h3>
        <figure v-else-if="block.type === 'image'" class="article-inline-image">
          <img
            v-if="isPreviewableImageUrl(block.src)"
            :src="block.src"
            :alt="block.alt"
            loading="lazy"
          />
          <figcaption>{{ block.caption || block.alt || '文章配图' }}</figcaption>
        </figure>
        <p
          v-else
          data-block-type="paragraph"
          :class="{ 'is-selected': selectedText === block.text }"
          @click="selectRenderedBlock(block, index)"
        >
          {{ block.text }}
        </p>
      </template>
    </article>
    <EditorContent v-else :editor="editor" />
  </section>
</template>
