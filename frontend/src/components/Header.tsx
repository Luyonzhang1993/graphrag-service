import {
  Clock,
  Database,
  FileText,
  LayoutDashboard,
  Menu,
  MessageSquare,
  Network,
  Plus,
  RefreshCw,
  Settings,
  Sparkles,
  Trash2,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import type { KnowledgeBase, ReadyResponse } from '../api/types'
import { engineDisplayName } from '../lib/constants'
import type { AppTab } from '../lib/constants'
import { cx, formatDateTime } from '../lib/format'

interface TabItem {
  value: AppTab
  label: string
  icon: LucideIcon
}

const TAB_ITEMS: TabItem[] = [
  { value: 'overview', label: '概览', icon: LayoutDashboard },
  { value: 'documents', label: '文档', icon: FileText },
  { value: 'query', label: '问答', icon: MessageSquare },
  { value: 'graph', label: '图谱', icon: Network },
]

interface HeaderProps {
  knowledgeBase: KnowledgeBase | null
  activeTab: AppTab
  ready: ReadyResponse | null
  refreshing: boolean
  onTabChange: (tab: AppTab) => void
  onRefresh: () => void
  onDelete: () => void
  onOpenSettings: () => void
  onOpenCreate: () => void
  onOpenSidebar: () => void
}

export function Header({
  knowledgeBase,
  activeTab,
  ready,
  refreshing,
  onTabChange,
  onRefresh,
  onDelete,
  onOpenSettings,
  onOpenCreate,
  onOpenSidebar,
}: HeaderProps) {
  const online = ready?.status === 'ready'
  const compact = Boolean(knowledgeBase) && activeTab === 'graph'

  return (
    <header className={cx('kb-header', compact && 'kb-header-compact')}>
      <div className="header-top">
        <button type="button" className="icon-button mobile-menu" onClick={onOpenSidebar} aria-label="打开侧边栏">
          <Menu size={19} />
        </button>
        <div className="breadcrumb">
          <span>知识库</span>
          <span className="breadcrumb-separator">/</span>
          <span className="breadcrumb-current">{knowledgeBase?.name ?? '未选择'}</span>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="icon-button"
            onClick={onRefresh}
            aria-label="刷新"
            title="刷新知识库与连接状态"
          >
            <RefreshCw size={17} className={refreshing ? 'spin' : ''} />
          </button>
          <button type="button" className="icon-button" onClick={onOpenSettings} aria-label="连接设置" title="连接设置">
            <Settings size={17} />
          </button>
          {knowledgeBase ? (
            <button
              type="button"
              className="icon-button danger"
              onClick={onDelete}
              aria-label="删除知识库"
              title="删除知识库"
            >
              <Trash2 size={17} />
            </button>
          ) : null}
        </div>
      </div>

      {knowledgeBase && !compact ? (
        <div className="kb-hero">
          <span className="hero-badge">
            <Sparkles size={13} />
            AI Knowledge Engine
          </span>
          <div className="kb-title-row">
            <h1>{knowledgeBase.name}</h1>
            <span className="engine-tag">
              <Database size={13} />
              {engineDisplayName(knowledgeBase.engine)}
            </span>
          </div>
          <p className="kb-description">
            {knowledgeBase.description || '暂无描述，导入文档后开始构建可检索的图谱知识库。'}
          </p>
          <div className="kb-meta">
            <span>
              <FileText size={14} />
              {knowledgeBase.document_count} 篇文档
            </span>
            <span>
              <Clock size={14} />
              创建于 {formatDateTime(knowledgeBase.created_at)}
            </span>
            <span className={cx('kb-meta-status', online ? 'online' : 'offline')}>
              <span className="status-dot" />
              {online ? '服务在线' : '服务离线'}
            </span>
          </div>
        </div>
      ) : !knowledgeBase ? (
        <div className="kb-hero kb-hero-empty">
          <h1>选择或创建一个知识库</h1>
          <p className="kb-description">导入你的文档，构建可以检索、追问和探索的知识图谱。</p>
          <button type="button" className="button primary" onClick={onOpenCreate}>
            <Plus size={16} />
            新建知识库
          </button>
        </div>
      ) : null}

      {knowledgeBase ? (
        <nav className="tabs" aria-label="知识库功能">
          {TAB_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <button
                type="button"
                key={item.value}
                className={cx('tab', activeTab === item.value && 'active')}
                onClick={() => onTabChange(item.value)}
              >
                <Icon size={16} />
                {item.label}
                {item.value === 'documents' ? <span className="tab-count">{knowledgeBase.document_count}</span> : null}
              </button>
            )
          })}
        </nav>
      ) : null}
    </header>
  )
}

