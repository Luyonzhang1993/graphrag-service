import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { FileUp, Loader2 } from 'lucide-react'
import { api } from '../api/client'
import type { Notify } from '../hooks/useToasts'
import { errorMessage } from '../lib/format'
import { Modal } from './Modal'

interface TextImportModalProps {
  open: boolean
  knowledgeBaseId: string
  onClose: () => void
  onCreated: () => void
  notify: Notify
}

export function TextImportModal({ open, knowledgeBaseId, onClose, onCreated, notify }: TextImportModalProps) {
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    setTitle('')
    setText('')
    setError(null)
  }, [open])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const content = text.trim()
    if (!content) {
      setError('请输入文本内容')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      await api.createTextDocument(knowledgeBaseId, {
        title: title.trim() || '未命名文档.txt',
        text: content,
      })
      notify('success', '已提交文本，正在后台构建索引')
      onCreated()
      onClose()
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      open={open}
      title="粘贴文本"
      subtitle="适合快速验证问答流程，提交后会像文件一样进入索引队列。"
      onClose={onClose}
      size="lg"
      footer={
        <>
          <button type="button" className="button ghost" onClick={onClose} disabled={submitting}>
            取消
          </button>
          <button type="submit" form="text-import-form" className="button primary" disabled={submitting}>
            {submitting ? <Loader2 size={15} className="spin" /> : <FileUp size={15} />}
            提交并入库
          </button>
        </>
      }
    >
      <form id="text-import-form" className="form-stack" onSubmit={submit}>
        <label className="field">
          <span>标题</span>
          <input
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder="例如：RAG 架构说明"
            maxLength={255}
            autoFocus
          />
        </label>
        <label className="field">
          <span>
            正文
            <em>{text.length.toLocaleString('zh-CN')} 字符</em>
          </span>
          <textarea
            className="text-import-area"
            value={text}
            onChange={(event) => setText(event.target.value)}
            rows={12}
            placeholder="粘贴 Markdown、纯文本或 FAQ 内容…"
            maxLength={5_000_000}
          />
        </label>
        {error ? <div className="form-error">{error}</div> : null}
      </form>
    </Modal>
  )
}

