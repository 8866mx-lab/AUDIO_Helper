# 语音助手前端

基于 React + Vite 构建的语音助手前端应用。

## 技术栈

- **React 19** - UI 框架
- **Vite 8** - 构建工具
- **原生 CSS** - 样式方案

## 开发配置

- **开发端口**: 5175
- **后端 API**: http://localhost:8000
- **API 代理**: `/api` 路径会自动代理到后端

## 快速开始

### 安装依赖

```bash
npm install
```

### 启动开发服务器

```bash
npm run dev
```

应用将在 http://localhost:5175 启动

### 构建生产版本

```bash
npm build
```

### 预览生产构建

```bash
npm run preview
```

## 功能特性

- 💬 文字聊天对话
- 🎤 语音输入（开发中）
- 🗺️ 地图集成（开发中）
- 📍 位置查询
- 🌤️ 天气查询
- 🔍 POI 搜索

## API 接口

前端通过 `/api` 前缀访问后端服务，Vite 开发服务器会自动将请求代理到 `http://localhost:8000`

例如：
- 前端请求: `/api/files`
- 实际请求: `http://localhost:8000/api/files`

## 项目结构

```
frontend/
├── src/
│   ├── App.jsx          # 主应用组件
│   ├── App.css          # 应用样式
│   ├── main.jsx         # 应用入口
│   └── index.css        # 全局样式
├── public/              # 静态资源
├── index.html           # HTML 模板
├── vite.config.js       # Vite 配置
└── package.json         # 项目依赖
```

## 开发说明

1. 确保后端服务运行在 8000 端口
2. 启动前端开发服务器
3. 浏览器访问 http://localhost:5175
4. 开始开发调试
