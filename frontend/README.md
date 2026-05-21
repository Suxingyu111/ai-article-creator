# AI 图文创作平台前端

这是根据 `docs/design/ai-article-creator-platform-design.md` 初始化的 Vue 3 + Vite + TypeScript 前端项目。

## 当前范围

- 使用 Vue 3、Vite、TypeScript、Vue Router、Pinia、Element Plus 初始化单页应用。
- 建立首版页面入口：登录/注册占位页、文章库、新建创作、创作工作台、文章编辑、会员中心、账户设置和管理后台。
- 建立创作任务 API 客户端，当前对接后端初始化接口：
  - `POST /api/articles/runs`
  - `GET /api/articles/runs/{run_id}`
  - `POST /api/articles/runs/{run_id}/cancel`
  - `POST /api/articles/runs/{run_id}/resume-title`
  - `POST /api/articles/runs/{run_id}/resume-outline`
  - `GET /api/articles/runs/{run_id}/events`
- 建立 `articleRuns` Pinia Store，封装任务创建、读取、取消、HITL 恢复和 SSE 连接。
- 引入 Tiptap 作为正文编辑器骨架，引入 Element Plus 和 Iconify 作为界面基础。

## 本地开发

```bash
npm install
npm run dev
```

默认 Vite 开发服务器运行在 `http://localhost:5173`，并将 `/api` 和 `/generated-assets` 代理到 `http://127.0.0.1:8000`。

前端配置模板在 `frontend/.env.example`。本地开发时复制一份为 `.env.local`，只在 `.env.local` 中填写你的本地后端地址：

```bash
cp .env.example .env.local
```

## 配置项

| 变量 | 怎么配置 |
| --- | --- |
| `VITE_API_PROXY_TARGET` | Vite 开发服务器代理目标。后端不是 `http://127.0.0.1:8000` 时改这里，例如 `http://127.0.0.1:8001`。本地开发推荐配置这个变量，让浏览器请求保持同源 `/api`，避免 Cookie 和 CORS 问题。 |
| `VITE_API_BASE_URL` | 浏览器直接请求后端的 API base URL。生产前端和后端不同域名部署、且不通过反向代理同源转发时填写；本地开发通常留空。 |

本地常用 `.env.local` 示例：

```bash
VITE_API_BASE_URL=
VITE_API_PROXY_TARGET=http://127.0.0.1:8000
```

如果后端运行在 `8001`：

```bash
VITE_API_BASE_URL=
VITE_API_PROXY_TARGET=http://127.0.0.1:8001
```

## 验证命令

```bash
npm run test:unit
npm run build
```

## 目录结构

- `src/api/`：后端接口客户端。
- `src/stores/`：Pinia 状态管理。
- `src/router/`：页面路由。
- `src/layouts/`：应用布局。
- `src/views/`：页面级组件。
- `src/components/`：可复用业务组件。
- `src/types/`：接口与业务类型。

This template should help get you started developing with Vue 3 and TypeScript in Vite. The template uses Vue 3 `<script setup>` SFCs, check out the [script setup docs](https://v3.vuejs.org/api/sfc-script-setup.html#sfc-script-setup) to learn more.

Learn more about the recommended Project Setup and IDE Support in the [Vue Docs TypeScript Guide](https://vuejs.org/guide/typescript/overview.html#project-setup).
