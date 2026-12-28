import { useEffect, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Download, FileText, Loader2 } from 'lucide-react'
import { api } from '../api/client'
import type { DocumentItem, DocumentPreview } from '../api/types'
import type { Notify } from '../hooks/useToasts'
import { saveBlob } from '../lib/download'
import { errorMessage, fileExtension, formatBytes } from '../lib/format'
import { Modal } from './Modal'

interface DocumentPreviewModalProps {
  open: boolean
  document: DocumentItem | null
  onClose: () => void
  notify: Notify
}

export function DocumentPreviewModal({
  open,
  document,
  onClose,
  notify,
}: DocumentPreviewModalProps) {
  const [preview, setPreview] = useState<DocumentPreview | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [pdfUrl, setPdfUrl] = useState<string | null>(null)
  const [downloading, setDownloading] = useState(false)
  const documentId = document?.id ?? null
  const extension = document ? fileExtension(document.filename) : ''
  const isMarkdown = extension === 'md' || extension === 'markdown'

  useEffect(() => {
    if (!open || !documentId) {
      return
    }
    let cancelled = false
    let objectUrl: string | null = null
    setLoading(true)
    setError(null)
    setPreview(null)
    setPdfUrl(null)

    const load = async () => {
      try {
        const result = await api.getDocumentPreview(documentId)
        if (cancelled) {
          return
        }
        setPreview(result)
        if (result.kind === 'pdf') {
          const blob = await api.getDocumentContent(documentId)
          if (cancelled) {
            return
          }
          objectUrl = URL.createObjectURL(blob)
          setPdfUrl(objectUrl)
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorMessage(caught))
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }

    void load()
    return () => {
      cancelled = true
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl)
      }
    }
  }, [open, documentId])

  const handleDownload = async () => {
    if (!document) {
      return
    }
    setDownloading(true)
    try {
      const blob = await api.downloadDocument(document.id)
      saveBlob(blob, document.filename)
      notify('success', '已开始下载')
    } catch (caught) {
      notify('error', errorMessage(caught))
    } finally {
      setDownloading(false)
    }
  }

  return (
    <Modal
      open={open}
      title={document?.filename ?? '文档预览'}
      subtitle={
        document
          ? `${formatBytes(document.size_bytes)} · ${document.content_type || '未知类型'}`
          : undefined
      }
      onClose={onClose}
      size="xl"
      footer={
        <>
          <button type="button" className="button ghost" onClick={onClose}>
            关闭
          </button>
          <button
            type="button"
            className="button primary"
            onClick={() => void handleDownload()}
            disabled={!document || downloading}
          >
            {downloading ? <Loader2 size={15} className="spin" /> : <Download size={15} />}
            下载原文件
          </button>
        </>
      }
    >
      <div className="preview-body">
        {loading ? (
          <div className="preview-loading">
            <Loader2 size={22} className="spin" />
            <span>正在加载预览…</span>
          </div>
        ) : error ? (
          <div className="preview-error">{error}</div>
        ) : preview ? (
          preview.kind === 'text' ? (
            <>
              {isMarkdown ? (
                <div className="markdown-body">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{preview.text ?? ''}</ReactMarkdown>
                </div>
              ) : (
                <pre className="preview-text">{preview.text ?? ''}</pre>
              )}
              {extension === 'docx' ? (
                <p className="preview-note">DOCX 以服务端提取的文本方式预览，排版可能与原文件不同。</p>
              ) : null}
              {preview.truncated ? (
                <p className="preview-note">
                  内容过长，仅显示前 {(preview.text?.length ?? 0).toLocaleString('zh-CN')} 个字符，完整内容请下载原文件。
                </p>
              ) : null}
            </>
          ) : preview.kind === 'pdf' ? (
            pdfUrl ? (
              <iframe
                className="preview-iframe"
                src={pdfUrl}
                title={document?.filename ?? 'PDF 预览'}
              />
            ) : (
              <div className="preview-loading">
                <Loader2 size={22} className="spin" />
                <span>正在加载 PDF…</span>
              </div>
            )
          ) : (
            <div className="preview-unsupported">
              <FileText size={30} />
              <p>{preview.message ?? '该格式暂不支持在线预览，请下载原文件查看。'}</p>
            </div>
          )
        ) : null}
      </div>
    </Modal>
  )
}

