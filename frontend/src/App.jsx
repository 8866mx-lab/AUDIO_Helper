import { useState, useRef, useEffect } from 'react'
import './App.css'

// 后端服务器地址
const API_BASE_URL = 'http://localhost:8000'

function App() {
  const [messages, setMessages] = useState([])
  const [isRecording, setIsRecording] = useState(false)
  const [inputText, setInputText] = useState('')
  const [recordings, setRecordings] = useState([])
  const messagesEndRef = useRef(null)
  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" })
  }

  const fetchRecordings = async () => {
    try {
      const response = await fetch('/api/files')
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`)
      }
      const data = await response.json()
      if (data.success) {
        // 按创建时间倒序（最新在最前）
        const sortedFiles = (data.files || []).sort((a, b) => 
          new Date(b.created_time) - new Date(a.created_time)
        )
        setRecordings(sortedFiles)
      }
    } catch (error) {
      console.error('获取录音列表失败:', error)
    }
  }

  useEffect(() => {
    scrollToBottom()
  }, [messages])

  useEffect(() => {
    fetchRecordings()
    fetch(`${API_BASE_URL}/api/health`)
      .then((r) => r.json())
      .then((h) => {
        if (!h.chat_enabled) {
          console.warn('后端未启用 chat，请重启 start-backend.bat')
        }
      })
      .catch(() => console.warn('后端未启动，请先运行 .\\start-backend.bat'))
  }, [])

  const handleSendMessage = async () => {
    if (!inputText.trim()) return

    const userMessage = {
      id: Date.now(),
      type: 'user',
      content: inputText,
      timestamp: new Date().toLocaleTimeString()
    }

    const text = inputText.trim()
    setMessages(prev => [...prev, userMessage])
    setInputText('')

    try {
      const response = await fetch('/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ message: text })
      })

      if (!response.ok) {
        let errorMsg = `HTTP error! status: ${response.status}`
        try {
          const errData = await response.json()
          if (errData?.detail) errorMsg = errData.detail
        } catch (_) {}
        throw new Error(errorMsg)
      }

      const data = await response.json()
      const pipeline = data.data?.pipeline

      const assistantMessage = {
        id: Date.now() + 1,
        type: 'assistant',
        content: `🤖 ${data.response || data.data?.reply_text || '抱歉，我没有理解您的问题。'}`,
        timestamp: new Date().toLocaleTimeString(),
        replyAudioUrl: data.data?.reply_audio_url || pipeline?.reply_audio_url || null,
      }

      setMessages(prev => [...prev, assistantMessage])
    } catch (error) {
      console.error('发送消息失败:', error)
      const errorMessage = {
        id: Date.now() + 1,
        type: 'assistant',
        content: `❌ ${error.message || '连接服务器失败，请确认后端已启动（.\\start-backend.bat）'}`,
        timestamp: new Date().toLocaleTimeString()
      }
      setMessages(prev => [...prev, errorMessage])
    }
  }

  const handleKeyPress = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSendMessage()
    }
  }

  const uploadAudio = async (audioBlob) => {
    const formData = new FormData()
    const filename = `recording_${Date.now()}.webm`
    formData.append('file', audioBlob, filename)

    try {
      const response = await fetch('/api/upload-audio', {
        method: 'POST',
        body: formData,
      })

      if (!response.ok) {
        let errorMsg = `HTTP error! status: ${response.status}`
        try {
          const errData = await response.json()
          if (errData && errData.detail) {
            errorMsg = errData.detail
          } else if (errData && errData.message) {
            errorMsg = errData.message
          }
        } catch (_) {}
        throw new Error(errorMsg)
      }

      const result = await response.json()

      if (result.success) {
        console.log('音频上传成功:', result.data)
        
        const successMessage = {
          id: Date.now(),
          type: 'assistant',
          content: `✅ 音频已保存\n文件名: ${result.data.original_filename}\n大小: ${result.data.file_size}\n时间: ${new Date(result.data.upload_time).toLocaleTimeString()}`,
          timestamp: new Date().toLocaleTimeString()
        }
        setMessages(prev => [...prev, successMessage])
        
        // 成功后重新拉取录音文件列表
        fetchRecordings()
        
        return result.data
      } else {
        throw new Error(result.message || '上传失败')
      }
    } catch (error) {
      console.error('上传音频失败:', error)
      const errorMessage = {
        id: Date.now(),
        type: 'assistant',
        content: `❌ 音频上传失败: ${error.message}`,
        timestamp: new Date().toLocaleTimeString()
      }
      setMessages(prev => [...prev, errorMessage])
      throw error
    }
  }

  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      
      const mediaRecorder = new MediaRecorder(stream, {
        mimeType: 'audio/webm'
      })
      
      mediaRecorderRef.current = mediaRecorder
      audioChunksRef.current = []

      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data)
        }
      }

      mediaRecorder.onstop = async () => {
        const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' })
        console.log('录音完成，音频大小:', (audioBlob.size / 1024).toFixed(2), 'KB')
        
        const recordingMessage = {
          id: Date.now(),
          type: 'user',
          content: '🎤 [语音消息]',
          timestamp: new Date().toLocaleTimeString()
        }
        setMessages(prev => [...prev, recordingMessage])

      const result = await uploadAudio(audioBlob)

      // 如果返回了 ASR 转换出的文本，可以自动将该文本作为用户输入，或者显示识别出的文字
      if (result && result.transcription) {
        const asrMessage = {
          id: Date.now() + 2,
          type: 'assistant',
          content: `📝 识别结果: "${result.transcription}"`,
          timestamp: new Date().toLocaleTimeString()
        }
        setMessages(prev => [...prev, asrMessage])
        setInputText(result.transcription)

        const pipeline = result.pipeline
        if (pipeline?.reply_text || pipeline?.summary) {
          const routeMessage = {
            id: Date.now() + 3,
            type: 'assistant',
            content: `🤖 ${pipeline.reply_text || pipeline.summary}`,
            timestamp: new Date().toLocaleTimeString(),
            replyAudioUrl: pipeline.reply_audio_url || null,
          }
          setMessages(prev => [...prev, routeMessage])
        } else if (pipeline?.deepseek_extract?.error || pipeline?.deepseek?.error) {
          const hintMessage = {
            id: Date.now() + 3,
            type: 'assistant',
            content: `ℹ️ ${pipeline.deepseek_extract?.error || pipeline.deepseek?.error}`,
            timestamp: new Date().toLocaleTimeString()
          }
          setMessages(prev => [...prev, hintMessage])
        }
      }

        stream.getTracks().forEach(track => track.stop())
      }

      mediaRecorder.start()
      setIsRecording(true)
      
      console.log('开始录音...')
    } catch (error) {
      console.error('无法访问麦克风:', error)
      alert('无法访问麦克风，请检查浏览器权限设置')
    }
  }

  const stopRecording = () => {
    if (mediaRecorderRef.current && isRecording) {
      mediaRecorderRef.current.stop()
      setIsRecording(false)
      console.log('停止录音...')
    }
  }

  const handleVoiceInput = () => {
    if (isRecording) {
      stopRecording()
    } else {
      startRecording()
    }
  }

  return (
    <div className="app-container">
      <header className="app-header">
        <h1>🎙️ 语音助手</h1>
        <p className="subtitle">智能对话 · 路线查询 · 语音交互</p>
      </header>

      <main className="main-content">
        <div className="chat-container">
          <div className="messages-area">
            {messages.length === 0 ? (
              <div className="welcome-message">
                <h2>欢迎使用语音助手</h2>
                <p>您可以通过文字或语音与我交流</p>
                <div className="example-queries">
                  <p>试试这些问题：</p>
                  <ul>
                    <li>帮我查询北京的天气</li>
                    <li>附近有什么好吃的</li>
                    <li>从这里到天安门怎么走</li>
                  </ul>
                </div>
              </div>
            ) : (
              messages.map(msg => (
                <div key={msg.id} className={`message ${msg.type}`}>
                  <div className="message-avatar">
                    {msg.type === 'user' ? '👤' : '🤖'}
                  </div>
                  <div className="message-content">
                    <div className="message-text">{msg.content}</div>
                    {msg.replyAudioUrl && (
                      <audio
                        controls
                        autoPlay
                        src={`${API_BASE_URL}${msg.replyAudioUrl}`}
                        className="reply-audio"
                        preload="auto"
                      />
                    )}
                    <div className="message-time">{msg.timestamp}</div>
                  </div>
                </div>
              ))
            )}
            <div ref={messagesEndRef} />
          </div>

          <div className="input-area">
            <button 
              className={`voice-button ${isRecording ? 'recording' : ''}`}
              onClick={handleVoiceInput}
              title="语音输入"
            >
              {isRecording ? '⏺️' : '🎤'}
            </button>
            <input
              type="text"
              className="text-input"
              placeholder="输入消息..."
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              onKeyPress={handleKeyPress}
            />
            <button 
              className="send-button"
              onClick={handleSendMessage}
              disabled={!inputText.trim()}
            >
              发送
            </button>
          </div>
        </div>

        <div className="sidebar-container">
          <div className="recordings-panel">
            <h3>📂 已保存的录音 ({recordings.length})</h3>
            {recordings.length === 0 ? (
              <div className="no-recordings">
                <p>暂无已保存的录音</p>
                <span className="no-recordings-hint">使用左侧 🎤 录音后将自动保存在这里</span>
              </div>
            ) : (
              <div className="recordings-list">
                {recordings.map((rec) => {
                  // 获取原始文件名（跳过时间戳前缀：YYYYMMDD_HHMMSS_f_）
                  // 我们的唯一文件名是: f"{timestamp}_{original_filename}"
                  // timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                  // 格式大概是：20260531_153000_123456_recording_1234567.webm
                  const parts = rec.filename.split('_');
                  let displayName = rec.filename;
                  if (parts.length >= 3) {
                    // 拼接时间戳后面的所有部分作为显示名称
                    displayName = parts.slice(3).join('_');
                  }
                  return (
                    <div key={rec.filename} className="recording-item">
                      <div className="recording-item-header">
                        <span className="recording-item-name" title={rec.filename}>
                          🎙️ {displayName}
                        </span>
                        <span className="recording-item-size">{rec.size}</span>
                      </div>
                      <div className="recording-item-time">
                        {new Date(rec.created_time).toLocaleString()}
                      </div>
                      <audio 
                        controls 
                        src={`/api/storage/${rec.filename}`} 
                        className="recording-item-audio"
                        preload="none"
                      />
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}

export default App
