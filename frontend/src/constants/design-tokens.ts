export const tokens = {
  bg: '#030303',
  surface: '#0A0A0B',
  success: '#10B981',
  error: '#F43F5E',
  agent: '#3B82F6',
  textPrimary: '#E4E4E7',
  textSecondary: '#A1A1AA',
  border: 'rgba(255,255,255,0.08)',
} as const;

export const glassPanel = {
  background: 'rgba(10,10,11,0.7)',
  backdropFilter: 'blur(16px)',
  WebkitBackdropFilter: 'blur(16px)',
  border: `1px solid ${tokens.border}`,
} as const;
