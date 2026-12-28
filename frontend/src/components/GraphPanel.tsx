import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent, PointerEvent as ReactPointerEvent } from 'react'
import { createPortal } from 'react-dom'
import {
  Loader2,
  Maximize2,
  Minimize2,
  Minus,
  Network,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  X,
} from 'lucide-react'
import { api } from '../api/client'
import type { GraphResponse } from '../api/types'
import type { Notify } from '../hooks/useToasts'
import { endpointId, nodeRadius, useForceGraph } from '../hooks/useForceGraph'
import type { SimLink, SimNode } from '../hooks/useForceGraph'
import { typeColor, typeLabel } from '../lib/constants'
import { cx, errorMessage, formatNumber, truncate } from '../lib/format'
import { EmptyState } from './EmptyState'

const GRAPH_WIDTH = 960
const GRAPH_HEIGHT = 640
const LIMIT_OPTIONS = [60, 120, 200, 400]
const MIN_ZOOM = 0.4
const MAX_ZOOM = 4

interface PointerPoint {
  x: number
  y: number
}

interface PinchState {
  startDistance: number
  startZoom: number
  worldX: number
  worldY: number
}

function clampZoom(value: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Number(value.toFixed(3))))
}

function viewBoxScale(rect: DOMRect): number {
  const scale = Math.min(rect.width / GRAPH_WIDTH, rect.height / GRAPH_HEIGHT)
  return scale > 0 ? scale : 1
}

function clientToViewBox(svg: SVGSVGElement, clientX: number, clientY: number): PointerPoint {
  const rect = svg.getBoundingClientRect()
  const scale = Math.min(rect.width / GRAPH_WIDTH, rect.height / GRAPH_HEIGHT)
  if (!(scale > 0)) {
    return { x: GRAPH_WIDTH / 2, y: GRAPH_HEIGHT / 2 }
  }
  const offsetX = rect.left + (rect.width - GRAPH_WIDTH * scale) / 2
  const offsetY = rect.top + (rect.height - GRAPH_HEIGHT * scale) / 2
  return {
    x: (clientX - offsetX) / scale,
    y: (clientY - offsetY) / scale,
  }
}

interface GraphPanelProps {
  knowledgeBaseId: string
  initialEntity?: string
  notify: Notify
  onGoDocuments: () => void
}

export function GraphPanel({
  knowledgeBaseId,
  initialEntity,
  notify,
  onGoDocuments,
}: GraphPanelProps) {
  const [data, setData] = useState<GraphResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [limit, setLimit] = useState(120)
  const [filterInput, setFilterInput] = useState(initialEntity ?? '')
  const [appliedEntity, setAppliedEntity] = useState(initialEntity ?? '')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [hoveredId, setHoveredId] = useState<string | null>(null)
  const [showLabels, setShowLabels] = useState(true)
  const [showEdgeLabels, setShowEdgeLabels] = useState(true)
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null)
  const [hoveredEdgeId, setHoveredEdgeId] = useState<string | null>(null)
  const [hoveredEdgePos, setHoveredEdgePos] = useState<{ x: number; y: number } | null>(null)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [panning, setPanning] = useState(false)
  const [fullscreen, setFullscreen] = useState(false)
  const dragRef = useRef<{
    clientX: number
    clientY: number
    panX: number
    panY: number
    scale: number
  } | null>(null)
  const canvasRef = useRef<HTMLDivElement>(null)
  const pointersRef = useRef<Map<number, PointerPoint>>(new Map())
  const pinchRef = useRef<PinchState | null>(null)
  const suppressClickRef = useRef(false)
  const panRef = useRef(pan)
  const zoomRef = useRef(zoom)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const response = await api.getGraph(knowledgeBaseId, {
        limit,
        entity: appliedEntity || undefined,
      })
      setData(response)
      setSelectedId(null)
      setSelectedEdgeId(null)
    } catch (caught) {
      const message = errorMessage(caught)
      setError(message)
      setData(null)
      notify('error', message)
    } finally {
      setLoading(false)
    }
  }, [appliedEntity, knowledgeBaseId, limit, notify])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    if (!fullscreen) {
      return
    }
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setFullscreen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.body.style.overflow = previousOverflow
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [fullscreen])

  useEffect(() => {
    panRef.current = pan
  }, [pan])

  useEffect(() => {
    zoomRef.current = zoom
  }, [zoom])

  const { nodes, links } = useForceGraph(data, GRAPH_WIDTH, GRAPH_HEIGHT)

  const nodeById = useMemo(() => {
    const map = new Map<string, SimNode>()
    for (const node of nodes) {
      map.set(node.id, node)
    }
    return map
  }, [nodes])

  const selectedNode = useMemo(
    () => (selectedId ? (nodeById.get(selectedId) ?? null) : null),
    [nodeById, selectedId],
  )

  const selectedEdge = useMemo(
    () => (selectedEdgeId ? (links.find((link) => link.id === selectedEdgeId) ?? null) : null),
    [links, selectedEdgeId],
  )

  const selectedEdgeEndpoints = useMemo(() => {
    if (!selectedEdge) {
      return null
    }
    const source = nodeById.get(endpointId(selectedEdge.source))
    const target = nodeById.get(endpointId(selectedEdge.target))
    return source && target ? { source, target } : null
  }, [nodeById, selectedEdge])

  const hoveredEdge = useMemo(
    () => (hoveredEdgeId ? (links.find((link) => link.id === hoveredEdgeId) ?? null) : null),
    [hoveredEdgeId, links],
  )

  const hoveredEdgeEndpoints = useMemo(() => {
    if (!hoveredEdge) {
      return null
    }
    const source = nodeById.get(endpointId(hoveredEdge.source))
    const target = nodeById.get(endpointId(hoveredEdge.target))
    return source && target ? { source, target } : null
  }, [hoveredEdge, nodeById])

  const moveEdgeTooltip = (clientX: number, clientY: number) => {
    const canvas = canvasRef.current
    if (!canvas) {
      return
    }
    const rect = canvas.getBoundingClientRect()
    const halfWidth = Math.min(170, Math.max(80, rect.width / 2 - 8))
    setHoveredEdgePos({
      x: Math.min(Math.max(clientX - rect.left, halfWidth), rect.width - halfWidth),
      y: Math.min(Math.max(clientY - rect.top, 112), Math.max(112, rect.height - 12)),
    })
  }

  const neighborIds = useMemo(() => {
    const result = new Set<string>()
    if (!selectedId) {
      return result
    }
    for (const link of links) {
      const source = endpointId(link.source)
      const target = endpointId(link.target)
      if (source === selectedId) {
        result.add(target)
      }
      if (target === selectedId) {
        result.add(source)
      }
    }
    return result
  }, [links, selectedId])

  const selectedRelations = useMemo(() => {
    if (!selectedId) {
      return []
    }
    const relations: Array<{ link: SimLink; neighbor: SimNode }> = []
    for (const link of links) {
      const source = endpointId(link.source)
      const target = endpointId(link.target)
      if (source !== selectedId && target !== selectedId) {
        continue
      }
      const neighbor = nodeById.get(source === selectedId ? target : source)
      if (neighbor) {
        relations.push({ link, neighbor })
      }
    }
    return relations.sort((first, second) => (second.link.weight ?? 0) - (first.link.weight ?? 0))
  }, [links, nodeById, selectedId])

  const labelEdgeIds = useMemo(() => {
    const ids = new Set<string>()
    if (selectedEdgeId) {
      ids.add(selectedEdgeId)
    }
    if (hoveredEdgeId) {
      ids.add(hoveredEdgeId)
    }
    if (selectedId) {
      const incident = links
        .filter((link) => {
          const source = endpointId(link.source)
          const target = endpointId(link.target)
          return source === selectedId || target === selectedId
        })
        .sort((first, second) => (second.weight ?? 0) - (first.weight ?? 0))
      for (const link of incident.slice(0, 10)) {
        ids.add(link.id)
      }
    }
    if (showEdgeLabels && !selectedId && !selectedEdgeId) {
      const strongest = [...links]
        .sort((first, second) => (second.weight ?? 0) - (first.weight ?? 0))
        .slice(0, 12)
      for (const link of strongest) {
        ids.add(link.id)
      }
    }
    return ids
  }, [hoveredEdgeId, links, selectedEdgeId, selectedId, showEdgeLabels])

  const types = useMemo(
    () => Array.from(new Set((data?.nodes ?? []).map((node) => node.type))),
    [data],
  )

  const submitFilter = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const next = filterInput.trim()
    setPan({ x: 0, y: 0 })
    setZoom(1)
    if (next === appliedEntity) {
      void load()
    } else {
      setAppliedEntity(next)
    }
  }

  const clearFilter = () => {
    setFilterInput('')
    if (appliedEntity) {
      setAppliedEntity('')
    }
  }

  const changeZoom = (delta: number) => {
    setZoom((current) => clampZoom(current + delta))
  }

  const resetView = () => {
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }

  const toggleFullscreen = () => {
    setFullscreen((current) => !current)
  }

  const onPointerDown = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (event.pointerType === 'mouse' && event.button !== 0) {
      return
    }
    if (pointersRef.current.size === 0) {
      suppressClickRef.current = false
    }
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY })

    if (pointersRef.current.size === 1) {
      const rect = event.currentTarget.getBoundingClientRect()
      dragRef.current = {
        clientX: event.clientX,
        clientY: event.clientY,
        panX: panRef.current.x,
        panY: panRef.current.y,
        scale: viewBoxScale(rect),
      }
      pinchRef.current = null
      setPanning(true)
      return
    }

    if (pointersRef.current.size === 2) {
      const [first, second] = Array.from(pointersRef.current.values())
      const midpoint = clientToViewBox(
        event.currentTarget,
        (first.x + second.x) / 2,
        (first.y + second.y) / 2,
      )
      const startZoom = zoomRef.current
      const startPan = panRef.current
      pinchRef.current = {
        startDistance: Math.hypot(first.x - second.x, first.y - second.y) || 1,
        startZoom,
        worldX: GRAPH_WIDTH / 2 + (midpoint.x - startPan.x - GRAPH_WIDTH / 2) / startZoom,
        worldY: GRAPH_HEIGHT / 2 + (midpoint.y - startPan.y - GRAPH_HEIGHT / 2) / startZoom,
      }
      dragRef.current = null
      setPanning(true)
    }
  }

  const onPointerMove = (event: ReactPointerEvent<SVGSVGElement>) => {
    const pointer = pointersRef.current.get(event.pointerId)
    if (!pointer) {
      return
    }
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY })

    if (pointersRef.current.size >= 2) {
      const pinch = pinchRef.current
      if (!pinch) {
        return
      }
      const [first, second] = Array.from(pointersRef.current.values())
      const distance = Math.hypot(first.x - second.x, first.y - second.y)
      if (distance <= 0) {
        return
      }
      const midpoint = clientToViewBox(
        event.currentTarget,
        (first.x + second.x) / 2,
        (first.y + second.y) / 2,
      )
      const nextZoom = clampZoom(pinch.startZoom * (distance / pinch.startDistance))
      const centerX = GRAPH_WIDTH / 2
      const centerY = GRAPH_HEIGHT / 2
      setZoom(nextZoom)
      setPan({
        x: midpoint.x - centerX - nextZoom * (pinch.worldX - centerX),
        y: midpoint.y - centerY - nextZoom * (pinch.worldY - centerY),
      })
      suppressClickRef.current = true
      return
    }

    const drag = dragRef.current
    if (!drag) {
      return
    }
    const deltaX = event.clientX - drag.clientX
    const deltaY = event.clientY - drag.clientY
    if (Math.abs(deltaX) > 3 || Math.abs(deltaY) > 3) {
      suppressClickRef.current = true
    }
    setPan({
      x: drag.panX + deltaX / drag.scale,
      y: drag.panY + deltaY / drag.scale,
    })
  }

  const onPointerUp = (event: ReactPointerEvent<SVGSVGElement>) => {
    if (!pointersRef.current.has(event.pointerId)) {
      return
    }
    pointersRef.current.delete(event.pointerId)

    if (pointersRef.current.size === 0) {
      dragRef.current = null
      pinchRef.current = null
      setPanning(false)
      return
    }

    if (pointersRef.current.size === 1) {
      const [remaining] = Array.from(pointersRef.current.values())
      dragRef.current = {
        clientX: remaining.x,
        clientY: remaining.y,
        panX: panRef.current.x,
        panY: panRef.current.y,
        scale: viewBoxScale(event.currentTarget.getBoundingClientRect()),
      }
      pinchRef.current = null
    }
  }

  const labelVisible = (node: SimNode) =>
    showLabels &&
    (nodes.length <= 60 ||
      node.id === selectedId ||
      neighborIds.has(node.id) ||
      node.id === hoveredId ||
      node.degree >= 3)

  const hasGraph = Boolean(data && data.nodes.length > 0)
  const displayedNodeCount = appliedEntity ? (data?.nodes.length ?? 0) : (data?.total_nodes ?? 0)
  const displayedEdgeCount = appliedEntity ? (data?.edges.length ?? 0) : (data?.total_edges ?? 0)
  const showTruncated = Boolean(data?.truncated) && !appliedEntity

  const panel = (
    <section className={cx('graph-panel', fullscreen && 'fullscreen')}>
      <div className="graph-toolbar">
        <form className="graph-filter" onSubmit={submitFilter}>
          <Search size={15} />
          <input
            value={filterInput}
            onChange={(event) => setFilterInput(event.target.value)}
            placeholder="聚焦实体，例如：张伟"
            maxLength={128}
            aria-label="按实体筛选"
          />
          {appliedEntity ? (
            <button
              type="button"
              className="icon-button tiny"
              onClick={clearFilter}
              aria-label="清除筛选"
              title="清除筛选"
            >
              <X size={14} />
            </button>
          ) : null}
          <button type="submit" className="button small primary">
            聚焦
          </button>
        </form>

        <div className="graph-toolbar-right">
          <label className="select-inline">
            节点数
            <select
              value={limit}
              onChange={(event) => {
                setLimit(Number(event.target.value))
                setSelectedId(null)
              }}
              aria-label="图谱节点数量"
            >
              {LIMIT_OPTIONS.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className={cx('button small ghost', !showLabels && 'is-muted')}
            onClick={() => setShowLabels((current) => !current)}
          >
            {showLabels ? '隐藏标签' : '显示标签'}
          </button>
          <button
            type="button"
            className={cx('button small ghost', !showEdgeLabels && 'is-muted')}
            onClick={() => setShowEdgeLabels((current) => !current)}
          >
            {showEdgeLabels ? '隐藏关系' : '显示关系'}
          </button>
          <button
            type="button"
            className="button small ghost"
            onClick={() => void load()}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'spin' : ''} />
            刷新
          </button>
          <button
            type="button"
            className="button small ghost"
            onClick={toggleFullscreen}
            title={fullscreen ? '退出全屏' : '全屏观看'}
            aria-label={fullscreen ? '退出全屏' : '全屏观看'}
          >
            {fullscreen ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
            {fullscreen ? '退出全屏' : '全屏'}
          </button>
        </div>
      </div>

      <div className="graph-body">
        <div ref={canvasRef} className={cx('graph-canvas-wrap', panning && 'panning')}>
          {error ? (
            <div className="graph-state">
              <EmptyState
                icon={<Network size={28} />}
                title="加载图谱失败"
                description={error}
                action={
                  <button type="button" className="button primary" onClick={() => void load()}>
                    <RefreshCw size={15} />
                    重试
                  </button>
                }
              />
            </div>
          ) : loading && !data ? (
            <div className="graph-state">
              <Loader2 size={22} className="spin" />
              <span>正在加载图谱…</span>
            </div>
          ) : hasGraph ? (
            <>
              <svg
                className="graph-svg"
                viewBox={`0 0 ${GRAPH_WIDTH} ${GRAPH_HEIGHT}`}
                role="img"
                aria-label="知识图谱"
                onPointerDownCapture={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={onPointerUp}
                onPointerCancel={onPointerUp}
                onClick={(event) => {
                  if (suppressClickRef.current) {
                    suppressClickRef.current = false
                    return
                  }
                  if (event.target === event.currentTarget) {
                    setSelectedId(null)
                    setSelectedEdgeId(null)
                  }
                }}
              >
                <g
                  transform={`translate(${pan.x} ${pan.y}) translate(${GRAPH_WIDTH / 2} ${
                    GRAPH_HEIGHT / 2
                  }) scale(${zoom}) translate(${-GRAPH_WIDTH / 2} ${-GRAPH_HEIGHT / 2})`}
                >
                  {links.map((link) => {
                    const source = nodeById.get(endpointId(link.source))
                    const target = nodeById.get(endpointId(link.target))
                    if (!source || !target) {
                      return null
                    }
                    const activeNodeId = selectedId ?? hoveredId
                    const incident =
                      activeNodeId !== null && (source.id === activeNodeId || target.id === activeNodeId)
                    const edgeSelected = link.id === selectedEdgeId
                    const edgeHovered = link.id === hoveredEdgeId
                    const highlighted = incident || edgeSelected || edgeHovered
                    const hasFocus =
                      selectedId !== null ||
                      hoveredId !== null ||
                      selectedEdgeId !== null ||
                      hoveredEdgeId !== null
                    return (
                      <g key={link.id} className={cx('graph-edge-group', highlighted && 'highlighted')}>
                        <line
                          x1={source.x ?? 0}
                          y1={source.y ?? 0}
                          x2={target.x ?? 0}
                          y2={target.y ?? 0}
                          className={cx(
                            'graph-edge',
                            highlighted && 'highlighted',
                            edgeSelected && 'selected',
                          )}
                          strokeWidth={0.9 + Math.min(3.4, (link.weight ?? 1) * 0.55)}
                          opacity={hasFocus && !highlighted ? 0.1 : 0.6}
                        >
                          <title>{link.description || '关系'}</title>
                        </line>
                        <line
                          x1={source.x ?? 0}
                          y1={source.y ?? 0}
                          x2={target.x ?? 0}
                          y2={target.y ?? 0}
                          className="graph-edge-hit"
                          onPointerEnter={(event) => {
                            setHoveredEdgeId(link.id)
                            moveEdgeTooltip(event.clientX, event.clientY)
                          }}
                          onPointerMove={(event) => moveEdgeTooltip(event.clientX, event.clientY)}
                          onPointerLeave={() => {
                            setHoveredEdgeId((current) => (current === link.id ? null : current))
                            setHoveredEdgePos(null)
                          }}
                          onClick={(event) => {
                            event.stopPropagation()
                            if (suppressClickRef.current) {
                              suppressClickRef.current = false
                              return
                            }
                            setSelectedEdgeId(link.id)
                            setSelectedId(null)
                          }}
                        />
                      </g>
                    )
                  })}

                  {links.map((link) => {
                    if (!labelEdgeIds.has(link.id)) {
                      return null
                    }
                    const source = nodeById.get(endpointId(link.source))
                    const target = nodeById.get(endpointId(link.target))
                    if (!source || !target) {
                      return null
                    }
                    const isExpanded =
                      link.id === selectedEdgeId ||
                      link.id === hoveredEdgeId ||
                      (selectedId !== null &&
                        (source.id === selectedId || target.id === selectedId))
                    const rawDescription = (link.description || '').replace(/\s+/g, ' ').trim()
                    const label = isExpanded && rawDescription
                      ? truncate(rawDescription, 18)
                      : `共现 ×${formatNumber(link.weight ?? 1)}`
                    const labelWidth = Math.max(40, label.length * 9.5 + 18)
                    const midX = ((source.x ?? 0) + (target.x ?? 0)) / 2
                    const midY = ((source.y ?? 0) + (target.y ?? 0)) / 2
                    return (
                      <g
                        key={`label-${link.id}`}
                        className={cx('graph-edge-label', isExpanded && 'expanded')}
                        transform={`translate(${midX} ${midY})`}
                      >
                        <rect x={-labelWidth / 2} y={-10} width={labelWidth} height={20} rx={10} />
                        <text textAnchor="middle" y={3.5}>
                          {label}
                        </text>
                      </g>
                    )
                  })}

                  {nodes.map((node) => {
                    const radius = nodeRadius(node)
                    const selected = node.id === selectedId
                    const neighbor = neighborIds.has(node.id)
                    const dimmed = selectedId !== null && !selected && !neighbor
                    return (
                      <g
                        key={node.id}
                        className={cx(
                          'graph-node',
                          selected && 'selected',
                          neighbor && 'neighbor',
                          dimmed && 'dimmed',
                        )}
                        transform={`translate(${node.x ?? 0} ${node.y ?? 0})`}
                        onPointerDown={(event) => event.stopPropagation()}
                        onClick={(event) => {
                          event.stopPropagation()
                          if (suppressClickRef.current) {
                            suppressClickRef.current = false
                            return
                          }
                          setSelectedId(node.id)
                          setSelectedEdgeId(null)
                        }}
                        onPointerEnter={() => setHoveredId(node.id)}
                        onPointerLeave={() => setHoveredId(null)}
                      >
                        {selected ? <circle r={radius + 7} className="node-ring" /> : null}
                        <circle r={radius} fill={typeColor(node.type)} className="node-dot" />
                        {labelVisible(node) ? (
                          <text y={radius + 15} className="node-label">
                            {truncate(node.name, 14)}
                          </text>
                        ) : null}
                        <title>
                          {node.name}
                          {node.description ? `\n${node.description}` : ''}
                        </title>
                      </g>
                    )
                  })}
                </g>
              </svg>

              {hoveredEdge && hoveredEdgeEndpoints && hoveredEdgePos ? (
                <div
                  className="graph-edge-tooltip"
                  style={{ left: hoveredEdgePos.x, top: hoveredEdgePos.y }}
                  role="tooltip"
                >
                  <div className="graph-edge-tooltip-title">
                    <span>{hoveredEdgeEndpoints.source.name}</span>
                    <span className="graph-edge-tooltip-arrow">↔</span>
                    <span>{hoveredEdgeEndpoints.target.name}</span>
                  </div>
                  <div className="graph-edge-tooltip-meta">
                    共现关系 · 权重 ×{formatNumber(hoveredEdge.weight ?? 1)}
                  </div>
                  <div className="graph-edge-tooltip-desc">
                    {(hoveredEdge.description || '').replace(/\s+/g, ' ').trim() ||
                      '两个实体在同一文本片段中被共同提及。'}
                  </div>
                </div>
              ) : null}

              <div className="graph-overlay graph-overlay-top">
                <span>
                  <i className="legend-dot" />
                  {formatNumber(displayedNodeCount)} 节点
                </span>
                <span>
                  <i className="legend-line" />
                  {formatNumber(displayedEdgeCount)} 关系
                </span>
                {showTruncated ? <span className="graph-truncated">已截断显示</span> : null}
              </div>

              <div className="graph-zoom">
                <button type="button" onClick={() => changeZoom(0.15)} aria-label="放大" title="放大">
                  <Plus size={15} />
                </button>
                <span>{Math.round(zoom * 100)}%</span>
                <button type="button" onClick={() => changeZoom(-0.15)} aria-label="缩小" title="缩小">
                  <Minus size={15} />
                </button>
                <button type="button" onClick={resetView} aria-label="重置视图" title="重置视图">
                  <RotateCcw size={14} />
                </button>
              </div>

              <div className="graph-touch-hint">双指缩放 · 拖动平移</div>

              {loading ? (
                <div className="graph-refreshing">
                  <Loader2 size={18} className="spin" />
                </div>
              ) : null}
            </>
          ) : (
            <div className="graph-state">
              <EmptyState
                icon={<Network size={30} />}
                title={appliedEntity ? '没有找到匹配的实体' : '图谱还没有数据'}
                description={
                  appliedEntity
                    ? `没有找到包含「${appliedEntity}」的实体，试试其他关键词。`
                    : '导入文档并等待索引完成后，实体和关系会出现在这里。'
                }
                action={
                  appliedEntity ? (
                    <button type="button" className="button ghost" onClick={clearFilter}>
                      <X size={14} />
                      清除筛选
                    </button>
                  ) : (
                    <button type="button" className="button primary" onClick={onGoDocuments}>
                      <Network size={15} />
                      去导入文档
                    </button>
                  )
                }
              />
            </div>
          )}
        </div>

        <aside className="graph-side">
          <div className="graph-side-card">
            {selectedEdge && selectedEdgeEndpoints ? (
              <>
                <span className="eyebrow">Relationship</span>
                <h3 className="relation-title">
                  {selectedEdgeEndpoints.source.name}
                  <span className="relation-arrow">↔</span>
                  {selectedEdgeEndpoints.target.name}
                </h3>
                <span className="node-type-label">
                  <i className="relation-dot" />
                  共现关系 · 共同提及
                </span>
                <p className="node-description">
                  {(selectedEdge.description || '').replace(/\s+/g, ' ').trim() ||
                    '两个实体在同一文本片段中被共同提及。'}
                </p>
                <div className="node-metrics">
                  <div>
                    <strong>{formatNumber(selectedEdge.weight ?? 0)}</strong>
                    <span>关系权重</span>
                  </div>
                  <div>
                    <strong>共现</strong>
                    <span>关系类型</span>
                  </div>
                </div>
                <div className="neighbor-block">
                  <h4>跳转到实体</h4>
                  <div className="relation-actions">
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedId(selectedEdgeEndpoints.source.id)
                        setSelectedEdgeId(null)
                      }}
                    >
                      <i style={{ background: typeColor(selectedEdgeEndpoints.source.type) }} />
                      {selectedEdgeEndpoints.source.name}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedId(selectedEdgeEndpoints.target.id)
                        setSelectedEdgeId(null)
                      }}
                    >
                      <i style={{ background: typeColor(selectedEdgeEndpoints.target.type) }} />
                      {selectedEdgeEndpoints.target.name}
                    </button>
                  </div>
                </div>
              </>
            ) : selectedNode ? (
              <>
                <span className="eyebrow">Entity</span>
                <h3>{selectedNode.name}</h3>
                <span className="node-type-label">
                  <i style={{ background: typeColor(selectedNode.type) }} />
                  {typeLabel(selectedNode.type)} · {selectedNode.type}
                </span>
                <p className="node-description">{selectedNode.description || '暂无描述'}</p>
                <div className="node-metrics">
                  <div>
                    <strong>{selectedNode.degree}</strong>
                    <span>连接数</span>
                  </div>
                  <div>
                    <strong>{selectedNode.mentions}</strong>
                    <span>提及次数</span>
                  </div>
                </div>
                {selectedRelations.length > 0 ? (
                  <div className="neighbor-block">
                    <h4>关联实体与关系 · {selectedRelations.length}</h4>
                    <div className="relation-list">
                      {selectedRelations.slice(0, 16).map(({ link, neighbor }) => (
                        <button
                          type="button"
                          key={link.id}
                          className="relation-item"
                          onClick={() => setSelectedId(neighbor.id)}
                        >
                          <span className="relation-item-head">
                            <i style={{ background: typeColor(neighbor.type) }} />
                            <strong>{neighbor.name}</strong>
                            <em>×{formatNumber(link.weight ?? 1)}</em>
                          </span>
                          <span className="relation-item-desc">
                            {truncate((link.description || '').replace(/\s+/g, ' ').trim(), 40) || '共现关系'}
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                ) : null}
              </>
            ) : (
              <div className="graph-side-empty">
                <Network size={20} />
                <h3>节点与关系</h3>
                <p>点击节点查看关联实体与关系，点击连线查看关系详情。</p>
              </div>
            )}
          </div>

          <div className="graph-side-card">
            <div className="graph-side-head">
              <span>实体类型</span>
              <span>{types.length}</span>
            </div>
            <div className="graph-legend">
              {types.length > 0 ? (
                types.map((type) => (
                  <span key={type}>
                    <i style={{ background: typeColor(type) }} />
                    {typeLabel(type)}
                  </span>
                ))
              ) : (
                <em>暂无</em>
              )}
            </div>
          </div>
        </aside>
      </div>
    </section>
  )

  return fullscreen ? createPortal(panel, document.body) : panel
}
