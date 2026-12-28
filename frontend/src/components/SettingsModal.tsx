import { useEffect, useState } from 'react'
import { CheckCircle2, Database, HardDrive, KeyRound, Loader2, Server, XCircle } from 'lucide-react'
import { api, getApiKey, setApiKey } from '../api/client'
import type { ReadyResponse } from '../api/types'
import type { Notify } from '../hooks/useToasts'
import { cx, errorMessage } from '../lib/format'
import { Modal } from './Modal'

interface SettingsModalProps {
  open: boolean
  ready: ReadyResponse | null
  onClose: () => void
  notify: Notify
}

interface TestResult {
  ok: boolean
  message: string
}

export function SettingsModal({ open, ready, onClose, notify }: SettingsModalProps) {
  const [apiKey, setApiKeyValue] = useState('')
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<TestResult | null>(null)

  useEffect(() => {
    if (!open) {
      return
    }
    setApiKeyValue(getApiKey())
    setTestResult(null)
  }, [open])

  const save = () => {
    setApiKey(apiKey.trim())
    notify('success', '连接设置已保存')
    onClose()
  }

  const test = async () => {
    setApiKey(apiKey.trim())
    setTesting(true)
    setTestResult(null)
    try {
      const result = await api.getReady()
      setTestResult({
        ok: true,
        message: `服务就绪 · 引擎 ${result.engine.engine} · ${result.age ? `AGE ${result.age.age_version ?? ''}` : '图数据库未启用'}`,
      })
    } catch (caught) {
      setTestResult({ ok: false, message: errorMessage(caught) })
    } finally {
      setTesting(false)
    }
  }

  const apiBase = import.meta.env.VITE_API_BASE_URL ?? '/api/v1'

  return (
    <Modal
      open={open}
      title="连接设置"
      subtitle="这些设置只保存在当前浏览器中。"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="button ghost" onClick={onClose}>
            取消
          </button>
          <button type="button" className="button primary" onClick={save}>
            保存设置
          </button>
        </>
      }
    >
      <div className="settings-stack">
        <div className="settings-row">
          <span className="settings-icon">
            <Server size={17} />
          </span>
          <div className="settings-copy">
            <strong>后端地址</strong>
            <span>{apiBase}</span>
          </div>
          <span className={cx('settings-status', ready?.status === 'ready' ? 'ok' : 'off')}>
            {ready?.status === 'ready' ? '在线' : '离线'}
          </span>
        </div>

        <div className="settings-row">
          <span className="settings-icon">
            <Database size={17} />
          </span>
          <div className="settings-copy">
            <strong>图数据库</strong>
            <span>
              {ready?.age
                ? `Apache AGE ${ready.age.age_version ?? ''} · PostgreSQL ${ready.age.postgres_version ?? ''}`
                : '未配置 Apache AGE'}
            </span>
          </div>
          <span className={cx('settings-status', ready?.age?.status === 'ok' ? 'ok' : 'off')}>
            {ready?.age?.status === 'ok' ? '正常' : '未启用'}
          </span>
        </div>

        <div className="settings-row">
          <span className="settings-icon">
            <HardDrive size={17} />
          </span>
          <div className="settings-copy">
            <strong>对象存储</strong>
            <span>
              {ready?.storage
                ? `${ready.storage.backend === 'minio' ? 'MinIO' : '本地'}${ready.storage.bucket ? ` · ${ready.storage.bucket}` : ready.storage.root ? ` · ${ready.storage.root}` : ''}`
                : '未配置对象存储'}
            </span>
          </div>
          <span className={cx('settings-status', ready?.storage?.status === 'ok' ? 'ok' : 'off')}>
            {ready?.storage?.status === 'ok' ? '正常' : '未启用'}
          </span>
        </div>

        <label className="field">
          <span>
            <KeyRound size={14} />
            API Key
          </span>
          <input
            type="password"
            value={apiKey}
            onChange={(event) => setApiKeyValue(event.target.value)}
            placeholder="未启用鉴权时留空"
            autoComplete="off"
          />
          <small>后端设置 RAG_API_KEY 后需要填写，请求会通过 X-API-Key 头发送。</small>
        </label>

        {testResult ? (
          <div className={cx('test-result', testResult.ok ? 'ok' : 'fail')}>
            {testResult.ok ? <CheckCircle2 size={15} /> : <XCircle size={15} />}
            {testResult.message}
          </div>
        ) : null}

        <button type="button" className="button ghost full-width" onClick={() => void test()} disabled={testing}>
          {testing ? <Loader2 size={15} className="spin" /> : null}
          {testing ? '正在测试连接…' : '测试连接'}
        </button>
      </div>
    </Modal>
  )
}
