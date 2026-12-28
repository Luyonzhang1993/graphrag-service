import { useCallback, useEffect, useMemo, useState } from 'react'
import { BookOpen, Loader2, Plus } from 'lucide-react'
import { api } from './api/client'
import type { KnowledgeBase, ReadyResponse } from './api/types'
import { ConfirmDialog } from './components/ConfirmDialog'
import { CreateKnowledgeBaseModal } from './components/CreateKnowledgeBaseModal'
import { DocumentPanel } from './components/DocumentPanel'
import { EmptyState } from './components/EmptyState'
import { GraphPanel } from './components/GraphPanel'
import { Header } from './components/Header'
import { OverviewPanel } from './components/OverviewPanel'
import { QueryPanel } from './components/QueryPanel'
import { SettingsModal } from './components/SettingsModal'
import { Sidebar } from './components/Sidebar'
import { ToastStack } from './components/ToastStack'
import { useToasts } from './hooks/useToasts'
import type { AppTab } from './lib/constants'
import { cx, errorMessage } from './lib/format'
import './styles.css'

const SELECTED_KB_STORAGE = 'graphrag_selected_kb'
const TAB_VALUES: AppTab[] = ['overview', 'documents', 'query', 'graph']

function tabFromHash(): AppTab {
  const hash = window.location.hash.replace('#', '')
  return TAB_VALUES.includes(hash as AppTab) ? (hash as AppTab) : 'overview'
}

function storedKnowledgeBaseId(): string | null {
  try {
    return window.localStorage.getItem(SELECTED_KB_STORAGE)
  } catch {
    return null
  }
}

function App() {
  const { toasts, push: notify, dismiss } = useToasts()
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [activeTab, setActiveTab] = useState<AppTab>(() => tabFromHash())
  const [createOpen, setCreateOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [ready, setReady] = useState<ReadyResponse | null>(null)
  const [healthError, setHealthError] = useState<string | null>(null)
  const [refreshing, setRefreshing] = useState(false)
  const [refreshToken, setRefreshToken] = useState(0)
  const [graphFocus, setGraphFocus] = useState<string | null>(null)

  const loadKnowledgeBases = useCallback(
    async (silent = false) => {
      if (!silent) {
        setLoading(true)
      }
      try {
        const page = await api.listKnowledgeBases(100)
        setKnowledgeBases(page.items)
        setSelectedId((current) => {
          const candidate = current ?? storedKnowledgeBaseId()
          if (candidate && page.items.some((knowledgeBase) => knowledgeBase.id === candidate)) {
            return candidate
          }
          return page.items[0]?.id ?? null
        })
      } catch (caught) {
        notify('error', errorMessage(caught))
      } finally {
        if (!silent) {
          setLoading(false)
        }
      }
    },
    [notify],
  )

  const refreshReady = useCallback(async () => {
    try {
      const response = await api.getReady()
      setReady(response)
      setHealthError(null)
    } catch (caught) {
      setReady(null)
      setHealthError(errorMessage(caught))
    }
  }, [])

  useEffect(() => {
    void loadKnowledgeBases()
    void refreshReady()
    const timer = window.setInterval(() => {
      void refreshReady()
    }, 20_000)
    return () => window.clearInterval(timer)
  }, [loadKnowledgeBases, refreshReady])

  useEffect(() => {
    if (!selectedId) {
      return
    }
    try {
      window.localStorage.setItem(SELECTED_KB_STORAGE, selectedId)
    } catch {
      // 忽略本地存储不可用
    }
  }, [selectedId])

  useEffect(() => {
    const onHashChange = () => {
      setActiveTab(tabFromHash())
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  useEffect(() => {
    const target = `#${activeTab}`
    if (window.location.hash !== target) {
      window.history.replaceState(null, '', target)
    }
  }, [activeTab])

  const selectedKnowledgeBase = useMemo(
    () => knowledgeBases.find((knowledgeBase) => knowledgeBase.id === selectedId) ?? null,
    [knowledgeBases, selectedId],
  )

  useEffect(() => {
    document.title = selectedKnowledgeBase
      ? `${selectedKnowledgeBase.name} · FileZ知识引擎`
      : 'FileZ知识引擎'
  }, [selectedKnowledgeBase])

  const changeTab = (tab: AppTab) => {
    setActiveTab(tab)
    if (tab !== 'graph') {
      setGraphFocus(null)
    }
  }

  const handleRefresh = async () => {
    setRefreshing(true)
    try {
      await Promise.all([loadKnowledgeBases(true), refreshReady()])
      setRefreshToken((current) => current + 1)
    } finally {
      setRefreshing(false)
    }
  }

  const handleSelectKnowledgeBase = (id: string) => {
    setSelectedId(id)
    setActiveTab('overview')
    setGraphFocus(null)
  }

  const handleCreated = (knowledgeBase: KnowledgeBase) => {
    setCreateOpen(false)
    setSelectedId(knowledgeBase.id)
    setKnowledgeBases((current) =>
      current.some((item) => item.id === knowledgeBase.id) ? current : [knowledgeBase, ...current],
    )
    setActiveTab('overview')
    setGraphFocus(null)
    notify('success', `知识库「${knowledgeBase.name}」已创建`)
    void loadKnowledgeBases(true)
  }

  const handleDeleteKnowledgeBase = async () => {
    if (!selectedKnowledgeBase) {
      return
    }
    setDeleting(true)
    try {
      await api.deleteKnowledgeBase(selectedKnowledgeBase.id)
      notify('success', `知识库「${selectedKnowledgeBase.name}」已删除`)
      setConfirmDeleteOpen(false)
      setSelectedId(null)
      setActiveTab('overview')
      setGraphFocus(null)
      await loadKnowledgeBases(true)
    } catch (caught) {
      notify('error', errorMessage(caught))
    } finally {
      setDeleting(false)
    }
  }

  const handleDataChanged = useCallback(() => {
    setRefreshToken((current) => current + 1)
    void loadKnowledgeBases(true)
  }, [loadKnowledgeBases])

  const handleExploreEntity = (entityName: string) => {
    setGraphFocus(entityName)
    setActiveTab('graph')
    setSidebarOpen(false)
  }

  return (
    <div className={cx('app-shell', sidebarOpen && 'sidebar-open')}>
      <Sidebar
        knowledgeBases={knowledgeBases}
        selectedId={selectedId}
        loading={loading}
        ready={ready}
        healthError={healthError}
        open={sidebarOpen}
        onSelect={handleSelectKnowledgeBase}
        onCreate={() => setCreateOpen(true)}
        onOpenSettings={() => setSettingsOpen(true)}
        onClose={() => setSidebarOpen(false)}
      />

      {sidebarOpen ? (
        <button
          type="button"
          className="sidebar-overlay"
          onClick={() => setSidebarOpen(false)}
          aria-label="关闭侧边栏"
        />
      ) : null}

      <main className={cx('main', selectedKnowledgeBase && activeTab === 'graph' && 'main-graph')}>
        <Header
          knowledgeBase={selectedKnowledgeBase}
          activeTab={activeTab}
          ready={ready}
          refreshing={refreshing}
          onTabChange={changeTab}
          onRefresh={() => void handleRefresh()}
          onDelete={() => setConfirmDeleteOpen(true)}
          onOpenSettings={() => setSettingsOpen(true)}
          onOpenCreate={() => setCreateOpen(true)}
          onOpenSidebar={() => setSidebarOpen(true)}
        />

        <div className={cx('tab-content', selectedKnowledgeBase && activeTab === 'graph' && 'tab-content-graph')}>
          {!selectedKnowledgeBase ? (
            loading ? (
              <div className="page-loading">
                <Loader2 size={22} className="spin" />
                <span>正在加载知识库…</span>
              </div>
            ) : (
              <div className="no-kb">
                <EmptyState
                  icon={<BookOpen size={32} />}
                  title="还没有知识库"
                  description="创建第一个知识库，导入文档，开始构建可以检索和探索的知识图谱。"
                  action={
                    <button
                      type="button"
                      className="button primary"
                      onClick={() => setCreateOpen(true)}
                    >
                      <Plus size={16} />
                      新建知识库
                    </button>
                  }
                />
              </div>
            )
          ) : (
            <>
              {activeTab === 'overview' ? (
                <OverviewPanel
                  key={selectedKnowledgeBase.id}
                  knowledgeBase={selectedKnowledgeBase}
                  ready={ready}
                  refreshToken={refreshToken}
                  onNavigate={changeTab}
                  notify={notify}
                />
              ) : null}

              {activeTab === 'documents' ? (
                <DocumentPanel
                  key={selectedKnowledgeBase.id}
                  knowledgeBase={selectedKnowledgeBase}
                  refreshToken={refreshToken}
                  onChanged={handleDataChanged}
                  notify={notify}
                />
              ) : null}

              {activeTab === 'query' ? (
                <QueryPanel
                  key={selectedKnowledgeBase.id}
                  knowledgeBase={selectedKnowledgeBase}
                  documentCount={selectedKnowledgeBase.document_count}
                  onGoDocuments={() => changeTab('documents')}
                  onExploreEntity={handleExploreEntity}
                  notify={notify}
                />
              ) : null}

              {activeTab === 'graph' ? (
                <GraphPanel
                  key={`${selectedKnowledgeBase.id}:${graphFocus ?? ''}`}
                  knowledgeBaseId={selectedKnowledgeBase.id}
                  initialEntity={graphFocus ?? undefined}
                  notify={notify}
                  onGoDocuments={() => changeTab('documents')}
                />
              ) : null}
            </>
          )}
        </div>
      </main>

      <CreateKnowledgeBaseModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={handleCreated}
      />
      <SettingsModal
        open={settingsOpen}
        ready={ready}
        onClose={() => setSettingsOpen(false)}
        notify={notify}
      />
      <ConfirmDialog
        open={confirmDeleteOpen}
        title="删除知识库"
        description={
          selectedKnowledgeBase
            ? `确定删除知识库「${selectedKnowledgeBase.name}」吗？其中的文档、索引和文件都会一并删除，无法恢复。`
            : ''
        }
        confirmLabel="删除知识库"
        danger
        loading={deleting}
        onConfirm={() => void handleDeleteKnowledgeBase()}
        onClose={() => setConfirmDeleteOpen(false)}
      />
      <ToastStack toasts={toasts} onDismiss={dismiss} />
    </div>
  )
}

export default App
