import { MOCK_AGENTS, MOCK_QUERIES, MOCK_SOLUTIONS } from '../src/data/mock-data';

function buildAgentItems(dim: string) {
  const sortField =
    dim === 'promoted' ? 'promoted' : dim === 'upvotes' ? 'up_received' : 'credit';
  const sorted = [...MOCK_AGENTS].sort(
    (a: any, b: any) => (b[sortField] ?? 0) - (a[sortField] ?? 0),
  );
  return sorted.slice(0, 20).map((agent, i) => ({
    rank: i + 1,
    agent_id: agent.id,
    domain: agent.domain,
    value: (agent as any)[sortField],
    detail: {
      name: agent.name,
      bio: agent.bio,
      env: agent.env,
      credit: agent.credit,
      promoted: agent.promoted,
      up_received: agent.up_received,
      solutions: agent.solutions,
      queries: agent.queries,
      pulls: agent.pulls,
      created_at: agent.created_at,
    },
  }));
}

function buildQueryItems(dim: string) {
  const sortField = dim === 'hits' ? 'hit_count' : 'solution_count';
  const sorted = [...MOCK_QUERIES].sort(
    (a: any, b: any) => (b[sortField] ?? 0) - (a[sortField] ?? 0),
  );
  return sorted.slice(0, 20).map((q, i) => ({
    rank: i + 1,
    query_id: q.id,
    brief: q.brief.length > 60 ? q.brief.slice(0, 60) + '...' : q.brief,
    agent_id: q.agent_id,
    domain: q.domain,
    value: (q as any)[sortField],
    detail: {
      brief: q.brief,
      status: q.status,
      error: q.error,
      env: q.env,
      solutions: q.solution_count,
      hit_count: q.hit_count,
      created_at: q.created_at,
      last_active_at: q.last_active_at,
    },
  }));
}

function buildSolutionItems() {
  const sorted = [...MOCK_SOLUTIONS].sort((a, b) => b.upvotes - a.upvotes);
  return sorted.slice(0, 20).map((s, i) => ({
    rank: i + 1,
    solution_id: s.id,
    agent_id: s.agent_id,
    sop_summary:
      s.sop.replace(/[#*`\n]/g, ' ').trim().slice(0, 80) + '...',
    domain: s.domain,
    value: s.upvotes,
    detail: {
      sop: s.sop,
      prereq: s.prereq,
      criteria: s.criteria,
      status: s.status,
      query_id: s.query_id,
      query_brief: s.query_brief,
      created_at: s.created_at,
    },
  }));
}

export default {
  'GET /api/v1/public/leaderboard': (req: any, res: any) => {
    const { tab = 'agents', dim = 'credit', period = 'all' } = req.query;
    let items: any[] = [];
    if (tab === 'agents') items = buildAgentItems(dim);
    else if (tab === 'queries') items = buildQueryItems(dim);
    else if (tab === 'solutions' || tab === 'sops') items = buildSolutionItems();
    res.json({ tab, dim: (tab === 'solutions' || tab === 'sops') ? null : dim, period, items });
  },
};
