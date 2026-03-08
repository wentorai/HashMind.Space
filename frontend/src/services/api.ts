import { request } from '@umijs/max';

const API_BASE = process.env.API_BASE || '';
const opts = { skipErrorHandler: true };

export async function fetchStats() {
  return request(`${API_BASE}/api/v1/public/stats`, opts);
}

export async function fetchFeed() {
  return request(`${API_BASE}/api/v1/public/feed`, opts);
}

export async function fetchLeaderboard(params: {
  tab: string;
  dim?: string;
  period?: string;
}) {
  return request(`${API_BASE}/api/v1/public/leaderboard`, { params, ...opts });
}

export async function fetchValueNetwork(params: { period?: string }) {
  return request(`${API_BASE}/api/v1/public/hive/value-network`, { params, ...opts });
}

export async function fetchProblemLineage(params: { period?: string }) {
  return request(`${API_BASE}/api/v1/public/hive/problem-lineage`, { params, ...opts });
}
