import { useCallback, useEffect, useRef, useState } from 'react'
import type { DragEvent } from 'react'
import {
  CircleDot,
  Download,
  Eye,
  FileText,
  FileUp,
  Layers,
  Loader2,
  Plus,
  RefreshCw,
  RotateCcw,
  Trash2,
  Upload,
} from 'lucide-react'
import { api } from '../api/client'
import type { DocumentItem, KnowledgeBase } from '../api/types'
import type { Notify } from '../hooks/useToasts'
import { ACCEPTED_EXTENSIONS, MAX_UPLOAD_BYTES } from '../lib/constants'
import { saveBlob } from '../lib/download'
import { cx, errorMessage, fileExtension, formatBytes, formatRelative, truncate } from '../lib/format'
import { ConfirmDialog } from './ConfirmDialog'
import { DocumentPreviewModal } from './DocumentPreviewModal'
import { EmptyState } from './EmptyState'
import { StatusBadge } from './StatusBadge'
import { TextImportModal } from './TextImportModal'

interface DocumentPanelProps {
  knowledgeBase: KnowledgeBase
  refreshToken: number
  onChanged: () => void
  notify: Notify
}

const ALLOWED = ACCEPTED_EXTENSIONS.split(',')

function fileError(file: File): string | null {
  if (file.size > MAX_UPLOAD_BYTES) {
    return '超过 20 MB 限制'
  }
  const extension = `.${fileExtension(file.name)}`
  if (!ALLOWED.includes(extension)) {
    return `不支持的文件类型 ${extension || '(无扩展名)'}`
  }
  return null
}

export function DocumentPanel({ knowledgeBase, refreshToken, onChanged, notify }: DocumentPanelProps) {
  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [uploadingFile, setUploadingFile] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const [textModalOpen, setTextModalOpen] = useState(false)
  const [confirmDocument, setConfirmDocument] = useState<DocumentItem | null>(null)
  const [previewDocument, setPreviewDocument] = useState<DocumentItem | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [busyDocumentId, setBusyDocumentId] = useState<string | null>(null)
  const [downloadingId, setDownloadingId] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const load = useCallback(
    async (silent = false) => {
      if (!silent) {
        setLoading(true)
      }
      try {
        const page = await api.listDocuments(knowledgeBase.id, { limit: 200 })
        setDocuments(page.items)
        setTotal(page.total)
      } catch (caught) {
        if (!silent) {
          notify('error', errorMessage(caught))
        }
      } finally {
        if (!silent) {
          setLoading(false)
        }
      }
    },
    [knowledgeBase.id, notify],
  )

  useEffect(() => {
    void load()
  }, [load, refreshToken])

  const hasActive = documents.some(
    (document) => document.status === 'pending' || document.status === 'processing',
  )

  useEffect(() => {
    if (!hasActive) {
      return
    }
    const timer = window.setInterval(() => {
      void load(true)
    }, 1500)
    return () => window.clearInterval(timer)
  }, [hasActive, load])

  const uploadFiles = async (files: File[]) => {
    if (!files.length || uploadingFile) {
      return
    }

    let submitted = 0
    let failed = 0
    for (const file of files) {
      const problem = fileError(file)
      if (problem) {
        notify('error', `${file.name}：${problem}`)
        failed += 1
        continue
      }
      setUploadingFile(file.name)
      try {
        await api.uploadDocument(knowledgeBase.id, file)
        submitted += 1
      } catch (caught) {
        notify('error', `${file.name}：${errorMessage(caught)}`)
        failed += 1
      }
    }
    setUploadingFile(null)

    if (submitted > 0) {
      notify('success', `已提交 ${submitted} 份文档，正在后台构建索引`)
    } else if (failed > 0 && submitted === 0) {
      notify('info', '没有文件被提交')
    }
    if (submitted > 0) {
      await load(true)
      onChanged()
    }
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setDragging(false)
    void uploadFiles(Array.from(event.dataTransfer.files))
  }

  const handleReprocess = async (document: DocumentItem) => {
    setBusyDocumentId(document.id)
    try {
      await api.reprocessDocument(document.id)
      notify('success', '已重新提交处理')
      await load(true)
    } catch (caught) {
      notify('error', errorMessage(caught))
    } finally {
      setBusyDocumentId(null)
    }
  }

  const handleDelete = async () => {
    if (!confirmDocument) {
      return
    }
    setDeleting(true)
    try {
      await api.deleteDocument(confirmDocument.id)
      setConfirmDocument(null)
      notify('success', '文档已删除')
      await load(true)
      onChanged()
    } catch (caught) {
      notify('error', errorMessage(caught))
    } finally {
      setDeleting(false)
    }
  }

  const handleDownload = async (document: DocumentItem) => {
    setDownloadingId(document.id)
    try {
      const blob = await api.downloadDocument(document.id)
      saveBlob(blob, document.filename)
      notify('success', '已开始下载')
    } catch (caught) {
      notify('error', errorMessage(caught))
    } finally {
      setDownloadingId(null)
    }
  }

  const openFilePicker = () => {
    if (!uploadingFile) {
      inputRef.current?.click()
    }
  }

  return (
    <section className="documents-panel">
      <div className="panel-head">
        <div>
          <span className="eyebrow">Sources</span>
          <h2>文档</h2>
          <p className="panel-sub">{total} 份文档 · 支持 txt / md / json / csv / pdf / docx</p>
        </div>
        <div className="panel-actions">
          <button type="button" className="button ghost" onClick={() => setTextModalOpen(true)}>
            <FileUp size={15} />
            粘贴文本
          </button>
          <button
            type="button"
            className="button ghost"
            onClick={() => void load()}
            disabled={loading}
          >
            <RefreshCw size={15} className={loading ? 'spin' : ''} />
            刷新
          </button>
        </div>
      </div>

      <div
        className={cx('dropzone', dragging && 'dragging', uploadingFile && 'uploading')}
        role="button"
        tabIndex={0}
        onClick={openFilePicker}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault()
            openFilePicker()
          }
        }}
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <input
          ref={inputRef}
          className="visually-hidden"
          type="file"
          multiple
          accept={ACCEPTED_EXTENSIONS}
          onChange={(event) => {
            const files = Array.from(event.target.files ?? [])
            event.target.value = ''
            void uploadFiles(files)
          }}
        />
        <span className="dropzone-icon">
          {uploadingFile ? <Loader2 size={21} className="spin" /> : <Upload size={21} />}
        </span>
        <span className="dropzone-copy">
          <strong>{uploadingFile ? `正在上传 ${uploadingFile}…` : '拖拽文件到这里，或点击上传'}</strong>
          <span>单个文件最大 20 MB</span>
        </span>
        <span className="dropzone-tag">{uploadingFile ? '上传中' : '选择文件'}</span>
      </div>

      {loading && documents.length === 0 ? (
        <div className="doc-list-loading">
          <div className="skeleton-row" />
          <div className="skeleton-row" />
          <div className="skeleton-row" />
        </div>
      ) : documents.length === 0 ? (
        <EmptyState
          icon={<FileText size={28} />}
          title="还没有文档"
          description="导入第一份资料，系统会在后台完成解析、分块、实体抽取和索引。"
          action={
            <button type="button" className="button primary" onClick={openFilePicker}>
              <Plus size={16} />
              导入第一份文档
            </button>
          }
        />
      ) : (
        <div className="doc-list">
          {documents.map((document) => {
            const extension = fileExtension(document.filename)
            const active = document.status === 'pending' || document.status === 'processing'
            return (
              <article className={cx('doc-row', active && 'is-active')} key={document.id}>
                <div className="doc-file">
                  <span className="file-badge">{extension ? extension.toUpperCase() : 'FILE'}</span>
                  <div className="doc-file-copy">
                    <strong title={document.filename}>{document.filename}</strong>
                    <span>
                      {formatBytes(document.size_bytes)} · {formatRelative(document.created_at)}
                    </span>
                    {document.error ? (
                      <em className="doc-error" title={document.error}>
                        {truncate(document.error, 90)}
                      </em>
                    ) : null}
                  </div>
                </div>

                <div className="doc-status-cell">
                  <StatusBadge status={document.status} />
                </div>

                <div className="doc-counts">
                  <span title={`${document.chunk_count} 个分块`}>
                    <Layers size={14} />
                    {document.chunk_count}
                  </span>
                  <span title={`${document.entity_count} 个实体`}>
                    <CircleDot size={14} />
                    {document.entity_count}
                  </span>
                </div>

                <div className="doc-actions">
                  <button
                    type="button"
                    className="icon-button small"
                    title="预览文档"
                    aria-label="预览文档"
                    onClick={() => setPreviewDocument(document)}
                  >
                    <Eye size={15} />
                  </button>
                  <button
                    type="button"
                    className="icon-button small"
                    title="下载原文件"
                    aria-label="下载文档"
                    disabled={downloadingId === document.id}
                    onClick={() => void handleDownload(document)}
                  >
                    <Download size={15} className={downloadingId === document.id ? 'spin' : ''} />
                  </button>
                  <button
                    type="button"
                    className="icon-button small"
                    title={active ? '文档正在处理中' : '重新处理'}
                    aria-label="重新处理"
                    disabled={active || busyDocumentId === document.id}
                    onClick={() => void handleReprocess(document)}
                  >
                    <RotateCcw
                      size={15}
                      className={busyDocumentId === document.id ? 'spin' : ''}
                    />
                  </button>
                  <button
                    type="button"
                    className="icon-button small danger"
                    title={active ? '文档处理中，暂时不能删除' : '删除文档'}
                    aria-label="删除文档"
                    disabled={active}
                    onClick={() => setConfirmDocument(document)}
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              </article>
            )
          })}
        </div>
      )}

      <TextImportModal
        open={textModalOpen}
        knowledgeBaseId={knowledgeBase.id}
        onClose={() => setTextModalOpen(false)}
        notify={notify}
        onCreated={() => {
          void load(true)
          onChanged()
        }}
      />

      <ConfirmDialog
        open={confirmDocument !== null}
        title="删除文档"
        description={
          confirmDocument
            ? `确定删除「${confirmDocument.filename}」吗？文档及其索引数据会一并清理，无法恢复。`
            : ''
        }
        confirmLabel="删除"
        danger
        loading={deleting}
        onConfirm={() => void handleDelete()}
        onClose={() => setConfirmDocument(null)}
      />
      <DocumentPreviewModal
        open={previewDocument !== null}
        document={previewDocument}
        onClose={() => setPreviewDocument(null)}
        notify={notify}
      />
    </section>
  )
}
