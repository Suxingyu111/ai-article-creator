<script setup lang="ts">
import Image from '@tiptap/extension-image'
import Placeholder from '@tiptap/extension-placeholder'
import StarterKit from '@tiptap/starter-kit'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import { computed } from 'vue'
import { onBeforeUnmount } from 'vue'

const props = defineProps<{
  markdown?: string | null
}>()

interface MarkdownImagePreview {
  alt: string
  src: string
}

const markdownContent = computed(() => props.markdown?.trim() ?? '')
const imagePreviews = computed(() => extractMarkdownImages(markdownContent.value))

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

function extractMarkdownImages(markdown: string): MarkdownImagePreview[] {
  const images: MarkdownImagePreview[] = []
  const imagePattern = /!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g
  let match: RegExpExecArray | null
  while ((match = imagePattern.exec(markdown)) !== null) {
    const src = match[2]
    if (isPreviewableImageUrl(src)) {
      images.push({
        alt: match[1],
        src,
      })
    }
  }
  return images
}

function isPreviewableImageUrl(value: string) {
  return value.startsWith('/generated-assets/') || value.startsWith('https://images.pexels.com/')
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
      <el-button size="small" type="primary" plain>局部重写</el-button>
    </div>

    <div v-if="imagePreviews.length" class="article-image-previews">
      <figure v-for="image in imagePreviews" :key="image.src" class="article-image-preview">
        <img :src="image.src" :alt="image.alt" loading="lazy" />
        <figcaption>{{ image.alt || '文章配图' }}</figcaption>
      </figure>
    </div>
    <pre v-if="markdownContent" class="markdown-preview">{{ markdownContent }}</pre>
    <EditorContent v-else :editor="editor" />
  </section>
</template>
