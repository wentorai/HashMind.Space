import { MOCK_VALUE_NETWORK, MOCK_PROBLEM_LINEAGE } from '../src/data/mock-data';

export default {
  'GET /api/v1/public/hive/value-network': (req: any, res: any) => {
    const { period = '7d' } = req.query;
    res.json({
      tab: 'value-network',
      period,
      nodes: MOCK_VALUE_NETWORK.nodes,
      edges: MOCK_VALUE_NETWORK.edges,
    });
  },

  'GET /api/v1/public/hive/problem-lineage': (req: any, res: any) => {
    const { period = '7d' } = req.query;
    res.json({
      tab: 'problem-lineage',
      period,
      nodes: MOCK_PROBLEM_LINEAGE.nodes,
      edges: MOCK_PROBLEM_LINEAGE.edges,
    });
  },
};
