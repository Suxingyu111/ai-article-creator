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
const canUseAssistant = computed(() => Boolean(selectedText.value.trim()) && assistantAllowed.value)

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
  if (!assistant.suggestion) return
  const nextMarkdown = replaceFirst(
    localMarkdown.value,
    assistant.suggestion.original_text,
    assistant.suggestion.suggested_text,
  )
  localMarkdown.value = nextMarkdown
  selectedText.value = assistant.suggestion.suggested_text
  if (props.articleId) {
    try {
      const result = await applyArticleAssistantAction(
        props.articleId,
        assistant.suggestion.suggestion_id,
        {
          base_version_id: assistant.suggestion.version_id,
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
  assistant.suggestion = null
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
        :disabled="!canUseAssistant || assistant.isLoading"
        @click="requestAssistant('optimize')"
      >
        优化选中段落
      </el-button>
      <el-button
        size="small"
        plain
        data-test="assistant-shorten"
        :disabled="!canUseAssistant || assistant.isLoading"
        @click="requestAssistant('shorten')"
      >
        压缩
      </el-button>
      <el-button
        size="small"
        plain
        data-test="assistant-expand"
        :disabled="!canUseAssistant || assistant.isLoading"
        @click="requestAssistant('expand')"
      >
        扩写
      </el-button>
    </div>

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

    <aside v-if="selectedText || assistant.suggestion" class="assistant-panel">
      <div class="assistant-panel__header">
        <strong>AI 编辑助手</strong>
        <small>{{ assistantAllowed ? (selectedText ? `${selectedText.length} 字` : '未选择段落') : 'VIP 权益' }}</small>
      </div>
      <el-input
        v-model="customInstruction"
        type="textarea"
        :rows="2"
        placeholder="可选：补充改写要求"
      />
      <div v-if="assistant.suggestion" class="assistant-suggestion">
        <small>{{ assistant.suggestion.change_summary }}</small>
        <p>{{ assistant.suggestion.suggested_text }}</p>
        <div class="assistant-actions">
          <el-button
            size="small"
            type="primary"
            data-test="assistant-apply"
            @click="applyAssistantSuggestion"
          >
            接受建议
          </el-button>
          <el-button size="small" @click="assistant.suggestion = null">拒绝</el-button>
        </div>
      </div>
    </aside>
  </section>
</template>
