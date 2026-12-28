# GraphRAG 前端

GraphRAG 系统的 React 客户端，用来管理知识库、导入文档、进行带引用的检索问答，以及探索实体关系图谱。

## 界面预览

![总览](docs/screenshots/overview.png)

![文档](docs/screenshots/documents.png)

![问答](docs/screenshots/query.png)

![图谱](docs/screenshots/graph.png)

![文档预览](docs/screenshots/preview.png)

![图谱全屏](docs/screenshots/graph-fullscreen.png)

## 技术栈

- React 19 + TypeScript
- Vite 8
- d3-force：知识图谱力导向布局（SVG 渲染，支持缩放、平移、节点选择）
- lucide-react：图标
- 样式：手写 CSS，无重型 UI 组件库

## 功能

- 知识库列表、创建、切换、删除确认
- 文档面板：拖拽/选择文件上传、粘贴文本、状态轮询、失败原因展示、预览、下载、重新处理、删除
- 问答面板：混合/实体/全局/朴素四种检索模式、SSE 流式响应、引用来源、相关实体、复制回答
- 图谱面板：实体筛选、节点数控制、缩放/平移、全屏模式、移动端双指捏合缩放、节点详情、相邻实体、类型图例、标签开关
- 概览面板：文档/分块/实体/关系统计、最近文档、Apache AGE 与 MinIO 对象存储状态、服务健康状态
- 连接设置：API Key（保存到浏览器 localStorage）、连接测试
- 响应式布局：桌面侧边栏 + 移动端抽屉式侧边栏
- Hash 直达：`#overview`、`#documents`、`#query`、`#graph`

## 运行

前提：后端服务已启动在 `http://127.0.0.1:8000`。

```bash
cd /path/to/rag/frontend
npm install
npm run dev
```

打开 <http://127.0.0.1:5173>。

Vite 开发服务器会把 `/api`、`/healthz`、`/readyz` 代理到 `http://127.0.0.1:8000`，因此本地开发不需要处理 CORS。后端 `.env` 中 `RAG_CORS_ORIGINS` 已预留 `http://localhost:5173`。

## 环境变量

可复制 `.env.example` 为 `.env`：

```dotenv
VITE_PROXY_TARGET=http://127.0.0.1:8000
# VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

- `VITE_PROXY_TARGET`：Vite 开发/预览代理的后端地址；
- `VITE_API_BASE_URL`：默认 `/api/v1`。前后端分开部署时再设置完整地址，后端需允许对应 CORS 来源。

## 构建与检查

```bash
npm run build        # tsc + vite build
npm run preview      # 预览生产构建，自带 /api 代理
npm run lint         # oxlint
npm run typecheck    # tsc -b
```

## 目录结构

```text
src/
  api/            # fetch 封装、SSE 解析、类型定义
  components/     # 页面与弹窗组件
  hooks/          # Toast、d3-force 图谱布局
  lib/            # 格式化、常量、模式/类型标签
  App.tsx         # 应用壳、知识库选择、Tab 路由
  styles.css      # 全局样式与响应式
```

## 与后端的关系

- 知识库：`/api/v1/knowledge-bases`；创建时可以选择后端返回的 `builtin` / `llamaindex` 引擎
- 文档/任务：`/api/v1/knowledge-bases/{id}/documents`、`/api/v1/jobs/{id}`
- 问答：`/api/v1/knowledge-bases/{id}/query/stream`（SSE）
- 图谱：`/api/v1/knowledge-bases/{id}/graph`
- 统计/健康：`/api/v1/knowledge-bases/{id}/stats`、`/api/v1/graph-store/health`、`/readyz`

## 当前边界

- 当前后端 `builtin` 和 `llamaindex` 引擎的图谱数据仍来自 SQLite；概览里的 Apache AGE 计数是 AGE 中的真实数据，接入真正写 AGE 的引擎前可能为 0；
- 原始文档默认写入 MinIO（`RAG_STORAGE_BACKEND=minio`）；存量本地文件通过后端迁移脚本处理，当前演示库已迁移；
- API Key 只存在浏览器 localStorage，适合内部工具；正式部署需要真正的登录与权限体系；
- 问答记录保存在页面内存中，刷新后清空，暂未接入会话持久化；
- 前端未内置自动化 E2E 测试，当前通过 `npm run build`、`npm run lint` 和浏览器手工回归验证。
