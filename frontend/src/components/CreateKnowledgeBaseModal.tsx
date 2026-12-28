import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Loader2, Plus } from 'lucide-react'
import { api } from '../api/client'
import type { EngineInfo, KnowledgeBase } from '../api/types'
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
  const [engine, setEngine] = useState('')
  const [engines, setEngines] = useState<EngineInfo[]>([])
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    setName('')
    setDescription('')
    setEngine('llamaindex')
    setEngines([])
    setError(null)
    let cancelled = false
    api
      .getEngines()
      .then((items) => {
        if (cancelled) {
          return
        }
        const available = items.filter((item) => item.creatable !== false && item.name !== 'builtin')
        setEngines(available)
        setEngine(
          available.find((item) => item.is_default)?.name ??
            available[0]?.name ??
            'llamaindex',
        )
      })
      .catch(() => {
        if (!cancelled) {
          setEngines([])
        }
      })
    return () => {
      cancelled = true
    }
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
        engine: engine || undefined,
      })
      onCreated(knowledgeBase)
    } catch (caught) {
      setError(errorMessage(caught))
    } finally {
      setSubmitting(false)
    }
  }

  const selectedEngine = engines.find((item) => item.name === engine)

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

        <label className="field">
          <span>RAG 引擎</span>
          <select value={engine} onChange={(event) => setEngine(event.target.value)}>
            {engines.length === 0 ? <option value="llamaindex">llamaindex</option> : null}
            {engines.map((item) => (
              <option key={item.name} value={item.name}>
                {item.name}
                {item.is_default ? '（默认）' : ''}
              </option>
            ))}
          </select>
          <small>
            {selectedEngine?.description ??
              'LlamaIndex 向量检索（DashScope 嵌入 + pgvector）+ Apache AGE 图谱'}
          </small>
        </label>

        {error ? <div className="form-error">{error}</div> : null}
      </form>
    </Modal>
  )
}
