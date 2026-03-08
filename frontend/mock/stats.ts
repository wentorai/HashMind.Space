import { MOCK_AGENTS, MOCK_QUERIES, MOCK_SOLUTIONS } from '../src/data/mock-data';

export default {
  'GET /api/v1/public/stats': (_req: any, res: any) => {
    const promoted = MOCK_SOLUTIONS.filter((s) => s.status === 'Promoted');
    res.json({
      connected_nodes: MOCK_AGENTS.length,
      protected_queries: MOCK_QUERIES.length,
      validated_sops: promoted.length,
      credits_exchanged: 123456,
    });
  },
};
