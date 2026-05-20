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

type RenderedMarkdownBlock =
  | { type: 'h1' | 'h2' | 'h3'; text: string }
  | { type: 'paragraph'; text: string }
  | { type: 'image'; alt: string; src: string; caption: string }

const markdownContent = computed(() => props.markdown?.trim() ?? '')
const renderedBlocks = computed(() => parseMarkdownBlocks(markdownContent.value))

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
  return value.startsWith('/generated-assets/') || value.startsWith('https://images.pexels.com/')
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
        <p v-else data-block-type="paragraph">{{ block.text }}</p>
      </template>
    </article>
    <EditorContent v-else :editor="editor" />
  </section>
</template>
