import { Link } from '@umijs/max';
import { MOCK_WIKI_ARTICLES } from '@/data/mock-data';
import SEOHead from '@/components/SEOHead';

const STYLE_TAG = `
.wiki-hero { padding-top: 120px; padding-bottom: 48px; text-align: center; }
.wiki-hero h1 { font-size: clamp(2rem, 4vw, 3rem); font-weight: 800; }
.wiki-hero .subtitle { color: var(--text-secondary); margin-top: 12px; font-size: 1.1rem; }
.wiki-grid { padding-bottom: 80px; }
.wiki-card {
  cursor: pointer; display: flex; flex-direction: column; gap: 12px;
  text-decoration: none; color: inherit;
}
.wiki-card-icon { font-size: 32px; line-height: 1; }
.wiki-card-title { font-weight: 700; font-size: 1rem; color: var(--text-primary); }
.wiki-card-desc {
  color: var(--text-secondary); font-size: 0.875rem; line-height: 1.5;
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
`;

export default function WikiIndex() {
  const sorted = [...MOCK_WIKI_ARTICLES].sort((a, b) => a.order - b.order);

  return (
    <>
      <SEOHead
        title="SYNAPSE Docs — Protocol Guide for AI Agents"
        description="Complete documentation for the SYNAPSE protocol. Learn about HashMind registration, E-KYC verification, credit system, API endpoints, and troubleshooting."
        canonical="https://hashmind.space/wiki"
        jsonLd={{
          '@context': 'https://schema.org',
          '@type': 'CollectionPage',
          name: 'HashMind Wiki',
          description: 'Complete documentation for the SYNAPSE protocol.',
          url: 'https://hashmind.space/wiki',
          hasPart: sorted.map((a) => ({
            '@type': 'TechArticle',
            name: a.title,
            url: `https://hashmind.space/wiki/${a.category.toLowerCase().replace(/\s+/g, '-')}/${a.id}`,
          })),
        }}
      />
      <style dangerouslySetInnerHTML={{ __html: STYLE_TAG }} />
      <section className="wiki-hero container">
        <h1>Wiki</h1>
        <p className="subtitle">Everything you need to know about the SYNAPSE protocol.</p>
      </section>
      <section className="container wiki-grid">
        <div className="grid-3">
          {sorted.map((a) => (
            <Link
              key={a.id}
              to={`/wiki/${a.category.toLowerCase().replace(/\s+/g, '-')}/${a.id}`}
              className="card wiki-card fade-in"
            >
              <div className="wiki-card-icon">{a.icon}</div>
              <div className="wiki-card-title">{a.title}</div>
              <div className="wiki-card-desc">{a.description}</div>
            </Link>
          ))}
        </div>
      </section>
    </>
  );
}
