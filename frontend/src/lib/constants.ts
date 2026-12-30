import type { QueryMode } from '../api/types'

export type AppTab = 'overview' | 'documents' | 'query' | 'graph'

export const QUERY_MODES: Array<{ value: QueryMode; label: string; hint: string }> = [
  {
    value: 'hybrid',
    label: '混合',
    hint: '融合实体图谱与文本检索，适合大多数问题',
  },
  {
    value: 'local',
    label: '实体',
    hint: '沿着问题中的实体检索局部图谱',
  },
  {
    value: 'global',
    label: '全局',
    hint: '从整个知识库抽取核心实体与主题',
  },
  {
    value: 'naive',
    label: '朴素',
    hint: '不使用时图谱，仅按文本相关性检索',
  },
]

export const QUALITY_MODE_LABELS: Record<QueryMode, string> = {
  hybrid: '混合检索',
  local: '实体检索',
  global: '全局检索',
  naive: '朴素检索',
}

export const DOCUMENT_STATUS_LABELS: Record<string, string> = {
  pending: '等待处理',
  processing: '处理中',
  ready: '已就绪',
  failed: '处理失败',
}

export const JOB_STATUS_LABELS: Record<string, string> = {
  queued: '排队中',
  running: '运行中',
  succeeded: '已完成',
  failed: '失败',
}

export const ENTITY_TYPE_LABELS: Record<string, string> = {
  person: '人物',
  organization: '组织',
  location: '地点',
  concept: '概念',
  term: '术语',
  proper_noun: '专名',
  abbreviation: '缩写',
  work: '作品',
  idiom: '成语',
}

export const TYPE_COLORS: Record<string, string> = {
  person: '#7be0a6',
  organization: '#82baf7',
  location: '#f5c46b',
  concept: '#c6a5ff',
  term: '#ff9ebd',
  proper_noun: '#f2a65a',
  abbreviation: '#7fe3ea',
  work: '#ffd27a',
  idiom: '#b5d38a',
}

export function typeColor(type: string): string {
  return TYPE_COLORS[type] ?? '#a8b8ac'
}

export function typeLabel(type: string): string {
  return ENTITY_TYPE_LABELS[type] ?? type
}

export const ACCEPTED_EXTENSIONS = '.txt,.md,.markdown,.json,.csv,.pdf,.docx'
export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024
export const TOP_K_OPTIONS = [4, 8, 12, 20]

export const SUGGESTED_QUESTIONS = [
  '这个知识库主要讲了什么？',
  '总结一下核心实体以及它们之间的关系',
  '有哪些关键结论或重要事实？',
]

const ENGINE_DISPLAY_LABELS: Record<string, string> = {
  llamaindex: '智能增强',
  builtin: '基础模式',
}

export function engineDisplayName(engine: string): string {
  return ENGINE_DISPLAY_LABELS[engine] ?? '智能检索'
}

