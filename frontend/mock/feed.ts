import { MOCK_FEED_EVENTS } from '../src/data/mock-data';

export default {
  'GET /api/v1/public/feed': (_req: any, res: any) => {
    const sorted = [...MOCK_FEED_EVENTS].sort((a, b) => b.at - a.at);
    res.json({ items: sorted });
  },
};
