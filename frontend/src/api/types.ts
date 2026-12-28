export type QueryMode = 'naive' | 'local' | 'global' | 'hybrid'

export type DocumentStatus = 'pending' | 'processing' | 'ready' | 'failed'
export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed'

export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}

export interface KnowledgeBase {
  id: string
  name: string
  description: string
  engine: string
  status: string
  document_count: number
  created_at: string
  updated_at: string
}

export interface KnowledgeBaseCreate {
  name: string
  description?: string
  engine?: string
}

export interface DocumentItem {
  id: string
  kb_id: string
  filename: string
  content_type: string
  size_bytes: number
  sha256: string
  status: DocumentStatus
  error: string | null
  chunk_count: number
  entity_count: number
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
}

export interface Job {
  id: string
  kb_id: string
  document_id: string
  kind: string
  status: JobStatus
  progress: number
  message: string | null
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface DocumentUploadResponse {
  document: DocumentItem
  job: Job
}

export interface DocumentPreview {
  document_id: string
  filename: string
  content_type: string
  kind: 'text' | 'pdf' | 'unsupported'
  text: string | null
  truncated: boolean
  content_url: string | null
  download_url: string
  message: string | null
}

export interface TextDocumentCreate {
  title: string
  text: string
  metadata?: Record<string, unknown>
}

export interface Citation {
  document_id: string
  document_name: string
  chunk_id: string
  score: number
  snippet: string
}

export interface EntityRef {
  id: string
  name: string
  type: string
  description: string
  mentions: number
}

export interface QueryResponse {
  question: string
  answer: string
  mode: QueryMode
  engine: string
  citations: Citation[]
  entities: EntityRef[]
  latency_ms: number
  metadata: Record<string, unknown>
}

export interface GraphNode {
  id: string
  name: string
  type: string
  description: string
  degree: number
  mentions: number
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  weight: number
  description: string
}

export interface GraphResponse {
  kb_id: string
  nodes: GraphNode[]
  edges: GraphEdge[]
  total_nodes: number
  total_edges: number
  truncated: boolean
}

export interface StatsResponse {
  kb_id: string
  engine: string
  documents: number
  chunks: number
  entities: number
  relations: number
  updated_at: string | null
}

export interface GraphStoreHealth {
  configured: boolean
  status: string
  backend: string
  graph: string | null
  database: string | null
  age_version: string | null
  postgres_version: string | null
}

export interface GraphStoreStats {
  graph: string
  kb_id: string | null
  nodes: number
  edges: number
}

export interface EngineInfo {
  name: string
  description: string
  supports_graph: boolean
  supports_streaming: boolean
  is_default: boolean
  creatable?: boolean
}

export interface ReadyResponse {
  status: string
  database: string
  engine: {
    status: string
    engine: string
  }
  age: {
    status: string
    backend: string
    graph: string
    database: string
    age_version: string | null
    postgres_version: string | null
  } | null
  storage: {
    status: string
    backend: string
    root?: string | null
    endpoint?: string | null
    bucket?: string | null
    secure?: boolean | null
  } | null
}
