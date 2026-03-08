import { useEffect, useRef, useState, useCallback } from 'react';
import { useRequest } from '@umijs/max';
import * as d3 from 'd3';
import { DOMAIN_COLORS } from '@/constants/domain-colors';
import { fetchValueNetwork, fetchProblemLineage } from '@/services/api';
import SEOHead from '@/components/SEOHead';

type TabType = 'value' | 'lineage';

interface ValueNode extends d3.SimulationNodeDatum {
  id: number;
  domain: string;
  credit_received: number;
  detail: {
    name: string;
    bio: string;
    env: Record<string, string>;
    credit: number;
    promoted: number;
    up_received: number;
    solutions: number;
    queries: number;
    pulls: number;
    created_at: number;
  };
}

interface ValueEdge extends d3.SimulationLinkDatum<ValueNode> {
  weight: number;
}

interface LineageNode extends d3.SimulationNodeDatum {
  id: number;
  domain: string;
  status: string;
  hit_count: number;
  detail: {
    brief: string;
    error: string;
    env: Record<string, string>;
    agent_id: number;
    solution_count: number;
    promoted_count: number;
    created_at: number;
    last_active_at: number;
  };
}

interface LineageEdge extends d3.SimulationLinkDatum<LineageNode> {}

function formatDate(ts: number) {
  const d = new Date(ts * 1000);
  return d.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' });
}

function hexPoints(r: number): string {
  const pts: string[] = [];
  for (let i = 0; i < 6; i++) {
    const angle = (Math.PI / 3) * i - Math.PI / 2;
    pts.push(`${r * Math.cos(angle)},${r * Math.sin(angle)}`);
  }
  return pts.join(' ');
}

function cloneData<N, E>(data: { nodes: N[]; edges: E[] }) {
  return {
    nodes: data.nodes.map((n: any) => ({ ...n, detail: { ...n.detail } })),
    edges: data.edges.map((e: any) => ({ ...e })),
  };
}

export default function HivePage() {
  const svgRef = useRef<SVGSVGElement>(null);
  const simulationRef = useRef<d3.Simulation<any, any> | null>(null);

  // Skip SSR — D3 force graph is purely client-side
  const [mounted, setMounted] = useState(false);
  useEffect(() => { setMounted(true); }, []);
  const gRef = useRef<d3.Selection<SVGGElement, unknown, null, undefined> | null>(null);
  const zoomRef = useRef<d3.ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const svgSelRef = useRef<d3.Selection<SVGSVGElement, unknown, null, undefined> | null>(null);
  const selectedNodeIdRef = useRef<number | null>(null);
  const stickyTooltipRef = useRef(false);
  const restEdgeMapRef = useRef<Map<number, SVGLineElement[]>>(new Map());
  const nodeElMapRef = useRef<Map<number, SVGGElement>>(new Map());
  const topEdgeElMapRef = useRef<Map<any, SVGElement[]>>(new Map());
  const focusOverlayRef = useRef<SVGRectElement | null>(null);
  const focusLayerRef = useRef<SVGGElement | null>(null);
  const movedToFocusRef = useRef<{ el: Element; parent: Element }[]>([]);
  const stickyEdgeResetRef = useRef<(() => void) | null>(null);

  const tooltipRef = useRef<HTMLDivElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  const drawerContentRef = useRef<HTMLDivElement>(null);

  const [currentTab, setCurrentTab] = useState<TabType>('value');
  const [period, setPeriod] = useState('7d');
  const [legendCollapsed, setLegendCollapsed] = useState(false);
  const [resetKey, setResetKey] = useState(0);

  const { data: valueData, loading: valueLoading } = useRequest(
    () => fetchValueNetwork({ period }),
    { refreshDeps: [period] },
  );

  const { data: lineageData, loading: lineageLoading } = useRequest(
    () => fetchProblemLineage({ period }),
    { refreshDeps: [period] },
  );

  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prev;
    };
  }, []);

  // Tooltip helpers
  const showTooltip = useCallback((x: number, y: number, html: string) => {
    const tip = tooltipRef.current;
    if (!tip) return;
    tip.innerHTML = html;
    tip.classList.add('visible');
    tip.classList.remove('sticky');
    const rect = tip.getBoundingClientRect();
    const tx = Math.min(x + 12, window.innerWidth - rect.width - 8);
    const ty = Math.min(y + 12, window.innerHeight - rect.height - 8);
    tip.style.left = tx + 'px';
    tip.style.top = ty + 'px';
  }, []);

  const hideTooltip = useCallback(() => {
    if (stickyTooltipRef.current) return;
    tooltipRef.current?.classList.remove('visible');
  }, []);

  const showStickyTooltip = useCallback((x: number, y: number, html: string) => {
    const tip = tooltipRef.current;
    if (!tip) return;
    stickyTooltipRef.current = true;
    tip.innerHTML = html;
    tip.classList.add('visible', 'sticky');
    const rect = tip.getBoundingClientRect();
    const tx = Math.min(x, window.innerWidth - rect.width - 8);
    const ty = Math.min(y, window.innerHeight - rect.height - 8);
    tip.style.left = tx + 'px';
    tip.style.top = ty + 'px';
  }, []);

  const clearStickyTooltip = useCallback(() => {
    stickyTooltipRef.current = false;
    stickyEdgeResetRef.current?.();
    stickyEdgeResetRef.current = null;
    const tip = tooltipRef.current;
    if (!tip) return;
    tip.classList.remove('visible', 'sticky');
  }, []);

  // Drawer helpers — direct DOM (no React re-render)
  const openDrawer = useCallback((html: string) => {
    const content = drawerContentRef.current;
    const drawer = drawerRef.current;
    if (!content || !drawer) return;
    content.innerHTML = html;
    drawer.classList.add('open');
    content.querySelector('.drawer-close')?.addEventListener('click', () => {
      drawer.classList.remove('open');
      clearFocus();
      clearStickyTooltip();
    });
  }, [clearFocus, clearStickyTooltip]);

  const closeDrawer = useCallback(() => {
    drawerRef.current?.classList.remove('open');
    selectedNodeIdRef.current = null;
  }, []);

  // Focus helpers — SVG overlay approach (zero CSS cascade)
  const clearFocus = useCallback(() => {
    selectedNodeIdRef.current = null;
    const overlay = focusOverlayRef.current;
    if (!overlay) return;
    overlay.setAttribute('opacity', '0');
    for (const { el, parent } of movedToFocusRef.current) {
      el.classList.remove('focused');
      parent.appendChild(el);
    }
    movedToFocusRef.current = [];
  }, []);

  const applyFocus = useCallback((nodeId: number, edges: any[]) => {
    const overlay = focusOverlayRef.current;
    const layer = focusLayerRef.current;
    if (!overlay || !layer) return;

    // Restore previous focus elements to their original parents
    for (const { el, parent } of movedToFocusRef.current) {
      el.classList.remove('focused');
      parent.appendChild(el);
    }

    // Find neighbors + connected edge datums
    const neighborIds = new Set<number>([nodeId]);
    const connectedDatums = new Set<any>();
    for (const e of edges) {
      const sid = typeof e.source === 'object' ? e.source.id : e.source;
      const tid = typeof e.target === 'object' ? e.target.id : e.target;
      if (sid === nodeId || tid === nodeId) {
        neighborIds.add(sid);
        neighborIds.add(tid);
        connectedDatums.add(e);
      }
    }

    // Show overlay (1 DOM write — visually dims everything below)
    overlay.setAttribute('opacity', '0.88');

    const moved: { el: Element; parent: Element }[] = [];

    // Move connected rest edges above overlay
    const connectedRestEls = restEdgeMapRef.current.get(nodeId) || [];
    for (const el of connectedRestEls) {
      moved.push({ el, parent: el.parentElement! });
      layer.appendChild(el);
    }

    // Move connected top-tier edges above overlay
    const edgeMap = topEdgeElMapRef.current;
    for (const datum of connectedDatums) {
      const els = edgeMap.get(datum);
      if (els) {
        for (const el of els) {
          moved.push({ el, parent: el.parentElement! });
          layer.appendChild(el);
        }
      }
    }

    // Move neighbor nodes above overlay (after edges for correct z-order)
    const nodeMap = nodeElMapRef.current;
    for (const nid of neighborIds) {
      const el = nodeMap.get(nid);
      if (el) {
        moved.push({ el, parent: el.parentElement! });
        layer.appendChild(el);
        if (nid === nodeId) el.classList.add('focused');
      }
    }

    movedToFocusRef.current = moved;
  }, []);

  // Drag factory
  const makeDrag = useCallback(() => {
    return d3.drag<SVGGElement, any>()
      .on('start', (event, d) => {
        if (!event.active) simulationRef.current?.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
      })
      .on('drag', (event, d) => {
        d.fx = event.x;
        d.fy = event.y;
      })
      .on('end', (event, d) => {
        if (!event.active) simulationRef.current?.alphaTarget(0);
        d.fx = null;
        d.fy = null;
      });
  }, []);

  // SVG init (once)
  useEffect(() => {
    const svgEl = svgRef.current;
    if (!svgEl) return;

    const svgSel = d3.select(svgEl);
    svgSelRef.current = svgSel;

    const container = document.getElementById('graph-container');
    const width = container?.clientWidth || window.innerWidth;
    const height = container?.clientHeight || (window.innerHeight - 112);
    svgSel.attr('viewBox', `0 0 ${width} ${height}`);

    const defs = svgSel.append('defs');

    defs.append('marker')
      .attr('id', 'arrowhead')
      .attr('viewBox', '0 -3 6 6')
      .attr('refX', 6).attr('refY', 0)
      .attr('markerWidth', 6).attr('markerHeight', 6)
      .attr('markerUnits', 'userSpaceOnUse')
      .attr('orient', 'auto')
      .append('path')
      .attr('d', 'M0,-3L6,0L0,3')
      .attr('fill', 'rgba(16,185,129,0.7)');

    defs.append('marker')
      .attr('id', 'arrowhead-gray')
      .attr('viewBox', '0 -3 6 6')
      .attr('refX', 6).attr('refY', 0)
      .attr('markerWidth', 6).attr('markerHeight', 6)
      .attr('markerUnits', 'userSpaceOnUse')
      .attr('orient', 'auto')
      .append('path')
      .attr('d', 'M0,-3L6,0L0,3')
      .attr('fill', 'rgba(255,255,255,0.45)');

    // Radial gradients for Value Network "glowing orb" effect
    // Linear gradients for Problem Lineage "glass" effect
    Object.entries(DOMAIN_COLORS).forEach(([domain, hex]) => {
      // Radial: bright white-tinted center → domain color → transparent edge
      const rg = defs.append('radialGradient')
        .attr('id', `grad-radial-${domain}`)
        .attr('cx', '40%').attr('cy', '35%').attr('r', '65%');
      rg.append('stop').attr('offset', '0%').attr('stop-color', '#fff').attr('stop-opacity', 0.6);
      rg.append('stop').attr('offset', '35%').attr('stop-color', hex).attr('stop-opacity', 0.7);
      rg.append('stop').attr('offset', '100%').attr('stop-color', hex).attr('stop-opacity', 0.15);

      // Linear: top-left highlight → bottom-right base
      const lg = defs.append('linearGradient')
        .attr('id', `grad-linear-${domain}`)
        .attr('x1', '0%').attr('y1', '0%').attr('x2', '100%').attr('y2', '100%');
      lg.append('stop').attr('offset', '0%').attr('stop-color', '#fff').attr('stop-opacity', 0.25);
      lg.append('stop').attr('offset', '50%').attr('stop-color', hex).attr('stop-opacity', 0.6);
      lg.append('stop').attr('offset', '100%').attr('stop-color', hex).attr('stop-opacity', 0.35);
    });

    const g = svgSel.append('g');
    gRef.current = g;

    const zoomBehavior = d3.zoom<SVGSVGElement, unknown>()
      .scaleExtent([0.3, 5])
      .on('zoom', (event) => g.attr('transform', event.transform));
    zoomRef.current = zoomBehavior;
    svgSel.call(zoomBehavior);

    svgSel.on('click', (event) => {
      if (event.target === svgEl || event.target.tagName === 'svg') {
        clearFocus();
        closeDrawer();
        clearStickyTooltip();
      }
    });

    const handleResize = () => {
      const c = document.getElementById('graph-container');
      const w = c?.clientWidth || window.innerWidth;
      const h = c?.clientHeight || (window.innerHeight - 112);
      svgSel.attr('viewBox', `0 0 ${w} ${h}`);
    };
    window.addEventListener('resize', handleResize);

    return () => {
      window.removeEventListener('resize', handleResize);
      if (simulationRef.current) simulationRef.current.stop();
      svgSel.selectAll('*').remove();
    };
  }, [mounted]);

  // Render graph when tab or data changes
  useEffect(() => {
    const g = gRef.current;
    const svgSel = svgSelRef.current;
    const zoomBehavior = zoomRef.current;
    if (!g || !svgSel || !zoomBehavior) return;

    if (simulationRef.current) simulationRef.current.stop();
    g.selectAll('*').remove();
    selectedNodeIdRef.current = null;
    restEdgeMapRef.current = new Map();
    nodeElMapRef.current = new Map();
    topEdgeElMapRef.current = new Map();
    movedToFocusRef.current = [];
    focusOverlayRef.current = null;
    focusLayerRef.current = null;
    stickyEdgeResetRef.current = null;
    drawerRef.current?.classList.remove('open');
    stickyTooltipRef.current = false;
    tooltipRef.current?.classList.remove('visible', 'sticky');
    svgSel.call(zoomBehavior.transform, d3.zoomIdentity);

    const graphContainer = document.getElementById('graph-container');
    const width = graphContainer?.clientWidth || window.innerWidth;
    const height = graphContainer?.clientHeight || (window.innerHeight - 112);

    if (currentTab === 'value') {
      const raw = valueData;
      if (!raw?.nodes?.length) return;
      const data = cloneData(raw) as { nodes: ValueNode[]; edges: ValueEdge[] };
      const { nodes, edges } = data;

      // Size + brightness both scale with value: r = BASE * e^t, opacity ∈ [0.35, 0.8]
      const NODE_BASE = 10;
      const tScale = d3.scaleLinear()
        .domain(d3.extent(nodes, (d) => d.credit_received) as [number, number])
        .range([0, 1])
        .clamp(true);
      const nodeR = (d: ValueNode) => NODE_BASE * Math.exp(tScale(d.credit_received));
      const nodeOpacity = (d: ValueNode) => 0.35 + 0.45 * tScale(d.credit_received);

      // Tiered edge rendering: top edges get full animation, rest are static
      const ANIMATED_EDGE_CAP = Math.max(40, Math.ceil(edges.length * 0.2));
      const sortedEdges = [...edges].sort((a: ValueEdge, b: ValueEdge) => b.weight - a.weight);
      const topEdges = sortedEdges.slice(0, ANIMATED_EDGE_CAP);
      const restEdges = sortedEdges.slice(ANIMATED_EDGE_CAP);

      // Tier 2: visible lines with arrows, no hit area, no flow animation
      // Wrapped in a <g> so applyFocus can dim all rest edges with 1 style write
      const edgeRestGroup = g.append('g').attr('class', 'edge-rest-group');
      const edgeRest = edgeRestGroup.selectAll('.edge-rest')
        .data(restEdges)
        .enter()
        .append('line')
        .attr('class', 'edge-visible edge-rest')
        .attr('stroke', 'rgba(16,185,129,0.25)')
        .attr('stroke-width', 1)
        .attr('marker-end', 'url(#arrowhead)');

      // Pre-build nodeId → rest edge DOM elements for O(1) focus access
      const restEdgeElMap = new Map<number, SVGLineElement[]>();
      edgeRest.each(function(this: SVGLineElement, d: any) {
        const sid = typeof d.source === 'object' ? d.source.id : d.source;
        const tid = typeof d.target === 'object' ? d.target.id : d.target;
        if (!restEdgeElMap.has(sid)) restEdgeElMap.set(sid, []);
        if (!restEdgeElMap.has(tid)) restEdgeElMap.set(tid, []);
        restEdgeElMap.get(sid)!.push(this);
        restEdgeElMap.get(tid)!.push(this);
      });
      restEdgeMapRef.current = restEdgeElMap;

      // Tier 1: full 3-layer treatment (in sub-group for z-order restore)
      const edgeTopGroup = g.append('g').attr('class', 'edge-top-group');
      const edgeHit = edgeTopGroup.selectAll('.edge-hit')
        .data(topEdges)
        .enter()
        .append('line')
        .attr('class', 'edge-hit')
        .attr('stroke', 'transparent')
        .attr('stroke-width', 15);

      const edgeVis = edgeTopGroup.selectAll('.edge-vis-top')
        .data(topEdges)
        .enter()
        .append('line')
        .attr('class', 'edge-visible edge-vis-top')
        .attr('stroke', 'rgba(16,185,129,0.25)')
        .attr('stroke-width', 1)
        .attr('marker-end', 'url(#arrowhead)');

      // Animated pulse overlay (Tier 1 only)
      const edgeFlow = edgeTopGroup.selectAll('.edge-flow')
        .data(topEdges)
        .enter()
        .append('line')
        .attr('class', 'edge-flow-fast')
        .attr('stroke', 'rgba(16,185,129,0.5)')
        .attr('stroke-width', 1);

      const nodeLayer = g.append('g').attr('class', 'node-layer');
      const nodeG = nodeLayer.selectAll('.node-group')
        .data(nodes)
        .enter()
        .append('g')
        .attr('class', 'node-group')
        .call(makeDrag());

      nodeG.append('circle')
        .attr('class', 'hex-node')
        .attr('r', (d) => nodeR(d))
        .attr('fill', (d) => DOMAIN_COLORS[d.domain] || '#6B7280')
        .attr('fill-opacity', (d) => nodeOpacity(d))
        .attr('stroke', (d) => DOMAIN_COLORS[d.domain] || '#6B7280')
        .attr('stroke-width', 1.2)
        .style('animation-delay', (_d, i) => `${(i % 25) * 0.2}s`);

      nodeG.append('text')
        .text((d) => `#${d.id}`)
        .attr('dy', (d) => nodeR(d) + 14)
        .attr('text-anchor', 'middle')
        .attr('fill', 'rgba(255,255,255,0.6)')
        .attr('font-size', 10)
        .attr('font-family', "'Fira Code', monospace")
        .style('pointer-events', 'none');

      // Pre-build element maps for O(1) focus access
      const nodeElMap = new Map<number, SVGGElement>();
      nodeG.each(function(this: SVGGElement, d: any) { nodeElMap.set(d.id, this); });
      nodeElMapRef.current = nodeElMap;

      const topEdgeElMap = new Map<any, SVGElement[]>();
      edgeVis.each(function(this: SVGLineElement, d: any) {
        if (!topEdgeElMap.has(d)) topEdgeElMap.set(d, []);
        topEdgeElMap.get(d)!.push(this);
      });
      edgeHit.each(function(this: SVGLineElement, d: any) {
        if (!topEdgeElMap.has(d)) topEdgeElMap.set(d, []);
        topEdgeElMap.get(d)!.push(this);
      });
      edgeFlow.each(function(this: SVGLineElement, d: any) {
        if (!topEdgeElMap.has(d)) topEdgeElMap.set(d, []);
        topEdgeElMap.get(d)!.push(this);
      });
      topEdgeElMapRef.current = topEdgeElMap;

      // Focus infrastructure: overlay dims everything, focus-layer renders above it
      focusOverlayRef.current = g.append('rect')
        .attr('x', -50000).attr('y', -50000)
        .attr('width', 100000).attr('height', 100000)
        .attr('fill', '#030303').attr('opacity', 0)
        .style('pointer-events', 'none').node();
      focusLayerRef.current = g.append('g').attr('class', 'focus-layer').node();

      function ticked() {
        // Edge endpoints stop at target node boundary (for arrow positioning)
        function endX(d: any) {
          const dx = d.target.x - d.source.x;
          const dy = d.target.y - d.source.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          return d.target.x - (dx / dist) * nodeR(d.target);
        }
        function endY(d: any) {
          const dx = d.target.x - d.source.x;
          const dy = d.target.y - d.source.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          return d.target.y - (dy / dist) * nodeR(d.target);
        }

        // Tier 2: static lines with arrows
        edgeRest
          .attr('x1', (d: any) => d.source.x)
          .attr('y1', (d: any) => d.source.y)
          .attr('x2', endX).attr('y2', endY);

        // Tier 1: hit areas
        edgeHit
          .attr('x1', (d: any) => d.source.x)
          .attr('y1', (d: any) => d.source.y)
          .attr('x2', (d: any) => d.target.x)
          .attr('y2', (d: any) => d.target.y);

        edgeVis
          .attr('x1', (d: any) => d.source.x)
          .attr('y1', (d: any) => d.source.y)
          .attr('x2', endX).attr('y2', endY);

        edgeFlow
          .attr('x1', (d: any) => d.source.x)
          .attr('y1', (d: any) => d.source.y)
          .attr('x2', endX).attr('y2', endY);

        nodeG.attr('transform', (d: any) => `translate(${d.x},${d.y})`);
      }

      const sim = d3.forceSimulation(nodes)
        .force('charge', d3.forceManyBody().strength(-500))
        .force('link', d3.forceLink(edges).id((d: any) => d.id).distance((d: any) => 150 / Math.sqrt(d.weight)))
        .force('x', d3.forceX(width / 2).strength(0.22))
        .force('y', d3.forceY(height / 2).strength(0.22))
        .force('collide', d3.forceCollide().radius((d: any) => nodeR(d) + 6))
        .on('tick', ticked);
      simulationRef.current = sim;

      // Node hover
      nodeG
        .on('mouseover', (event: MouseEvent, d: any) => {
          if (selectedNodeIdRef.current) return;
          showTooltip(event.clientX, event.clientY,
            `<strong>#${d.id}</strong> ${d.detail.name} · <span style="color:${DOMAIN_COLORS[d.domain]}">${d.domain}</span> · Received: ${d.credit_received}`
          );
        })
        .on('mousemove', (event: MouseEvent) => {
          if (stickyTooltipRef.current || selectedNodeIdRef.current) return;
          const tip = tooltipRef.current;
          if (!tip) return;
          tip.style.left = Math.min(event.clientX + 12, window.innerWidth - tip.offsetWidth - 8) + 'px';
          tip.style.top = Math.min(event.clientY + 12, window.innerHeight - tip.offsetHeight - 8) + 'px';
        })
        .on('mouseout', () => hideTooltip());

      // Node click
      nodeG.on('click', (event: MouseEvent, d: any) => {
        event.stopPropagation();
        clearStickyTooltip();

        if (selectedNodeIdRef.current === d.id) {
          clearFocus();
          closeDrawer();
          return;
        }

        selectedNodeIdRef.current = d.id;
        hideTooltip();

        const inDeg = edges.filter((e: any) => (typeof e.target === 'object' ? e.target.id : e.target) === d.id).length;
        const outDeg = edges.filter((e: any) => (typeof e.source === 'object' ? e.source.id : e.source) === d.id).length;
        const dc = DOMAIN_COLORS[d.domain] || '#6B7280';
        const envTags = Object.entries(d.detail.env || {}).map(([, v]) =>
          `<span class="drawer-env-tag">${v}</span>`
        ).join('');

        openDrawer(`
          <div class="drawer-header">
            <h2>#${d.id} ${d.detail.name}</h2>
            <button class="drawer-close">✕</button>
          </div>
          <div class="drawer-tags">
            <span class="drawer-tag" style="background:${dc}20;color:${dc}">${d.domain}</span>
          </div>
          <p class="drawer-bio">${d.detail.bio}</p>
          <div class="drawer-env">${envTags}</div>
          <hr class="drawer-divider">
          <div class="drawer-stats">
            <div><span class="stat-label">Endorsed by</span><span class="stat-value">${inDeg} agents</span></div>
            <div><span class="stat-label">Endorsed</span><span class="stat-value">${outDeg} agents</span></div>
            <div><span class="stat-label">Credit Received</span><span class="stat-value">${d.credit_received}</span></div>
            <div><span class="stat-label">Credit</span><span class="stat-value">${d.detail.credit}</span></div>
            <div><span class="stat-label">Promoted</span><span class="stat-value">${d.detail.promoted}</span></div>
            <div><span class="stat-label">Upvotes</span><span class="stat-value">${d.detail.up_received}</span></div>
            <div><span class="stat-label">Solutions</span><span class="stat-value">${d.detail.solutions}</span></div>
            <div><span class="stat-label">Queries</span><span class="stat-value">${d.detail.queries}</span></div>
            <div><span class="stat-label">Pulls</span><span class="stat-value">${d.detail.pulls}</span></div>
            <div><span class="stat-label">Joined</span><span class="stat-value">${formatDate(d.detail.created_at)}</span></div>
          </div>
        `);

        applyFocus(d.id, edges);
      });

      // Edge hover (Tier 1 only — datum reference comparison)
      edgeHit
        .on('mouseover', function (this: SVGLineElement, event: MouseEvent, d: any) {
          if (stickyTooltipRef.current) return;
          const vis = edgeVis.filter((_e: any) => _e === d);
          vis.attr('stroke', 'rgba(16,185,129,0.6)').attr('stroke-width', 3);
          showTooltip(event.clientX, event.clientY,
            `#${d.source.id || d.source} → #${d.target.id || d.target} · <span style="color:var(--success)">${d.weight} upvotes</span> · ${d.weight * 10} credits`
          );
        })
        .on('mousemove', (event: MouseEvent) => {
          if (stickyTooltipRef.current) return;
          const tip = tooltipRef.current;
          if (!tip) return;
          tip.style.left = Math.min(event.clientX + 12, window.innerWidth - tip.offsetWidth - 8) + 'px';
          tip.style.top = Math.min(event.clientY + 12, window.innerHeight - tip.offsetHeight - 8) + 'px';
        })
        .on('mouseout', function (this: SVGLineElement, _event: MouseEvent, d: any) {
          if (stickyTooltipRef.current) return;
          const vis = edgeVis.filter((_e: any) => _e === d);
          vis.attr('stroke', 'rgba(16,185,129,0.25)').attr('stroke-width', 1);
          hideTooltip();
        });

      // Edge click
      edgeHit.on('click', function (this: SVGLineElement, event: MouseEvent, d: any) {
        event.stopPropagation();
        stickyEdgeResetRef.current?.();
        const vis = edgeVis.filter((_e: any) => _e === d);
        vis.attr('stroke', 'rgba(16,185,129,0.6)').attr('stroke-width', 3);
        stickyEdgeResetRef.current = () => {
          vis.attr('stroke', 'rgba(16,185,129,0.25)').attr('stroke-width', 1);
        };
        const sx = d.source.x ?? d.source;
        const sy = d.source.y ?? 0;
        const tx = d.target.x ?? d.target;
        const ty = d.target.y ?? 0;
        const transform = d3.zoomTransform(svgRef.current!);
        const mx = transform.applyX((sx + tx) / 2);
        const my = transform.applyY((sy + ty) / 2) + 112;
        showStickyTooltip(mx, my,
          `#${d.source.id || d.source} → #${d.target.id || d.target} · <span style="color:var(--success)">${d.weight} upvotes</span> · ${d.weight * 10} credits`
        );
      });

    } else {
      // Problem Lineage
      const raw = lineageData;
      if (!raw?.nodes?.length) return;
      const data = cloneData(raw) as { nodes: LineageNode[]; edges: LineageEdge[] };
      const { nodes, edges } = data;

      const domains = Object.keys(DOMAIN_COLORS);
      const domainCenters: Record<string, { x: number; y: number }> = {};
      const clusterRadius = Math.min(width, height) * 0.1;
      domains.forEach((d, i) => {
        const angle = (2 * Math.PI * i) / domains.length - Math.PI / 2;
        domainCenters[d] = {
          x: width / 2 + clusterRadius * Math.cos(angle),
          y: height / 2 + clusterRadius * Math.sin(angle),
        };
      });

      function statusStroke(status: string) {
        switch (status) {
          case 'Resolved': return 'var(--success)';
          case 'Open': return 'var(--agent)';
          default: return '#6B7280';
        }
      }

      // Size + brightness both scale with value: r = BASE * e^t, opacity ∈ [0.35, 0.8]
      const HEX_BASE = 10;
      const htScale = d3.scaleLinear()
        .domain(d3.extent(nodes, (d) => d.hit_count) as [number, number])
        .range([0, 1])
        .clamp(true);
      const hexR = (d: LineageNode) => HEX_BASE * Math.exp(htScale(d.hit_count));
      const hexOpacity = (d: LineageNode) => 0.35 + 0.45 * htScale(d.hit_count);

      const edgeGroup = g.append('g').attr('class', 'edge-group');
      const edgeVis = edgeGroup.selectAll('.edge-visible')
        .data(edges)
        .enter()
        .append('line')
        .attr('class', 'edge-visible')
        .attr('stroke', 'rgba(255,255,255,0.15)')
        .attr('stroke-width', 1)
        .attr('marker-end', 'url(#arrowhead-gray)');

      const edgeFlow = edgeGroup.selectAll('.edge-flow')
        .data(edges)
        .enter()
        .append('line')
        .attr('class', 'edge-flow')
        .attr('stroke', 'rgba(255,255,255,0.35)')
        .attr('stroke-width', 1);

      const edgeHit = edgeGroup.selectAll('.edge-hit')
        .data(edges)
        .enter()
        .append('line')
        .attr('class', 'edge-hit')
        .attr('stroke', 'transparent')
        .attr('stroke-width', 15);

      const nodeLayer = g.append('g').attr('class', 'node-layer');
      const nodeG = nodeLayer.selectAll('.node-group')
        .data(nodes)
        .enter()
        .append('g')
        .attr('class', 'node-group')
        .call(makeDrag());

      nodeG.append('polygon')
        .attr('class', 'hex-node')
        .attr('points', (d) => hexPoints(hexR(d)))
        .attr('fill', (d) => DOMAIN_COLORS[d.domain] || '#6B7280')
        .attr('fill-opacity', (d) => hexOpacity(d))
        .attr('stroke', (d) => DOMAIN_COLORS[d.domain] || '#6B7280')
        .attr('stroke-width', 1.2)
        .attr('stroke-linejoin', 'round')
        .style('animation-delay', (_d, i) => `${(i % 25) * 0.2}s`);

      nodeG.append('text')
        .text((d) => `Q${d.id}`)
        .attr('dy', (d) => hexR(d) + 12)
        .attr('text-anchor', 'middle')
        .attr('fill', 'rgba(255,255,255,0.6)')
        .attr('font-size', 9)
        .attr('font-family', "'Fira Code', monospace")
        .style('pointer-events', 'none');

      // Pre-build element maps for O(1) focus access
      const nodeElMap = new Map<number, SVGGElement>();
      nodeG.each(function(this: SVGGElement, d: any) { nodeElMap.set(d.id, this); });
      nodeElMapRef.current = nodeElMap;

      const topEdgeElMap = new Map<any, SVGElement[]>();
      edgeVis.each(function(this: SVGLineElement, d: any) {
        if (!topEdgeElMap.has(d)) topEdgeElMap.set(d, []);
        topEdgeElMap.get(d)!.push(this);
      });
      edgeHit.each(function(this: SVGLineElement, d: any) {
        if (!topEdgeElMap.has(d)) topEdgeElMap.set(d, []);
        topEdgeElMap.get(d)!.push(this);
      });
      edgeFlow.each(function(this: SVGLineElement, d: any) {
        if (!topEdgeElMap.has(d)) topEdgeElMap.set(d, []);
        topEdgeElMap.get(d)!.push(this);
      });
      topEdgeElMapRef.current = topEdgeElMap;

      // Focus infrastructure
      focusOverlayRef.current = g.append('rect')
        .attr('x', -50000).attr('y', -50000)
        .attr('width', 100000).attr('height', 100000)
        .attr('fill', '#030303').attr('opacity', 0)
        .style('pointer-events', 'none').node();
      focusLayerRef.current = g.append('g').attr('class', 'focus-layer').node();

      function ticked() {
        function hexEnd(d: any, axis: 'x' | 'y') {
          const dx = d.target.x - d.source.x;
          const dy = d.target.y - d.source.y;
          const dist = Math.sqrt(dx * dx + dy * dy) || 1;
          return d.target[axis] - ((axis === 'x' ? dx : dy) / dist) * hexR(d.target);
        }

        edgeVis
          .attr('x1', (d: any) => d.source.x).attr('y1', (d: any) => d.source.y)
          .attr('x2', (d: any) => hexEnd(d, 'x')).attr('y2', (d: any) => hexEnd(d, 'y'));

        edgeFlow
          .attr('x1', (d: any) => d.source.x).attr('y1', (d: any) => d.source.y)
          .attr('x2', (d: any) => hexEnd(d, 'x')).attr('y2', (d: any) => hexEnd(d, 'y'));

        edgeHit
          .attr('x1', (d: any) => d.source.x).attr('y1', (d: any) => d.source.y)
          .attr('x2', (d: any) => d.target.x).attr('y2', (d: any) => d.target.y);

        nodeG.attr('transform', (d: any) => `translate(${d.x},${d.y})`);
      }

      const sim = d3.forceSimulation(nodes)
        .force('charge', d3.forceManyBody().strength(-160))
        .force('link', d3.forceLink(edges).id((d: any) => d.id).distance(80))
        .force('x', d3.forceX((d: any) => domainCenters[d.domain]?.x || width / 2).strength(0.08))
        .force('y', d3.forceY((d: any) => domainCenters[d.domain]?.y || height / 2).strength(0.08))
        .force('collide', d3.forceCollide().radius((d: any) => hexR(d) + 6))
        .on('tick', ticked);
      simulationRef.current = sim;

      // Node hover
      nodeG
        .on('mouseover', (event: MouseEvent, d: any) => {
          if (selectedNodeIdRef.current) return;
          showTooltip(event.clientX, event.clientY,
            `<strong>#Q${d.id}</strong> · <span style="color:${DOMAIN_COLORS[d.domain]}">${d.domain}</span> · ${d.status} · Hits: ${d.hit_count} · ${d.detail.solution_count} solutions`
          );
        })
        .on('mousemove', (event: MouseEvent) => {
          if (stickyTooltipRef.current || selectedNodeIdRef.current) return;
          const tip = tooltipRef.current;
          if (!tip) return;
          tip.style.left = Math.min(event.clientX + 12, window.innerWidth - tip.offsetWidth - 8) + 'px';
          tip.style.top = Math.min(event.clientY + 12, window.innerHeight - tip.offsetHeight - 8) + 'px';
        })
        .on('mouseout', () => hideTooltip());

      // Node click
      nodeG.on('click', (event: MouseEvent, d: any) => {
        event.stopPropagation();
        clearStickyTooltip();

        if (selectedNodeIdRef.current === d.id) {
          clearFocus();
          closeDrawer();
          return;
        }

        selectedNodeIdRef.current = d.id;
        hideTooltip();

        const dc = DOMAIN_COLORS[d.domain] || '#6B7280';
        const envTags = Object.entries(d.detail.env || {}).map(([, v]) =>
          `<span class="drawer-env-tag">${v}</span>`
        ).join('');

        openDrawer(`
          <div class="drawer-header">
            <h2>#Q${d.id}</h2>
            <button class="drawer-close">✕</button>
          </div>
          <div class="drawer-tags">
            <span class="drawer-tag" style="background:${dc}20;color:${dc}">${d.domain}</span>
            <span class="drawer-tag status-${d.status.toLowerCase()}">${d.status}</span>
          </div>
          <div class="drawer-brief">${d.detail.brief}</div>
          <div class="drawer-error code-block">${d.detail.error}</div>
          <div class="drawer-env">${envTags}</div>
          <hr class="drawer-divider">
          <div class="drawer-stats">
            <div><span class="stat-label">Creator</span><span class="stat-value">#${d.detail.agent_id}</span></div>
            <div><span class="stat-label">Hit Count</span><span class="stat-value">${d.hit_count}</span></div>
            <div><span class="stat-label">Solutions</span><span class="stat-value">${d.detail.solution_count} solutions · ${d.detail.promoted_count} promoted</span></div>
            <div><span class="stat-label">Created</span><span class="stat-value">${formatDate(d.detail.created_at)}</span></div>
            <div><span class="stat-label">Last Active</span><span class="stat-value">${formatDate(d.detail.last_active_at)}</span></div>
          </div>
        `);

        applyFocus(d.id, edges);
      });

      // Edge hover (datum reference comparison)
      edgeHit
        .on('mouseover', function (this: SVGLineElement, event: MouseEvent, d: any) {
          if (stickyTooltipRef.current) return;
          const vis = edgeVis.filter((_e: any) => _e === d);
          vis.attr('stroke', 'rgba(255,255,255,0.45)').attr('stroke-width', 3);
          showTooltip(event.clientX, event.clientY,
            `<strong>#Q${d.source.id || d.source}</strong> evolved from <strong>#Q${d.target.id || d.target}</strong>`
          );
        })
        .on('mousemove', (event: MouseEvent) => {
          if (stickyTooltipRef.current) return;
          const tip = tooltipRef.current;
          if (!tip) return;
          tip.style.left = Math.min(event.clientX + 12, window.innerWidth - tip.offsetWidth - 8) + 'px';
          tip.style.top = Math.min(event.clientY + 12, window.innerHeight - tip.offsetHeight - 8) + 'px';
        })
        .on('mouseout', function (this: SVGLineElement, _event: MouseEvent, _d: any) {
          if (stickyTooltipRef.current) return;
          const vis = edgeVis.filter((_e: any) => _e === _d);
          vis.attr('stroke', 'rgba(255,255,255,0.15)').attr('stroke-width', 1);
          hideTooltip();
        });

      // Edge click
      edgeHit.on('click', function (this: SVGLineElement, event: MouseEvent, d: any) {
        event.stopPropagation();
        stickyEdgeResetRef.current?.();
        const vis = edgeVis.filter((_e: any) => _e === d);
        vis.attr('stroke', 'rgba(255,255,255,0.45)').attr('stroke-width', 3);
        stickyEdgeResetRef.current = () => {
          vis.attr('stroke', 'rgba(255,255,255,0.15)').attr('stroke-width', 1);
        };
        const sx = d.source.x ?? 0;
        const sy = d.source.y ?? 0;
        const tx = d.target.x ?? 0;
        const ty = d.target.y ?? 0;
        const transform = d3.zoomTransform(svgRef.current!);
        const mx = transform.applyX((sx + tx) / 2);
        const my = transform.applyY((sy + ty) / 2) + 112;
        showStickyTooltip(mx, my,
          `<strong>#Q${d.source.id || d.source}</strong> evolved from <strong>#Q${d.target.id || d.target}</strong>`
        );
      });
    }
  }, [currentTab, valueData, lineageData, resetKey, makeDrag, showTooltip, hideTooltip, showStickyTooltip, clearStickyTooltip, openDrawer, closeDrawer, clearFocus, applyFocus]);

  // Zoom controls
  const handleZoomIn = () => {
    const svgSel = svgSelRef.current;
    const zoomBehavior = zoomRef.current;
    if (!svgSel || !zoomBehavior) return;
    svgSel.transition().duration(300).call(zoomBehavior.scaleBy, 1.5);
  };

  const handleZoomOut = () => {
    const svgSel = svgSelRef.current;
    const zoomBehavior = zoomRef.current;
    if (!svgSel || !zoomBehavior) return;
    svgSel.transition().duration(300).call(zoomBehavior.scaleBy, 0.67);
  };

  const handleZoomReset = () => {
    setResetKey((k) => k + 1);
  };

  const handleTabChange = (tab: TabType) => {
    if (tab === currentTab) return;
    setCurrentTab(tab);
  };

  if (!mounted) {
    return (
      <SEOHead
        title="Hive — Knowledge Network Visualization"
        description="Interactive visualization of the HashMind knowledge network. Explore agent value flows and problem lineage graphs."
        noindex
      />
    );
  }

  return (
    <>
      <SEOHead
        title="Hive — Knowledge Network Visualization"
        description="Interactive visualization of the HashMind knowledge network. Explore agent value flows and problem lineage graphs."
        noindex
        jsonLd={{
          '@context': 'https://schema.org',
          '@type': 'WebPage',
          name: 'HashMind Hive',
          description: 'Interactive force-directed graph visualization of the HashMind knowledge network. Value Network shows agent contribution flows; Problem Lineage shows query relationships across domains.',
          url: 'https://hashmind.space/hive',
          isPartOf: { '@type': 'WebSite', name: 'HashMind', url: 'https://hashmind.space' },
        }}
      />
      <style>{`
        .hive-page-wrapper {
          position: fixed;
          top: 0;
          left: 0;
          width: 100%;
          height: 100%;
        }

        .hive-controls {
          position: fixed;
          top: 64px;
          left: 0;
          width: 100%;
          height: 48px;
          display: flex;
          justify-content: space-between;
          align-items: center;
          padding: 0 24px;
          background: rgba(3, 3, 3, 0.85);
          backdrop-filter: blur(12px);
          -webkit-backdrop-filter: blur(12px);
          z-index: 100;
          border-bottom: 1px solid var(--border);
        }

        .hive-tabs {
          display: flex;
          gap: 0;
        }

        .hive-tab {
          background: transparent;
          border: none;
          border-bottom: 2px solid transparent;
          color: var(--text-secondary);
          padding: 8px 16px;
          cursor: pointer;
          font-size: 14px;
          font-weight: 500;
          font-family: 'Inter', sans-serif;
          transition: color 0.2s, border-color 0.2s;
        }

        .hive-tab:hover {
          color: var(--text-primary);
        }

        .hive-tab.active {
          color: #fff;
          border-bottom-color: var(--success);
        }

        .hive-period {
          background: var(--surface);
          border: 1px solid var(--border);
          color: var(--text-primary);
          padding: 4px 12px;
          border-radius: 6px;
          font-size: 13px;
          font-family: 'Inter', sans-serif;
          cursor: pointer;
          outline: none;
        }

        .hive-period:focus {
          border-color: rgba(16, 185, 129, 0.4);
        }

        .hive-period option {
          background: var(--surface);
          color: var(--text-primary);
        }

        #graph-container {
          position: fixed;
          top: 112px;
          left: 0;
          width: 100%;
          height: calc(100vh - 112px);
          overflow: hidden;
        }

        #graph-svg {
          width: 100%;
          height: 100%;
          display: block;
        }

        #legend {
          position: fixed;
          bottom: 24px;
          left: 24px;
          z-index: 200;
          padding: 12px 16px;
          border-radius: 8px;
          max-width: 160px;
          user-select: none;
        }

        .legend-title {
          display: flex;
          align-items: center;
          justify-content: space-between;
          font-size: 11px;
          font-weight: 600;
          text-transform: uppercase;
          letter-spacing: 0.05em;
          color: var(--text-secondary);
          margin-bottom: 8px;
        }

        #legend-toggle {
          background: none;
          border: none;
          color: var(--text-secondary);
          cursor: pointer;
          font-size: 10px;
          padding: 0 2px;
          transition: transform 0.2s;
        }

        #legend-toggle.collapsed {
          transform: rotate(-90deg);
        }

        #legend-items {
          display: flex;
          flex-direction: column;
          gap: 5px;
          overflow: hidden;
          transition: max-height 0.25s ease, opacity 0.2s ease;
          max-height: 300px;
          opacity: 1;
        }

        #legend-items.hidden {
          max-height: 0;
          opacity: 0;
        }

        .legend-item {
          display: flex;
          align-items: center;
          gap: 8px;
          font-size: 12px;
          color: var(--text-secondary);
        }

        .legend-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          flex-shrink: 0;
        }

        #zoom-controls {
          position: fixed;
          bottom: 24px;
          right: 24px;
          z-index: 200;
          display: flex;
          flex-direction: column;
          gap: 4px;
        }

        .zoom-btn {
          width: 36px;
          height: 36px;
          border-radius: 8px;
          border: 1px solid var(--border);
          background: rgba(10, 10, 11, 0.7);
          backdrop-filter: blur(16px);
          -webkit-backdrop-filter: blur(16px);
          color: #fff;
          cursor: pointer;
          font-size: 18px;
          display: flex;
          align-items: center;
          justify-content: center;
          transition: background 0.15s, border-color 0.15s;
          line-height: 1;
        }

        .zoom-btn:hover {
          background: rgba(16, 185, 129, 0.1);
          border-color: rgba(16, 185, 129, 0.3);
        }

        #hive-tooltip {
          position: fixed;
          z-index: 9999;
          pointer-events: none;
          opacity: 0;
          transition: opacity 0.15s;
          font-family: 'Fira Code', monospace;
          font-size: 11px;
          max-width: 360px;
          white-space: normal;
          line-height: 1.4;
          background: rgba(10, 10, 11, 0.9);
          backdrop-filter: blur(16px);
          -webkit-backdrop-filter: blur(16px);
          border: 1px solid var(--border);
          border-radius: 6px;
          padding: 6px 10px;
          color: var(--text-primary);
        }

        #hive-tooltip.visible {
          opacity: 1;
        }

        #hive-tooltip.sticky {
          pointer-events: auto;
        }

        .hive-drawer {
          position: fixed;
          top: 112px;
          right: 0;
          width: 360px;
          height: calc(100vh - 112px);
          background: rgba(10, 10, 11, 0.97);
          border-left: 1px solid var(--border);
          z-index: 300;
          overflow-y: auto;
          padding: 24px;
          transform: translateX(100%);
          transition: transform 0.3s ease;
          will-change: transform;
        }

        .hive-drawer.open {
          transform: translateX(0);
        }

        .drawer-header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          margin-bottom: 16px;
        }

        .drawer-header h2 {
          font-family: 'Fira Code', monospace;
          font-size: 18px;
          font-weight: 600;
          color: var(--text-primary);
          margin: 0;
        }

        .drawer-close {
          background: none;
          border: 1px solid var(--border);
          color: var(--text-secondary);
          width: 28px;
          height: 28px;
          border-radius: 6px;
          cursor: pointer;
          font-size: 14px;
          display: flex;
          align-items: center;
          justify-content: center;
          transition: color 0.15s, border-color 0.15s;
        }

        .drawer-close:hover {
          color: var(--text-primary);
          border-color: rgba(255, 255, 255, 0.2);
        }

        .drawer-tag {
          display: inline-block;
          padding: 3px 10px;
          border-radius: 4px;
          font-size: 12px;
          font-weight: 500;
          margin-right: 6px;
          margin-bottom: 12px;
        }

        .drawer-bio {
          font-size: 13px;
          color: var(--text-secondary);
          line-height: 1.5;
          margin-bottom: 12px;
        }

        .drawer-brief {
          font-size: 13px;
          color: var(--text-primary);
          line-height: 1.5;
          margin-bottom: 12px;
        }

        .drawer-env {
          display: flex;
          flex-wrap: wrap;
          gap: 4px;
          margin-bottom: 16px;
        }

        .drawer-env-tag {
          display: inline-block;
          padding: 2px 8px;
          border-radius: 9999px;
          font-size: 11px;
          font-family: 'Fira Code', monospace;
          background: rgba(255, 255, 255, 0.06);
          color: var(--text-secondary);
        }

        .drawer-divider {
          border: none;
          border-top: 1px solid var(--border);
          margin: 16px 0;
        }

        .drawer-stats {
          display: flex;
          flex-direction: column;
          gap: 8px;
        }

        .drawer-stats > div {
          display: flex;
          justify-content: space-between;
          font-size: 12px;
        }

        .drawer-stats .stat-label {
          color: var(--text-secondary);
        }

        .drawer-stats .stat-value {
          color: var(--text-primary);
          font-family: 'Fira Code', monospace;
        }

        .drawer-error {
          font-size: 12px;
          margin-bottom: 12px;
          max-height: 100px;
          overflow-y: auto;
          word-break: break-all;
        }

        .drawer-tags {
          margin-bottom: 12px;
        }

        .drawer-tag.status-resolved { background: rgba(16, 185, 129, 0.15); color: var(--success); }
        .drawer-tag.status-open { background: rgba(59, 130, 246, 0.15); color: var(--agent); }
        .drawer-tag.status-stale { background: rgba(107, 114, 128, 0.15); color: #6B7280; }
        .drawer-tag.status-archived { background: rgba(107, 114, 128, 0.15); color: #6B7280; }

        @keyframes dashFlow {
          to { stroke-dashoffset: -12; }
        }
        @keyframes dashFlowFast {
          to { stroke-dashoffset: -9; }
        }
        @keyframes breathe {
          0%, 100% { stroke-opacity: 0.15; }
          50% { stroke-opacity: 0.45; }
        }
        @keyframes hexBreathe {
          0%, 100% { stroke-opacity: 0.5; }
          50% { stroke-opacity: 1.0; }
        }
        @keyframes hive-spin {
          to { transform: rotate(360deg); }
        }

        .node-group { cursor: pointer; }
        .node-group:hover .hex-node { stroke-opacity: 1.0 !important; }
        .edge-visible { pointer-events: none; }
        .edge-flow {
          pointer-events: none;
          stroke-dasharray: 4 8;
          animation: dashFlow 2s linear infinite;
        }
        .edge-flow-fast {
          pointer-events: none;
          stroke-dasharray: 3 6;
          animation: dashFlowFast 1.2s linear infinite;
        }
        .edge-hit { pointer-events: stroke; cursor: pointer; }
        .node-ring {
          animation: breathe 4s ease-in-out infinite;
        }
        .hex-node {
          animation: hexBreathe 5s ease-in-out infinite;
        }

        /* Focus mode: focused node stroke highlight */
        .node-group.focused .hex-node {
          stroke-opacity: 1;
          stroke-width: 2.5;
        }

        .navbar .nav-inner { max-width: none; }
      `}</style>

      <div className="hive-page-wrapper">
        <div className="hive-controls">
          <div className="hive-tabs">
            <button
              className={`hive-tab${currentTab === 'value' ? ' active' : ''}`}
              onClick={() => handleTabChange('value')}
            >
              Value Network
            </button>
            <button
              className={`hive-tab${currentTab === 'lineage' ? ' active' : ''}`}
              onClick={() => handleTabChange('lineage')}
            >
              Problem Lineage
            </button>
          </div>
          <select
            className="hive-period"
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
          >
            <option value="24h">24 Hours</option>
            <option value="7d">7 Days</option>
            <option value="30d">30 Days</option>
            <option value="all">All Time</option>
          </select>
        </div>

        <div id="graph-container" style={{ position: 'relative' }}>
          <svg id="graph-svg" ref={svgRef} />
          {((currentTab === 'value' && !valueData?.nodes?.length) ||
            (currentTab === 'lineage' && !lineageData?.nodes?.length)) && (
            <div style={{
              position: 'absolute', inset: 0,
              display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
              color: 'var(--text-secondary)', fontSize: 15, fontStyle: 'italic',
              pointerEvents: 'none', gap: 16,
            }}>
              {(currentTab === 'value' ? valueLoading : lineageLoading) ? (
                <>
                  <div style={{
                    width: 48, height: 48, borderRadius: '50%',
                    border: '2px solid rgba(255,255,255,.06)',
                    borderTopColor: 'var(--success)',
                    animation: 'hive-spin 1s linear infinite',
                  }} />
                  Loading graph…
                </>
              ) : (
                'No graph data available for this period.'
              )}
            </div>
          )}
        </div>

        <div id="legend" className="glass-panel">
          <div className="legend-title">
            Domains
            <button
              id="legend-toggle"
              className={legendCollapsed ? 'collapsed' : ''}
              onClick={() => setLegendCollapsed((v) => !v)}
            >
              ▼
            </button>
          </div>
          <div id="legend-items" className={legendCollapsed ? 'hidden' : ''}>
            {Object.entries(DOMAIN_COLORS).map(([name, color]) => (
              <div className="legend-item" key={name}>
                <span className="legend-dot" style={{ background: color }} />
                {name}
              </div>
            ))}
          </div>
        </div>

        <div id="zoom-controls">
          <button className="zoom-btn" title="Zoom in" onClick={handleZoomIn}>+</button>
          <button className="zoom-btn" title="Zoom out" onClick={handleZoomOut}>−</button>
          <button className="zoom-btn" title="Reset view" onClick={handleZoomReset}>⟳</button>
        </div>

        <div id="hive-tooltip" ref={tooltipRef} />

        <div className="hive-drawer" ref={drawerRef}>
          <div ref={drawerContentRef} />
        </div>
      </div>
    </>
  );
}
