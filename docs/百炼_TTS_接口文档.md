# 阿里云百炼 Qwen-TTS 语音合成接口文档

本文档整理百炼平台 **Qwen3-TTS-Flash** 非实时语音合成的 HTTP 调用规范，供本项目将 DeepSeek 整合后的文本转为语音输出。

## 1. 接口概述

| 项目 | 说明 |
| :--- | :--- |
| **适用模型** | `qwen3-tts-flash`（推荐）、`qwen3-tts-instruct-flash`（支持指令控制） |
| **调用方式** | HTTP POST（本项目使用 `httpx`，与 ASR 一致，不依赖 DashScope SDK） |
| **Endpoint** | `POST https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation` |
| **鉴权** | `Authorization: Bearer <DASHSCOPE_API_KEY>` |
| **输出** | 非流式返回 `output.audio.url`，有效期 **24 小时**；本项目会下载并保存到 `Storage/` |

---

## 2. 环境变量（本项目）

```env
DASHSCOPE_API_KEY=          # 与 ASR 共用
BAILIAN_TTS_ENABLED=true
BAILIAN_TTS_MODEL=qwen3-tts-flash
BAILIAN_TTS_ENDPOINT=https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation
BAILIAN_TTS_VOICE=Cherry
BAILIAN_TTS_LANGUAGE_TYPE=Chinese
```

| 变量 | 说明 |
| :--- | :--- |
| `BAILIAN_TTS_MODEL` | 模型 ID，默认 `qwen3-tts-flash` |
| `BAILIAN_TTS_VOICE` | 音色，如 `Cherry`、`Serena` 等，见官方音色列表 |
| `BAILIAN_TTS_LANGUAGE_TYPE` | 建议与文本一致：`Chinese` / `English` / `Auto` |
| `BAILIAN_TTS_ENABLED` | 是否启用 TTS |

---

## 3. 请求规范

### 3.1 请求头

| 请求头 | 值 |
| :--- | :--- |
| `Authorization` | `Bearer YOUR_DASHSCOPE_API_KEY` |
| `Content-Type` | `application/json` |

流式输出时额外设置 `X-DashScope-SSE: enable`（本项目使用非流式）。

### 3.2 请求体

```json
{
  "model": "qwen3-tts-flash",
  "input": {
    "text": "您好，从天安门到北京西站直线距离约六点六三公里。",
    "voice": "Cherry",
    "language_type": "Chinese"
  }
}
```

| 字段 | 必填 | 说明 |
| :--- | :--- | :--- |
| `model` | 是 | 模型名称 |
| `input.text` | 是 | 待合成文本，建议 ≤600 字符 |
| `input.voice` | 是 | 音色名称 |
| `input.language_type` | 否 | 默认 `Auto`，中文建议 `Chinese` |

---

## 4. 响应规范

### 4.1 成功响应示例

```json
{
  "status_code": 200,
  "request_id": "5c63c65c-xxxx",
  "output": {
    "finish_reason": "stop",
    "audio": {
      "url": "https://example.oss.aliyuncs.com/audio-result.wav?Expires=...",
      "id": "audio_5c63c65c-xxxx",
      "expires_at": 1766113409
    }
  },
  "usage": {
    "characters": 42
  }
}
```

### 4.2 关键字段

| 字段路径 | 说明 |
| :--- | :--- |
| `output.audio.url` | 合成音频下载地址（24h 有效） |
| `output.audio.id` | 音频 ID |
| `code` / `message` | 失败时的错误码与说明 |

---

## 5. 与本项目流水线的关系

```text
ASR → DeepSeek 提取地址 → 高德 MCP → DeepSeek 整合回复 → 百炼 TTS → Storage
                                              ↓                    ↓
                              {stem}_deepseek_reply.json    {stem}_reply_tts.wav
                                                            {stem}_tts.json
```

- 前端通过 `/api/storage/{stem}_reply_tts.wav` 播放回复语音。
- TTS 原始响应与下载信息保存在 `{stem}_tts.json`。

---

## 6. 接入注意事项

1. **与 ASR 共用 Key**：`DASHSCOPE_API_KEY` 同时用于百炼 ASR 与 TTS。
2. **清除代理**：请求前清除 `HTTP_PROXY` 等环境变量。
3. **文本长度**：过长文本会被截断至 600 字以内，避免超出模型限制。
4. **留档**：每次 TTS 保存 `{stem}_tts.json`，含远程 URL 与本地文件名。
5. **不使用 SDK**：统一 `httpx.AsyncClient` 异步调用。

---

## 7. 参考链接

- [Qwen-TTS API](https://help.aliyun.com/zh/model-studio/qwen-tts-api)
- [非实时语音合成](https://help.aliyun.com/zh/model-studio/non-realtime-tts-user-guide)
