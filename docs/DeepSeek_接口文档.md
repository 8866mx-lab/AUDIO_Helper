# DeepSeek API 对话补全接口文档

本文档整理了 [DeepSeek 官方 API](https://api-docs.deepseek.com/zh-cn/) 中与 **对话补全（Chat Completions）** 相关的开发规范，供本项目的「ASR 文本 → 地址提取」环节使用。

## 1. 接口概述

DeepSeek API 采用与 **OpenAI Chat Completions** 兼容的 HTTP 格式。本项目通过 `httpx` 直接发送 `POST` 请求（不使用官方 SDK），在语音识别完成后调用模型，从用户 Query 中提取**起点地址**与**终点地址**。

| 项目 | 说明 |
| :--- | :--- |
| **Base URL** | `https://api.deepseek.com` |
| **对话补全路径** | `POST /chat/completions` |
| **完整 Endpoint** | `https://api.deepseek.com/chat/completions` |
| **鉴权** | `Authorization: Bearer <DEEPSEEK_API_KEY>` |
| **推荐模型** | `deepseek-v4-flash`（低延迟）、`deepseek-v4-pro`（更强推理） |
| **兼容旧名** | `deepseek-chat` / `deepseek-reasoner`（计划于 2026-07-24 弃用） |

---

## 2. 环境变量（本项目）

在 `.env` 中配置：

```env
DEEPSEEK_ENABLED=true
DEEPSEEK_API_KEY=your_deepseek_api_key
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_ENDPOINT=https://api.deepseek.com/chat/completions
```

| 变量 | 必填 | 说明 |
| :--- | :--- | :--- |
| `DEEPSEEK_ENABLED` | 否 | 是否启用地址提取，默认 `true` |
| `DEEPSEEK_API_KEY` | 是 | 在 [DeepSeek 开放平台](https://platform.deepseek.com/) 申请的 API Key |
| `DEEPSEEK_MODEL` | 否 | 模型 ID，默认 `deepseek-v4-flash` |
| `DEEPSEEK_ENDPOINT` | 否 | 完整对话补全 URL |

> API Key 必须从 `.env` 经 `pydantic-settings` / `python-dotenv` 加载，不要硬编码；日志与 Storage 留档中禁止写入完整 Key。

---

## 3. 请求规范

### 3.1 请求头

| 请求头 | 必选 | 值 |
| :--- | :--- | :--- |
| `Authorization` | 是 | `Bearer YOUR_DEEPSEEK_API_KEY` |
| `Content-Type` | 是 | `application/json` |

### 3.2 地址提取请求体（JSON 模式）

本项目要求模型**仅输出 JSON**，使用 `response_format`：

```json
{
  "model": "deepseek-v4-flash",
  "messages": [
    {
      "role": "system",
      "content": "你是地址解析模块。从用户中文语句提取起点与终点，只输出 JSON……"
    },
    {
      "role": "user",
      "content": "从杭州西湖到上海外滩有多远"
    }
  ],
  "response_format": { "type": "json_object" },
  "temperature": 0.1,
  "max_tokens": 512,
  "thinking": { "type": "disabled" }
}
```

#### 常用参数说明

| 参数 | 类型 | 说明 |
| :--- | :--- | :--- |
| `model` | string | 必填。`deepseek-v4-flash` 或 `deepseek-v4-pro` |
| `messages` | array | 必填。`system` + `user` 消息列表 |
| `response_format.type` | string | 设为 `json_object` 时保证输出为合法 JSON |
| `temperature` | number | 0~2，地址提取建议 `0.1` 降低随机性 |
| `max_tokens` | integer | 限制生成 token 数 |
| `thinking.type` | string | `enabled` / `disabled`；地址提取建议 `disabled` |
| `stream` | boolean | 流式输出，本项目默认 `false` |

### 3.3 业务侧期望的 JSON 输出结构

```json
{
  "origin_address": "杭州西湖",
  "destination_address": "上海外滩",
  "origin_city": "杭州",
  "destination_city": "上海",
  "intent": "distance_query",
  "confidence": "high",
  "note": ""
}
```

| 字段 | 说明 |
| :--- | :--- |
| `origin_address` | 起点，供高德 `maps_geo` 的 `address` 参数 |
| `destination_address` | 终点 |
| `origin_city` / `destination_city` | 可选，传入高德以减少重名歧义 |
| `intent` | `distance_query` / `route_query` / `unknown` |
| `confidence` | `high` / `medium` / `low` |

---

## 4. 响应规范

### 4.1 成功响应示例

```json
{
  "id": "chatcmpl-xxx",
  "object": "chat.completion",
  "created": 1780213000,
  "model": "deepseek-v4-flash",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "{\"origin_address\":\"杭州西湖\",\"destination_address\":\"上海外滩\"}"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 120,
    "completion_tokens": 45,
    "total_tokens": 165
  }
}
```

### 4.2 关键字段

| 字段路径 | 说明 |
| :--- | :--- |
| `choices[0].message.content` | **需 `json.loads` 解析的地址 JSON 字符串** |
| `choices[0].finish_reason` | `stop` 正常结束；`length` 可能被截断 |
| `usage.total_tokens` | 本次 token 消耗 |

---

## 5. 与本项目流水线的关系

```text
上传音频 → 百炼 ASR → DeepSeek 提取地址 → 高德 MCP → DeepSeek 整合回复 → 百炼 TTS
                ↓              ↓                  ↓              ↓                ↓
         *_asr.json    *_deepseek_extract.json  MCP01.json…  *_deepseek_reply.json  *_reply_tts.wav
```

1. **ASR**：`DASHSCOPE_API_KEY` + `BAILIAN_ASR_*`，见 `docs/百炼_接口文档.md`。
2. **DeepSeek 提取**：JSON 模式解析起终点，写入 `Storage/{stem}_deepseek_extract.json`。
3. **高德 MCP**：调用 `maps_geo` / `maps_distance`，留档 `Storage/MCP01.json` 起递增（JSON 内含 `trace_stem`、`operation` 便于对照会话）。
4. **DeepSeek 整合**：自然语言回复，留档 `Storage/{stem}_deepseek_reply.json`。
5. **百炼 TTS**：见 `docs/百炼_TTS_接口文档.md`，输出 `Storage/{stem}_reply_tts.wav`。

---

## 6. 接入注意事项

1. **清除代理环境变量**：与百炼 ASR 相同，请求前清除 `HTTP_PROXY`、`HTTPS_PROXY` 等，避免本地代理导致超时。
2. **JSON 模式**：启用 `response_format: json_object` 时，须在 system 消息中明确要求输出 JSON，否则可能出现空输出或超长空白。
3. **不使用 SDK**：与 ASR 一致，使用 `httpx.AsyncClient` 异步 POST。
4. **配置来源**：仅从 `.env` 读取 Key 与 Endpoint，不依赖系统全局环境变量中的 Key。
5. **留档**：每次调用保存完整 HTTP 状态、原始响应与解析结果到 `Storage`，便于排查。
6. **错误处理**：捕获 4xx/5xx、超时、`JSONDecodeError`；提取失败时不阻断音频上传成功响应，但在 API 的 `pipeline` 字段中返回错误原因。

---

## 7. 参考链接

- [首次调用 API](https://api-docs.deepseek.com/zh-cn/)
- [对话补全 API 参考](https://api-docs.deepseek.com/zh-cn/api/create-chat-completion)
- [OpenAI 兼容说明](https://api-docs.deepseek.com/)
