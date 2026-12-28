import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Loader2, Plus } from 'lucide-react'
import { api } from '../api/client'
import type { KnowledgeBase } from '../api/types'
import { errorMessage } from '../lib/format'
import { Modal } from './Modal'

interface CreateKnowledgeBaseModalProps {
  open: boolean
  onClose: () => void
  onCreated: (knowledgeBase: KnowledgeBase) => void
}

export function CreateKnowledgeBaseModal({ open, onClose, onCreated }: CreateKnowledgeBaseModalProps) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    setName('')
    setDescription('')
    setError(null)
  }, [open])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) {
      setError('请输入知识库名称')
      return
    }
    setSubmitting(true)
    setError(null)
    try {
      const knowledgeBase = await api.createKnowledgeBase({
        name: trimmed,
        description: description.trim(),
        engine: 'llamaindex',
      })
      onCreated(knowledgeBase)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <Modal
      open={open}
      title="新建知识库"
      subtitle="一个知识库对应一套独立的文档、索引与图谱。"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button ghost" onClick={onClose} disabled={submitting}>
            取消
          </button>
          <button type="submit" form="create-kb-form" className="button primary" disabled={submitting}>
            {submitting ? <Loader2 size={15} className="spin" /> : <Plus size={15} />}
            创建知识库
          </button>
        </>
      }
    >
      <form id="create-kb-form" className="form-stack" onSubmit={submit}>
        <label className="field">
          <span>名称</span>
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="例如：产品手册、研发规范"
            maxLength={128}
            autoFocus
          />
        </label>

        <label className="field">
          <span>描述</span>
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            rows={3}
            maxLength={2000}
            placeholder="这个知识库收录什么内容？帮助团队理解它的用途。"
          />
        </label>

        {error ? <div className="form-error">{error}</div> : null}
      </form>
    </Modal>
  )
}
