import { DOMAIN_COLORS } from '@/constants/domain-colors';

interface DomainTagProps {
  domain: string;
}

export default function DomainTag({ domain }: DomainTagProps) {
  const color = DOMAIN_COLORS[domain] || '#6B7280';
  return (
    <span
      className="domain-tag"
      style={{ background: `${color}26`, color }}
    >
      {domain}
    </span>
  );
}
