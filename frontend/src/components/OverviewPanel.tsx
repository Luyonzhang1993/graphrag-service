import { useCallback, useEffect, useState } from 'react'
import {
  ArrowRight,
  Database,
  FileText,
  FileUp,
  GitBranch,
  Layers,
  MessageSquare,
  Network,
  Plus,
} from 'lucide-react'
import { api } from '../api/client'
import type {
  DocumentItem,
  GraphStoreStats,
  KnowledgeBase,
  ReadyResponse,
  StatsResponse,
} from '../api/types'
import type { Notify } from '../hooks/useToasts'
import type { AppTab } from '../lib/constants'
import {
  cx,
  errorMessage,
  formatBytes,
  formatDateTime,
  formatNumber,
  formatRelative,
} from '../lib/format'
import { StatusBadge } from './StatusBadge'

interface OverviewPanelProps {
  knowledgeBase: KnowledgeBase
  ready: ReadyResponse | null
  refreshToken: number
  onNavigate: (tab: AppTab) => void
  notify: Notify
}

interface OverviewData {
  stats: StatsResponse
  recentDocuments: DocumentItem[]
  documentTotal: number
  ageStats: GraphStoreStats | null
}

export function OverviewPanel({
  knowledgeBase,
  ready,
  refreshToken,
  onNavigate,
  notify,
}: OverviewPanelProps) {
  const [data, setData] = useState<OverviewData | null>(null)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    try {
      const [stats, documents, ageStats] = await Promise.all([
        api.getStats(knowledgeBase.id),
        api.listDocuments(knowledgeBase.id, { limit: 5 }),
        api.getGraphStoreStats(knowledgeBase.id).catch(() => null),
      ])
      setData({
        stats,
        recentDocuments: documents.items,
        documentTotal: documents.total,
        ageStats,
      })
    } catch (caught) {
      notify('error', errorMessage(caught))
    } finally {
      setLoading(false)
    }
  }, [knowledgeBase.id, notify])

  useEffect(() => {
    setLoading(true)
    void load()
  }, [load, refreshToken])

  const metrics = [
    {
      label: '文档',
      value: data?.stats.documents ?? knowledgeBase.document_count,
      hint: '已导入的资料',
      icon: FileText,
    },
    {
      label: '分块',
      value: data?.stats.chunks ?? 0,
      hint: '检索单元',
      icon: Layers,
    },
    {
      label: '实体',
      value: data?.stats.entities ?? 0,
      hint: '图谱节点',
      icon: Network,
    },
    {
      label: '关系',
      value: data?.stats.relations ?? 0,
      hint: '图谱边',
      icon: GitBranch,
    },
  ]

  const ageReady = ready?.age?.status === 'ok'
  const storageReady = ready?.storage?.status === 'ok'

  return (
    <section className="overview-panel">
      <div className="metric-grid">
        {metrics.map((metric) => {
          const Icon = metric.icon
          return (
            <div className={cx('metric-card', loading && 'skeleton')} key={metric.label}>
              <div className="metric-icon">
                <Icon size={19} />
              </div>
              <div className="metric-copy">
                <span>{metric.label}</span>
                <strong>{loading ? '—' : formatNumber(metric.value)}</strong>
                <em>{metric.hint}</em>
              </div>
            </div>
          )
        })}
      </div>

      <div className="overview-grid">
        <div className="panel overview-main">
          <div className="panel-head">
            <div>
              <span className="eyebrow">Knowledge base</span>
              <h2>{knowledgeBase.name}</h2>
            </div>
            <span className="engine-tag">
              <Database size={13} />
              {knowledgeBase.engine}
            </span>
          </div>

          <p className="overview-description">
            {knowledgeBase.description || '这个知识库还没有描述。导入文档，开始构建你的检索与图谱资产。'}
          </p>

          <div className="overview-rows">
            <div>
              <span>创建时间</span>
              <strong>{formatDateTime(knowledgeBase.created_at)}</strong>
            </div>
            <div>
              <span>最近更新</span>
              <strong>{data?.stats.updated_at ? formatRelative(data.stats.updated_at) : '—'}</strong>
            </div>
            <div>
              <span>文档总数</span>
              <strong>{data ? formatNumber(data.documentTotal) : '—'}</strong>
            </div>
          </div>

          <div className="quick-actions">
            <button type="button" className="quick-action" onClick={() => onNavigate('documents')}>
              <span className="quick-action-icon">
                <FileUp size={18} />
              </span>
              <span>
                <strong>导入文档</strong>
                <em>上传文件或粘贴文本</em>
              </span>
              <ArrowRight size={16} />
            </button>
            <button type="button" className="quick-action" onClick={() => onNavigate('query')}>
              <span className="quick-action-icon">
                <MessageSquare size={18} />
              </span>
              <span>
                <strong>开始提问</strong>
                <em>带引用的检索问答</em>
              </span>
              <ArrowRight size={16} />
            </button>
            <button type="button" className="quick-action" onClick={() => onNavigate('graph')}>
              <span className="quick-action-icon">
                <Network size={18} />
              </span>
              <span>
                <strong>探索图谱</strong>
                <em>查看实体与关系</em>
              </span>
              <ArrowRight size={16} />
            </button>
          </div>

          <div className="recent-docs">
            <div className="panel-head small">
              <h3>最近文档</h3>
              <button type="button" className="text-button" onClick={() => onNavigate('documents')}>
                查看全部 <ArrowRight size={14} />
              </button>
            </div>
            {loading && !data ? (
              <div className="skeleton-list">
                <div className="skeleton-line" />
                <div className="skeleton-line short" />
              </div>
            ) : data && data.recentDocuments.length > 0 ? (
              <ul className="recent-list">
                {data.recentDocuments.map((document) => (
                  <li key={document.id}>
                    <span className="recent-file">
                      <FileText size={16} />
                    </span>
                    <div className="recent-file-copy">
                      <strong title={document.filename}>{document.filename}</strong>
                      <span>
                        {formatBytes(document.size_bytes)} · {formatRelative(document.created_at)}
                      </span>
                    </div>
                    <StatusBadge status={document.status} />
                  </li>
                ))}
              </ul>
            ) : (
              <div className="inline-empty">
                <FileText size={18} />
                <span>还没有导入文档。</span>
                <button type="button" className="text-button" onClick={() => onNavigate('documents')}>
                  <Plus size={14} /> 导入第一份文档
                </button>
              </div>
            )}
          </div>
        </div>

        <aside className="overview-side">
          <div className="panel">
            <div className="panel-head small">
              <h3>图数据库</h3>
              <span className={cx('status-dot', ageReady && 'online')} />
            </div>
            <div className="age-card">
              <div className="age-badge">
                <Database size={18} />
                <span>Apache AGE</span>
              </div>
              {ready?.age ? (
                <div className="age-meta">
                  <strong>{ready.age.age_version ?? '—'}</strong>
                  <span>PostgreSQL {ready.age.postgres_version ?? ''}</span>
                </div>
              ) : (
                <p className="muted">未启用图数据库，或连接信息不可用。</p>
              )}
              {data?.ageStats ? (
                <div className="age-counts">
                  <div>
                    <strong>{formatNumber(data.ageStats.nodes)}</strong>
                    <span>节点</span>
                  </div>
                  <div>
                    <strong>{formatNumber(data.ageStats.edges)}</strong>
                    <span>关系</span>
                  </div>
                </div>
              ) : null}
              {data?.ageStats &&
              (knowledgeBase.engine === 'builtin' || knowledgeBase.engine === 'llamaindex') ? (
                <p className="age-note">
                  当前 {knowledgeBase.engine} 引擎的图谱暂存于 SQLite，尚未同步到 AGE。
                </p>
              ) : null}
            </div>
          </div>

          <div className="panel">
            <div className="panel-head small">
              <h3>服务状态</h3>
            </div>
            <div className="service-list">
              <div>
                <span>数据库</span>
                <span className={cx('service-state', ready?.database === 'ok' && 'ok')}>
                  {ready?.database === 'ok' ? '正常' : '异常'}
                </span>
              </div>
              <div>
                <span>RAG 引擎</span>
                <span className={cx('service-state', ready?.engine?.status === 'ok' && 'ok')}>
                  {ready?.engine?.status === 'ok' ? ready.engine.engine : '异常'}
                </span>
              </div>
              <div>
                <span>Apache AGE</span>
                <span className={cx('service-state', ageReady && 'ok')}>
                  {ageReady ? '正常' : ready?.age ? '异常' : '未启用'}
                </span>
              </div>
              <div>
                <span>对象存储</span>
                <span className={cx('service-state', storageReady && 'ok')}>
                  {storageReady
                    ? ready?.storage?.backend === 'minio'
                      ? 'MinIO'
                      : '本地'
                    : ready?.storage
                      ? '异常'
                      : '未启用'}
                </span>
              </div>
            </div>
          </div>
        </aside>
      </div>
    </section>
  )
}
