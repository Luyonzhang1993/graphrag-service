import { useEffect, useState } from 'react'
import {
  forceCenter,
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
} from 'd3-force'
import type { SimulationLinkDatum, SimulationNodeDatum } from 'd3-force'
import type { GraphNode, GraphResponse } from '../api/types'

export interface SimNode extends GraphNode, SimulationNodeDatum {}

export interface SimLink extends SimulationLinkDatum<SimNode> {
  id: string
  weight: number
  description: string
  source: string | SimNode
  target: string | SimNode
}

export function nodeRadius(node: { degree?: number; mentions?: number }): number {
  return Math.max(6, Math.min(16, 6 + (node.degree ?? 0) * 0.7 + (node.mentions ?? 0) * 0.35))
}

export function endpointId(value: string | { id: string }): string {
  return typeof value === 'string' ? value : value.id
}

export function useForceGraph(data: GraphResponse | null, width: number, height: number) {
  const [nodes, setNodes] = useState<SimNode[]>([])
  const [links, setLinks] = useState<SimLink[]>([])

  useEffect(() => {
    if (!data || data.nodes.length === 0) {
      setNodes([])
      setLinks([])
      return
    }

    const radius = Math.min(200, 40 + data.nodes.length * 2)
    const nodeCopies: SimNode[] = data.nodes.map((node, index) => ({
      ...node,
      x: width / 2 + Math.cos(index * 2.4) * radius,
      y: height / 2 + Math.sin(index * 2.4) * radius * 0.72,
    }))
    const linkCopies: SimLink[] = data.edges.map((edge) => ({ ...edge }))

    const simulation = forceSimulation<SimNode>(nodeCopies)
      .alphaDecay(0.03)
      .force(
        'link',
        forceLink<SimNode, SimLink>(linkCopies)
          .id((node) => node.id)
          .distance((link) => 78 + 60 / (link.weight + 1))
          .strength((link) => {
            const sourceDegree = typeof link.source === 'string' ? 1 : (link.source.degree ?? 1)
            const targetDegree = typeof link.target === 'string' ? 1 : (link.target.degree ?? 1)
            return 0.55 / Math.max(1, Math.min(sourceDegree, targetDegree))
          }),
      )
      .force('charge', forceManyBody<SimNode>().strength(-420).distanceMax(800))
      .force('center', forceCenter<SimNode>(width / 2, height / 2))
      .force(
        'collide',
        forceCollide<SimNode>()
          .radius((node) => nodeRadius(node) + 14)
          .strength(1),
      )

    // 预先离线跑完布局，避免节点在浏览器里持续抖动，也让截图/首屏更稳定
    simulation.stop()
    simulation.tick(nodeCopies.length > 200 ? 220 : 320)
    for (const node of nodeCopies) {
      node.x = Math.max(36, Math.min(width - 36, node.x ?? width / 2))
      node.y = Math.max(36, Math.min(height - 36, node.y ?? height / 2))
    }

    setNodes([...nodeCopies])
    setLinks([...linkCopies])
  }, [data, width, height])

  return { nodes, links }
}
