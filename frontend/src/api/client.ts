import type {
  Citation,
  DocumentItem,
  DocumentPreview,
  DocumentUploadResponse,
  EngineInfo,
  EntityRef,
  GraphResponse,
  GraphStoreHealth,
  GraphStoreStats,
  Job,
  KnowledgeBase,
  KnowledgeBaseCreate,
  Page,
  QueryMode,
  QueryResponse,
  ReadyResponse,
  StatsResponse,
  TextDocumentCreate,
} from './types'

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '/api/v1').replace(/\/+$/, '')
const API_KEY_STORAGE = 'graphrag_api_key'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown

  constructor(message: string, status: number, code: string, details: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

export function getApiKey(): string {
  try {
    return window.localStorage.getItem(API_KEY_STORAGE) ?? ''
  } catch {
    return ''
  }
}

export function setApiKey(value: string): void {
  try {
    if (value) {
      window.localStorage.setItem(API_KEY_STORAGE, value)
    } else {
      window.localStorage.removeItem(API_KEY_STORAGE)
    }
  } catch {
    // localStorage 可能被浏览器隐私策略禁用，忽略即可
  }
}

function authHeaders(): Record<string, string> {
  const key = getApiKey()
  return key ? { 'X-API-Key': key } : {}
}

async function parseError(response: Response): Promise<ApiError> {
  let payload: unknown = null
  try {
    payload = await response.json()
  } catch {
    // 非 JSON 错误响应
  }

  if (payload && typeof payload === 'object' && 'error' in payload) {
    const error = (payload as { error?: { code?: unknown; message?: unknown; details?: unknown } }).error
    const message = typeof error?.message === 'string' ? error.message : `请求失败 (${response.status})`
    const code = typeof error?.code === 'string' ? error.code : 'http_error'
    return new ApiError(message, response.status, code, error?.details ?? null)
  }
  return new ApiError(`请求失败 (${response.status})`, response.status, 'http_error', null)
}

interface RequestOptions {
  method?: string
  body?: BodyInit
  headers?: Record<string, string>
  signal?: AbortSignal
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: options.method ?? 'GET',
    headers: { ...authHeaders(), ...(options.headers ?? {}) },
    body: options.body,
    signal: options.signal,
  })

  if (!response.ok) {
    throw await parseError(response)
  }
  if (response.status === 204) {
    return undefined as T
  }
  return (await response.json()) as T
}

function jsonRequest<T>(path: string, method: string, data: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
    signal,
  })
}

function rootUrl(path: string): string {
  if (API_BASE.startsWith('http://') || API_BASE.startsWith('https://')) {
    try {
      return new URL(path, API_BASE).toString()
    } catch {
      return path
    }
  }
  return path
}

async function fetchBlob(path: string): Promise<Blob> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: authHeaders(),
  })
  if (!response.ok) {
    throw await parseError(response)
  }
  return await response.blob()
}

export interface StreamHandlers {
  onCitations?: (citations: Citation[]) => void
  onEntities?: (entities: EntityRef[]) => void
  onToken?: (text: string) => void
  onDone?: (info: { mode?: string; engine?: string; latency_ms?: number }) => void
}

export async function streamQuery(
  kbId: string,
  payload: { question: string; mode: QueryMode; top_k?: number },
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(
    `${API_BASE}/knowledge-bases/${encodeURIComponent(kbId)}/query/stream`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
        ...authHeaders(),
      },
      body: JSON.stringify(payload),
      signal,
    },
  )

  if (!response.ok) {
    throw await parseError(response)
  }
  if (!response.body) {
    throw new ApiError('当前浏览器不支持流式响应', 500, 'stream_unsupported', null)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let doneSeen = false

  const handleBlock = (block: string): void => {
    let event = 'message'
    const dataLines: string[] = []

    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) {
        event = line.slice(6).trim()
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim())
      }
    }
    if (dataLines.length === 0) {
      return
    }

    let data: unknown
    try {
      data = JSON.parse(dataLines.join('\n'))
    } catch {
      return
    }

    if (event === 'error') {
      const error = data as { code?: unknown; message?: unknown }
      const message = typeof error.message === 'string' ? error.message : '查询失败'
      const code = typeof error.code === 'string' ? error.code : 'stream_error'
      throw new ApiError(message, 500, code, null)
    }
    if (event === 'citations') {
      const citations = (data as { citations?: Citation[] }).citations
      if (Array.isArray(citations)) {
        handlers.onCitations?.(citations)
      }
    } else if (event === 'entities') {
      const entities = (data as { entities?: EntityRef[] }).entities
      if (Array.isArray(entities)) {
        handlers.onEntities?.(entities)
      }
    } else if (event === 'token') {
      const token = (data as { text?: string }).text
      if (typeof token === 'string') {
        handlers.onToken?.(token)
      }
    } else if (event === 'done') {
      doneSeen = true
      const info = data as { mode?: string; engine?: string; latency_ms?: number }
      handlers.onDone?.(info)
    }
  }

  while (true) {
    const { value, done } = await reader.read()
    if (done) {
      break
    }
    buffer += decoder.decode(value, { stream: true })

    let boundary = buffer.indexOf('\n\n')
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary)
      buffer = buffer.slice(boundary + 2)
      handleBlock(block)
      boundary = buffer.indexOf('\n\n')
    }
  }

  buffer += decoder.decode()
  if (buffer.trim()) {
    handleBlock(buffer)
  }
  if (!doneSeen) {
    handlers.onDone?.({})
  }
}

async function getReady(): Promise<ReadyResponse> {
  const response = await fetch(rootUrl('/readyz'), {
    headers: authHeaders(),
  })
  if (!response.ok) {
    throw await parseError(response)
  }
  return (await response.json()) as ReadyResponse
}

export const api = {
  getReady,

  listKnowledgeBases(limit = 100): Promise<Page<KnowledgeBase>> {
    return request<Page<KnowledgeBase>>(`/knowledge-bases?limit=${limit}`)
  },

  getKnowledgeBase(kbId: string): Promise<KnowledgeBase> {
    return request<KnowledgeBase>(`/knowledge-bases/${encodeURIComponent(kbId)}`)
  },

  createKnowledgeBase(payload: KnowledgeBaseCreate): Promise<KnowledgeBase> {
    return jsonRequest<KnowledgeBase>('/knowledge-bases', 'POST', payload)
  },

  updateKnowledgeBase(kbId: string, payload: { name?: string; description?: string }): Promise<KnowledgeBase> {
    return jsonRequest<KnowledgeBase>(`/knowledge-bases/${encodeURIComponent(kbId)}`, 'PATCH', payload)
  },

  deleteKnowledgeBase(kbId: string): Promise<void> {
    return request<void>(`/knowledge-bases/${encodeURIComponent(kbId)}`, { method: 'DELETE' })
  },

  listDocuments(
    kbId: string,
    options: { limit?: number; offset?: number; status?: string } = {},
  ): Promise<Page<DocumentItem>> {
    const search = new URLSearchParams()
    search.set('limit', String(options.limit ?? 100))
    search.set('offset', String(options.offset ?? 0))
    if (options.status) {
      search.set('status', options.status)
    }
    return request<Page<DocumentItem>>(
      `/knowledge-bases/${encodeURIComponent(kbId)}/documents?${search.toString()}`,
    )
  },

  uploadDocument(kbId: string, file: File): Promise<DocumentUploadResponse> {
    const form = new FormData()
    form.append('file', file)
    return request<DocumentUploadResponse>(
      `/knowledge-bases/${encodeURIComponent(kbId)}/documents`,
      { method: 'POST', body: form },
    )
  },

  createTextDocument(kbId: string, payload: TextDocumentCreate): Promise<DocumentUploadResponse> {
    return jsonRequest<DocumentUploadResponse>(
      `/knowledge-bases/${encodeURIComponent(kbId)}/documents/text`,
      'POST',
      payload,
    )
  },

  deleteDocument(documentId: string): Promise<void> {
    return request<void>(`/documents/${encodeURIComponent(documentId)}`, { method: 'DELETE' })
  },

  reprocessDocument(documentId: string): Promise<Job> {
    return request<Job>(`/documents/${encodeURIComponent(documentId)}/reprocess`, {
      method: 'POST',
    })
  },

  getDocumentPreview(documentId: string): Promise<DocumentPreview> {
    return request<DocumentPreview>(`/documents/${encodeURIComponent(documentId)}/preview`)
  },

  getDocumentContent(documentId: string): Promise<Blob> {
    return fetchBlob(`/documents/${encodeURIComponent(documentId)}/file`)
  },

  downloadDocument(documentId: string): Promise<Blob> {
    return fetchBlob(`/documents/${encodeURIComponent(documentId)}/download`)
  },

  getJob(jobId: string): Promise<Job> {
    return request<Job>(`/jobs/${encodeURIComponent(jobId)}`)
  },

  queryKnowledgeBase(
    kbId: string,
    payload: { question: string; mode: QueryMode; top_k?: number },
    signal?: AbortSignal,
  ): Promise<QueryResponse> {
    return jsonRequest<QueryResponse>(
      `/knowledge-bases/${encodeURIComponent(kbId)}/query`,
      'POST',
      payload,
      signal,
    )
  },

  streamQuery,

  getGraph(
    kbId: string,
    options: { limit?: number; entity?: string } = {},
  ): Promise<GraphResponse> {
    const search = new URLSearchParams()
    search.set('limit', String(options.limit ?? 120))
    if (options.entity) {
      search.set('entity', options.entity)
    }
    return request<GraphResponse>(
      `/knowledge-bases/${encodeURIComponent(kbId)}/graph?${search.toString()}`,
    )
  },

  getStats(kbId: string): Promise<StatsResponse> {
    return request<StatsResponse>(`/knowledge-bases/${encodeURIComponent(kbId)}/stats`)
  },

  getEngines(): Promise<EngineInfo[]> {
    return request<EngineInfo[]>('/engines')
  },

  getGraphStoreHealth(): Promise<GraphStoreHealth> {
    return request<GraphStoreHealth>('/graph-store/health')
  },

  getGraphStoreStats(kbId?: string): Promise<GraphStoreStats> {
    const search = new URLSearchParams()
    if (kbId) {
      search.set('kb_id', kbId)
    }
    const query = search.toString()
    return request<GraphStoreStats>(`/graph-store/stats${query ? `?${query}` : ''}`)
  },
}
