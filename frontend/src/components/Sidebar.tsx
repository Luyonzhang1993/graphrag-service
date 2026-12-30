import { ChevronRight, Network, Plus, Settings } from 'lucide-react'
import type { KnowledgeBase, ReadyResponse } from '../api/types'
import { engineDisplayName } from '../lib/constants'
import { cx, monogram } from '../lib/format'

interface SidebarProps {
  knowledgeBases: KnowledgeBase[]
  selectedId: string | null
  loading: boolean
  ready: ReadyResponse | null
  healthError: string | null
  open: boolean
  onSelect: (id: string) => void
  onCreate: () => void
  onOpenSettings: () => void
  onClose: () => void
}

export function Sidebar({
  knowledgeBases,
  selectedId,
  loading,
  ready,
  healthError,
  open,
  onSelect,
  onCreate,
  onOpenSettings,
  onClose,
}: SidebarProps) {
  let statusLabel = '连接中'
  let statusDetail = '正在检查服务'
  let statusTone = 'checking'

  if (healthError) {
    statusLabel = '服务离线'
    statusDetail = healthError
    statusTone = 'offline'
  } else if (ready) {
    statusLabel = ready.status === 'ready' ? '服务在线' : '服务未就绪'
    statusDetail = ready.age?.status === 'ok' ? '知识图谱服务运行正常' : '知识图谱服务未启用'
    statusTone = ready.status === 'ready' ? 'online' : 'offline'
  }

  return (
    <aside className={cx('sidebar', open && 'open')}>
      <div className="brand">
        <div className="brand-mark">
          <Network size={20} />
        </div>
        <div className="brand-copy">
          <span className="brand-name">FileZ知识引擎</span>
          <span className="brand-sub">AI KNOWLEDGE ENGINE</span>
        </div>
      </div>

      <div className="sidebar-scroll">
        <div className="sidebar-section-head">
          <span>知识库</span>
          <span className="count-badge">{knowledgeBases.length}</span>
        </div>

        <button type="button" className="new-kb-button" onClick={onCreate}>
          <Plus size={16} />
          新建知识库
        </button>

        <div className="kb-list">
          {loading ? (
            <div className="sidebar-note">正在加载知识库…</div>
          ) : knowledgeBases.length === 0 ? (
            <div className="sidebar-empty">
              <p>还没有知识库</p>
              <span>创建第一个知识库，开始导入文档。</span>
            </div>
          ) : (
            knowledgeBases.map((knowledgeBase) => (
              <button
                type="button"
                key={knowledgeBase.id}
                className={cx('kb-item', knowledgeBase.id === selectedId && 'active')}
                onClick={() => {
                  onSelect(knowledgeBase.id)
                  onClose()
                }}
              >
                <span className="kb-monogram">{monogram(knowledgeBase.name)}</span>
                <span className="kb-item-main">
                  <span className="kb-item-name" title={knowledgeBase.name}>
                    {knowledgeBase.name}
                  </span>
                  <span className="kb-item-meta">
                    {knowledgeBase.document_count} 篇文档 · {engineDisplayName(knowledgeBase.engine)}
                  </span>
                </span>
                {knowledgeBase.id === selectedId ? <ChevronRight size={16} className="kb-item-arrow" /> : null}
              </button>
            ))
          )}
        </div>
      </div>

      <div className="sidebar-footer">
        <div className={cx('service-pill', statusTone)} title={statusDetail}>
          <span className="status-dot" />
          <div>
            <strong>{statusLabel}</strong>
            <span>{statusDetail}</span>
          </div>
        </div>
        <button type="button" className="sidebar-settings" onClick={onOpenSettings}>
          <Settings size={15} />
          连接设置
        </button>
      </div>
    </aside>
  )
}

