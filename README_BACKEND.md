# 语音助手后端服务

基于 FastAPI 构建的音频上传和处理服务。

## 功能特性

- ✅ 音频文件上传
- ✅ 文件类型和大小验证
- ✅ 自动生成唯一文件名
- ✅ CORS 跨域支持
- ✅ 配置文件管理（.env）
- ✅ 自动创建存储目录
- ✅ 文件列表查询

## 快速开始

### 1. 安装依赖

```bash
# 创建虚拟环境（推荐）
python -m venv venv

# 激活虚拟环境
# Windows:
venv\Scripts\activate
# Linux/Mac:
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

### 2. 配置环境变量

编辑 `.env` 文件，根据需要修改配置：

```env
HOST=0.0.0.0
PORT=8000
STORAGE_PATH=Storage
CORS_ORIGINS=http://localhost:5173,http://localhost:3000
MAX_AUDIO_SIZE=50
ALLOWED_AUDIO_TYPES=audio/mpeg,audio/wav,audio/ogg,audio/webm,audio/mp4,audio/x-m4a
```

### 3. 启动服务

```bash
# 方式1: 使用批处理文件（Windows）
start-backend.bat

# 方式2: 直接运行
python main.py

# 方式3: 使用 uvicorn（开发模式，支持热重载）
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 4. 访问服务

- 服务地址: http://localhost:8000
- API 文档: http://localhost:8000/docs
- 备用文档: http://localhost:8000/redoc

## API 接口

### 1. 健康检查

```http
GET /
```

响应示例：
```json
{
  "status": "ok",
  "message": "语音助手后端服务正在运行",
  "version": "1.0.0"
}
```

### 2. 上传音频文件

```http
POST /api/upload-audio
Content-Type: multipart/form-data
```

参数：
- `file`: 音频文件（必需）

响应示例：
```json
{
  "success": true,
  "message": "文件上传成功",
  "data": {
    "filename": "20260531_143000_000000_recording.wav",
    "original_filename": "recording.wav",
    "file_size": "2.34MB",
    "content_type": "audio/wav",
    "saved_path": "Storage/20260531_143000_000000_recording.wav",
    "upload_time": "2026-05-31T14:30:00.123456"
  }
}
```

### 3. 获取文件列表

```http
GET /api/files
```

响应示例：
```json
{
  "success": true,
  "count": 2,
  "files": [
    {
      "filename": "20260531_143000_000000_recording.wav",
      "size": "2.34MB",
      "created_time": "2026-05-31T14:30:00.123456"
    }
  ]
}
```

## 目录结构

```
yuyinzhushou/
├── .env                    # 环境配置文件
├── main.py                 # FastAPI 主应用
├── requirements.txt        # Python 依赖
├── start-backend.bat       # 启动脚本
├── README_BACKEND.md       # 后端文档
└── Storage/                # 音频文件存储目录（自动创建）
    └── [上传的音频文件]
```

## 前端集成示例

### JavaScript/React 示例

```javascript
async function uploadAudio(audioBlob) {
  const formData = new FormData();
  formData.append('file', audioBlob, 'recording.wav');
  
  try {
    const response = await fetch('http://localhost:8000/api/upload-audio', {
      method: 'POST',
      body: formData,
    });
    
    const result = await response.json();
    if (result.success) {
      console.log('上传成功:', result.data);
      return result.data;
    } else {
      console.error('上传失败:', result.message);
    }
  } catch (error) {
    console.error('上传错误:', error);
  }
}
```

## 配置说明

| 配置项 | 说明 | 默认值 |
|--------|------|--------|
| HOST | 服务器绑定地址 | 0.0.0.0 |
| PORT | 服务器端口 | 8000 |
| STORAGE_PATH | 音频文件存储路径 | Storage |
| CORS_ORIGINS | 允许的跨域源 | http://localhost:5173,http://localhost:3000 |
| MAX_AUDIO_SIZE | 最大文件大小（MB） | 50 |
| ALLOWED_AUDIO_TYPES | 允许的音频类型 | audio/mpeg,audio/wav,audio/ogg,audio/webm,audio/mp4,audio/x-m4a |

## 开发建议

1. 使用虚拟环境隔离依赖
2. 开发时使用 `--reload` 参数启动服务以支持热重载
3. 通过 http://localhost:8000/docs 访问 Swagger UI 测试接口
4. 查看控制台日志了解请求详情

## 常见问题

### Q: 如何修改端口？
A: 编辑 `.env` 文件，修改 `PORT=8000` 为其他端口。

### Q: 上传失败提示文件类型不支持？
A: 检查 `.env` 文件中的 `ALLOWED_AUDIO_TYPES` 配置，添加需要支持的音频类型。

### Q: CORS 跨域错误？
A: 在 `.env` 文件的 `CORS_ORIGINS` 中添加前端地址。

## 技术栈

- FastAPI - 现代化的 Web 框架
- Uvicorn - ASGI 服务器
- Pydantic - 数据验证
- Python-multipart - 文件上传处理
- Python-dotenv - 环境变量管理
