import { useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  BookOpen,
  Check,
  Copy,
  CornerDownLeft,
  Info,
  Send,
  Sparkles,
  Square,
} from 'lucide-react'
import { api } from '../api/client'
import type { Citation, EntityRef, KnowledgeBase, QueryMode } from '../api/types'
import type { Notify } from '../hooks/useToasts'
import {
  QUALITY_MODE_LABELS,
  QUERY_MODES,
  SUGGESTED_QUESTIONS,
  TOP_K_OPTIONS,
  typeColor,
  typeLabel,
} from '../lib/constants'
import { cx, formatLatency, formatScore, makeId } from '../lib/format'

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations?: Citation[]
  entities?: EntityRef[]
  mode?: QueryMode
  engine?: string
  latencyMs?: number
  pending?: boolean
  error?: string
}

interface QueryPanelProps {
  knowledgeBase: KnowledgeBase
  documentCount: number
  onGoDocuments: () => void
  onExploreEntity: (name: string) => void
  notify: Notify
}

export function QueryPanel({
  knowledgeBase,
  documentCount,
  onGoDocuments,
  onExploreEntity,
  notify,
}: QueryPanelProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [mode, setMode] = useState<QueryMode>('hybrid')
  const [topK, setTopK] = useState(8)
  const [streaming, setStreaming] = useState(false)
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const threadRef = useRef<HTMLDivElement>(null)

  const patchMessage = useCallback((id: string, patch: Partial<ChatMessage>) => {
    setMessages((current) =>
      current.map((message) => (message.id === id ? { ...message, ...patch } : message)),
    )
  }, [])

  useEffect(() => {
    const element = threadRef.current
    if (element) {
      element.scrollTop = element.scrollHeight
    }
  }, [messages, streaming])

  const submit = async (rawQuestion?: string) => {
    const question = (rawQuestion ?? input).trim()
    if (!question || streaming) {
      return
    }

    const userMessage: ChatMessage = {
      id: makeId(),
      role: 'user',
      content: question,
    }
    const assistantId = makeId()
    const assistantMessage: ChatMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      mode,
      pending: true,
    }

    setMessages((current) => [...current, userMessage, assistantMessage])
    setInput('')
    setStreaming(true)
    const controller = new AbortController()
    abortRef.current = controller
    let sawDone = false

    try {
      await api.streamQuery(
        knowledgeBase.id,
        { question, mode, top_k: topK },
        {
          onCitations: (citations) => patchMessage(assistantId, { citations }),
          onEntities: (entities) => patchMessage(assistantId, { entities }),
          onToken: (text) => {
            setMessages((current) =>
              current.map((message) =>
                message.id === assistantId
                  ? { ...message, content: message.content + text }
                  : message,
              ),
            )
          },
          onDone: (info) => {
            sawDone = true
            patchMessage(assistantId, {
              pending: false,
              mode: (info.mode as QueryMode | undefined) ?? mode,
              engine: info.engine,
              latencyMs: info.latency_ms,
            })
          },
        },
        controller.signal,
      )
      if (!sawDone) {
        patchMessage(assistantId, { pending: false })
      }
    } catch (caught) {
      if (caught instanceof Error && caught.name === 'AbortError') {
        patchMessage(assistantId, { pending: false, error: '已停止生成' })
      } else {
        const message = caught instanceof Error ? caught.message : '查询失败，请稍后重试'
        patchMessage(assistantId, { pending: false, error: message })
        notify('error', message)
      }
    } finally {
      setStreaming(false)
      abortRef.current = null
    }
  }

  const stop = () => {
    abortRef.current?.abort()
  }

  const copyAnswer = async (message: ChatMessage) => {
    if (!message.content) {
      return
    }
    try {
      await navigator.clipboard.writeText(message.content)
      setCopiedId(message.id)
      window.setTimeout(() => {
        setCopiedId((current) => (current === message.id ? null : current))
      }, 1600)
    } catch {
      notify('error', '复制失败，请检查浏览器权限')
    }
  }

  return (
    <section className="query-panel">
      <div className="query-thread" ref={threadRef}>
        {messages.length === 0 ? (
          <div className="query-empty">
            <div className="query-empty-icon">
              <Sparkles size={24} />
            </div>
            <span className="eyebrow">Ask your knowledge</span>
            <h2>向知识库提问</h2>
            <p>
              答案会基于当前知识库生成，并附带引用来源。点击回答中的相关实体，可以直接跳转到图谱。
            </p>
            <div className="suggestions">
              {SUGGESTED_QUESTIONS.map((suggestion) => (
                <button
                  type="button"
                  key={suggestion}
                  onClick={() => void submit(suggestion)}
                >
                  <span>{suggestion}</span>
                  <CornerDownLeft size={14} />
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="chat-list">
            {messages.map((message) =>
              message.role === 'user' ? (
                <div className="chat-row user" key={message.id}>
                  <div className="user-bubble">{message.content}</div>
                </div>
              ) : (
                <div className="chat-row assistant" key={message.id}>
                  <div className="assistant-avatar">
                    <Sparkles size={16} />
                  </div>
                  <div className="assistant-body">
                    <div className="assistant-meta">
                      <span className="assistant-name">{message.engine ?? 'FileZ知识引擎'}</span>
                      {message.mode ? (
                        <span className="meta-pill">{QUALITY_MODE_LABELS[message.mode]}</span>
                      ) : null}
                      {message.latencyMs !== undefined ? (
                        <span className="assistant-latency">{formatLatency(message.latencyMs)}</span>
                      ) : null}
                      <button
                        type="button"
                        className="icon-button tiny"
                        onClick={() => void copyAnswer(message)}
                        aria-label="复制回答"
                        title="复制回答"
                        disabled={!message.content}
                      >
                        {copiedId === message.id ? <Check size={14} /> : <Copy size={14} />}
                      </button>
                    </div>

                    {message.pending && !message.content ? (
                      <div className="typing" aria-label="正在生成">
                        <span />
                        <span />
                        <span />
                      </div>
                    ) : (
                      <div className="assistant-content">
                        {message.content || (message.error ? '' : '未检索到可展示的回答。')}
                        {message.pending && message.content ? <span className="typing-cursor" /> : null}
                      </div>
                    )}

                    {message.error ? (
                      <div className="message-error">
                        <AlertTriangle size={14} />
                        {message.error}
                      </div>
                    ) : null}

                    {message.citations && message.citations.length > 0 ? (
                      <details className="citations" open>
                        <summary>
                          <BookOpen size={14} />
                          引用来源
                          <span className="citation-count">{message.citations.length}</span>
                        </summary>
                        <div className="citation-list">
                          {message.citations.map((citation, index) => (
                            <div className="citation" key={`${citation.chunk_id}-${index}`}>
                              <div className="citation-head">
                                <span className="citation-index">{index + 1}</span>
                                <strong title={citation.document_name}>{citation.document_name}</strong>
                                <span className="citation-score" title="相关度">
                                  {formatScore(citation.score)}
                                </span>
                              </div>
                              <p>{citation.snippet}</p>
                            </div>
                          ))}
                        </div>
                      </details>
                    ) : null}

                    {message.entities && message.entities.length > 0 ? (
                      <div className="entity-block">
                        <span className="entity-block-title">相关实体</span>
                        <div className="entity-chips">
                          {message.entities.slice(0, 12).map((entity) => (
                            <button
                              type="button"
                              className="entity-chip"
                              key={entity.id}
                              title={entity.description || entity.name}
                              onClick={() => onExploreEntity(entity.name)}
                            >
                              <span
                                className="entity-dot"
                                style={{ background: typeColor(entity.type) }}
                              />
                              {entity.name}
                              <em>
                                {typeLabel(entity.type)}
                                {entity.mentions ? ` · ${entity.mentions}` : ''}
                              </em>
                            </button>
                          ))}
                        </div>
                      </div>
                    ) : null}
                  </div>
                </div>
              ),
            )}
          </div>
        )}
      </div>

      <div className="query-composer-wrap">
        {documentCount === 0 ? (
          <div className="query-banner">
            <Info size={15} />
            当前知识库还没有文档，先导入文档再开始提问。
            <button type="button" className="text-button" onClick={onGoDocuments}>
              去导入
            </button>
          </div>
        ) : null}

        <form
          className="composer"
          onSubmit={(event) => {
            event.preventDefault()
            void submit()
          }}
        >
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault()
                void submit()
              }
            }}
            rows={2}
            maxLength={4000}
            placeholder="基于知识库提问，例如：如何配置数据源？"
            autoFocus
          />
          <div className="composer-bar">
            <div className="composer-modes" role="group" aria-label="检索模式">
              {QUERY_MODES.map((item) => (
                <button
                  type="button"
                  key={item.value}
                  className={cx('mode-chip', mode === item.value && 'active')}
                  title={item.hint}
                  onClick={() => setMode(item.value)}
                >
                  {item.label}
                </button>
              ))}
            </div>
            <label className="composer-topk">
              召回
              <select
                value={topK}
                onChange={(event) => setTopK(Number(event.target.value))}
                aria-label="召回数量"
              >
                {TOP_K_OPTIONS.map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </label>
            {streaming ? (
              <button type="button" className="send-button stop" onClick={stop}>
                <Square size={14} />
                停止
              </button>
            ) : (
              <button type="submit" className="send-button" disabled={!input.trim()}>
                <Send size={15} />
                发送
              </button>
            )}
          </div>
        </form>
        <p className="composer-hint">
          Enter 发送 · Shift + Enter 换行 · 当前引擎 {knowledgeBase.engine}
        </p>
      </div>
    </section>
  )
}

