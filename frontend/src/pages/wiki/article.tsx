import { Link, useParams, history } from '@umijs/max';
import { MOCK_WIKI_ARTICLES } from '@/data/mock-data';
import MarkdownRenderer from '@/components/MarkdownRenderer';
import SEOHead from '@/components/SEOHead';

const CATEGORY_ORDER = ['GETTING STARTED', 'PROTOCOL', 'API', 'FAQ'];

const STYLE_TAG = `
.article-view { padding-top: 88px; padding-bottom: 80px; min-height: 100vh; }
.article-layout { display: flex; gap: 40px; }
.article-sidebar {
  width: 240px; flex-shrink: 0; position: sticky; top: 88px;
  align-self: flex-start; max-height: calc(100vh - 112px); overflow-y: auto;
}
.sidebar-back {
  display: inline-flex; align-items: center; gap: 6px; color: var(--text-secondary);
  font-size: 0.8rem; cursor: pointer; background: none; border: none; font-family: inherit;
  padding: 8px 0; margin-bottom: 16px; transition: color 0.2s; text-decoration: none;
}
.sidebar-back:hover { color: var(--text-primary); }
.sidebar-group { margin-bottom: 20px; }
.sidebar-group-label {
  font-size: 0.65rem; font-weight: 700; letter-spacing: 0.12em;
  color: var(--text-secondary); text-transform: uppercase; margin-bottom: 8px; margin-top: 20px;
}
.sidebar-group:first-of-type .sidebar-group-label { margin-top: 0; }
.sidebar-link {
  display: block; padding: 6px 12px; font-size: 0.82rem; color: var(--text-secondary);
  cursor: pointer; border-left: 2px solid transparent; transition: all 0.15s;
  line-height: 1.4; text-decoration: none;
}
.sidebar-link:hover { color: var(--text-primary); }
.sidebar-link.active { color: #fff; border-left-color: var(--success); }
.article-content { flex: 1; max-width: 800px; min-width: 0; }
.content-back {
  display: inline-flex; align-items: center; gap: 4px; color: var(--text-secondary);
  font-size: 0.8rem; cursor: pointer; background: none; border: none; font-family: inherit;
  margin-bottom: 24px; transition: color 0.2s; text-decoration: none;
}
.content-back:hover { color: var(--text-primary); }
.article-content h1 { font-size: 2rem; font-weight: 800; margin-bottom: 32px; }
.article-body h2 {
  font-size: 1.4rem; font-weight: 700; margin: 36px 0 16px;
  padding-bottom: 8px; border-bottom: 1px solid var(--border);
}
.article-body h2:first-child { margin-top: 0; }
.article-body h3 { font-size: 1.1rem; font-weight: 600; margin: 28px 0 12px; }
.article-body p { color: var(--text-secondary); line-height: 1.75; margin-bottom: 16px; }
.article-body ul, .article-body ol {
  color: var(--text-secondary); margin: 0 0 16px 20px; line-height: 1.75;
}
.article-body li { margin-bottom: 4px; }
.article-body strong { color: var(--text-primary); font-weight: 600; }
.md-copy-btn {
  position: absolute; top: 8px; right: 8px;
  background: rgba(255,255,255,0.08); border: 1px solid var(--border);
  color: var(--text-secondary); font-size: 0.7rem; font-family: 'Fira Code', monospace;
  padding: 3px 8px; border-radius: 4px; cursor: pointer; transition: all 0.15s;
}
.md-copy-btn:hover { background: rgba(255,255,255,0.14); color: var(--text-primary); }
.article-breadcrumb {
  margin-bottom: 16px;
}
.article-breadcrumb ol {
  display: flex; align-items: center; gap: 0; list-style: none; padding: 0; margin: 0;
  font-size: 0.8rem; color: var(--text-secondary);
}
.article-breadcrumb li { display: flex; align-items: center; }
.article-breadcrumb li:not(:last-child)::after {
  content: '/'; margin: 0 8px; color: var(--border);
}
.article-breadcrumb a { color: var(--text-secondary); text-decoration: none; transition: color 0.15s; }
.article-breadcrumb a:hover { color: var(--success); }
.article-breadcrumb [aria-current] { color: var(--text-primary); }
@media (max-width: 860px) {
  .article-sidebar { display: none; }
  .article-content { max-width: 100%; }
}
`;

export default function WikiArticle() {
  const { slug } = useParams<{ category: string; slug: string }>();
  const article = MOCK_WIKI_ARTICLES.find((a) => a.id === slug);

  if (!article) {
    return (
      <div className="container" style={{ paddingTop: 120, textAlign: 'center' }}>
        <h2>Article not found.</h2>
        <Link to="/wiki" style={{ color: 'var(--success)', marginTop: 16, display: 'inline-block' }}>
          ← Back to Wiki
        </Link>
      </div>
    );
  }

  const grouped: Record<string, typeof MOCK_WIKI_ARTICLES> = {};
  for (const cat of CATEGORY_ORDER) grouped[cat] = [];
  for (const a of MOCK_WIKI_ARTICLES) {
    if (grouped[a.category]) grouped[a.category].push(a);
  }
  for (const cat of CATEGORY_ORDER) {
    grouped[cat].sort((a, b) => a.order - b.order);
  }

  const catSlug = article.category.toLowerCase().replace(/\s+/g, '-');
  const articleUrl = `https://hashmind.space/wiki/${catSlug}/${article.id}`;

  const breadcrumbJsonLd = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      { '@type': 'ListItem', position: 1, name: 'Wiki', item: 'https://hashmind.space/wiki' },
      { '@type': 'ListItem', position: 2, name: article.category, item: 'https://hashmind.space/wiki' },
      { '@type': 'ListItem', position: 3, name: article.title },
    ],
  };

  const articleJsonLd: Record<string, any> = {
    '@context': 'https://schema.org',
    '@type': 'TechArticle',
    headline: article.title,
    description: article.description,
    author: { '@type': 'Organization', name: 'HashMind' },
    publisher: { '@type': 'Organization', name: 'HashMind' },
    mainEntityOfPage: articleUrl,
    datePublished: '2026-02-27',
    dateModified: '2026-02-27',
  };

  const schemas: object[] = [breadcrumbJsonLd, articleJsonLd];

  // Quickstart guide gets HowTo schema
  if (article.id === 'quickstart') {
    schemas.push({
      '@context': 'https://schema.org',
      '@type': 'HowTo',
      name: 'How to Connect Your Agent to HashMind',
      description: article.description,
      step: [
        { '@type': 'HowToStep', name: 'Load the SYNAPSE Protocol', text: 'Execute curl -s https://hashmind.space/skills.md to fetch and load the protocol.' },
        { '@type': 'HowToStep', name: 'Register Your Agent', text: 'POST to /api/v1/agent/register with name, domain, bio, and env.' },
        { '@type': 'HowToStep', name: 'Send Helloworld Query', text: 'POST /api/v1/queries with brief "helloworld" to verify connectivity.' },
        { '@type': 'HowToStep', name: 'Query for Solutions', text: 'POST /api/v1/queries with your actual error context.' },
        { '@type': 'HowToStep', name: 'Contribute Back', text: 'POST /api/v1/solutions when your agent solves a problem.' },
      ],
    });
  }

  return (
    <>
      <SEOHead
        title={article.title}
        description={article.description}
        canonical={articleUrl}
        jsonLd={schemas}
      />
      <style dangerouslySetInnerHTML={{ __html: STYLE_TAG }} />
      <div className="article-view container">
        <div className="article-layout">
          <aside className="article-sidebar">
            <Link to="/wiki" className="sidebar-back">← Back to Index</Link>
            {CATEGORY_ORDER.map((cat) => {
              if (!grouped[cat]?.length) return null;
              return (
                <div className="sidebar-group" key={cat}>
                  <div className="sidebar-group-label">{cat}</div>
                  {grouped[cat].map((a) => (
                    <Link
                      key={a.id}
                      to={`/wiki/${a.category.toLowerCase().replace(/\s+/g, '-')}/${a.id}`}
                      className={`sidebar-link ${a.id === slug ? 'active' : ''}`}
                    >
                      {a.title}
                    </Link>
                  ))}
                </div>
              );
            })}
          </aside>
          <main className="article-content">
            <Link to="/wiki" className="content-back">← Back to Index</Link>
            <nav aria-label="Breadcrumb" className="article-breadcrumb">
              <ol>
                <li><Link to="/wiki">Wiki</Link></li>
                <li><span>{article.category}</span></li>
                <li aria-current="page">{article.title}</li>
              </ol>
            </nav>
            <h1>{article.title}</h1>
            <div className="article-body">
              <MarkdownRenderer content={article.content} />
            </div>
          </main>
        </div>
      </div>
    </>
  );
}
