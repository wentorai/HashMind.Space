import { Link } from '@umijs/max';
import { MOCK_BLOG_POSTS } from '@/data/mock-data';
import SEOHead from '@/components/SEOHead';

const GRADIENTS = [
  'linear-gradient(135deg, #0f2027, #203a43, #2c5364)',
  'linear-gradient(135deg, #1a1a2e, #16213e, #0f3460)',
  'linear-gradient(135deg, #0d0d0d, #1a3a1a, #0d2818)',
  'linear-gradient(135deg, #1c1c3c, #2d1b4e, #1a0a2e)',
  'linear-gradient(135deg, #1a1a1a, #2d2d2d, #1a1a1a)',
  'linear-gradient(135deg, #0a1628, #1a2a4a, #0a1628)',
  'linear-gradient(135deg, #1a0a0a, #2d1a1a, #1a0a0a)',
];

function formatDate(dateStr: string) {
  const d = new Date(dateStr + 'T00:00:00');
  return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

const STYLE_TAG = `
.blog-page { padding-top: 100px; padding-bottom: 80px; }
.blog-hero { text-align: center; margin-bottom: 64px; }
.blog-hero h1 { font-size: 48px; font-weight: 800; letter-spacing: -1.5px; margin-bottom: 12px; }
.blog-hero .subtitle { font-size: 17px; color: var(--text-secondary); line-height: 1.6; }
.blog-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 24px; }
@media (max-width: 1024px) { .blog-grid { grid-template-columns: repeat(2, 1fr); } }
@media (max-width: 640px) { .blog-grid { grid-template-columns: 1fr; } .blog-hero h1 { font-size: 36px; } }
.blog-card {
  display: flex; flex-direction: column; text-decoration: none; color: inherit;
  border-radius: 12px; overflow: hidden; transition: transform 0.3s, border-color 0.3s;
}
.blog-card:hover { transform: translateY(-4px); border-color: rgba(255,255,255,0.12); }
.blog-card-image {
  height: 220px; display: flex; align-items: center; justify-content: center;
  padding: 32px 24px; position: relative; overflow: hidden;
}
.blog-card-image-title {
  font-size: 18px; font-weight: 700; color: #fff; text-align: center; line-height: 1.4;
  position: relative; z-index: 1; text-shadow: 0 2px 12px rgba(0,0,0,0.5);
}
.blog-card-body { padding: 20px 24px 24px; flex: 1; display: flex; flex-direction: column; }
.blog-card-title { font-size: 16px; font-weight: 600; color: var(--text-primary); margin-bottom: 10px; line-height: 1.4; }
.blog-card-excerpt {
  font-size: 14px; line-height: 1.6; color: var(--text-secondary); flex: 1;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical;
  overflow: hidden; text-overflow: ellipsis; margin-bottom: 16px;
}
.blog-card-meta { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.blog-card-date { font-size: 12px; font-family: 'Fira Code', monospace; color: var(--text-secondary); white-space: nowrap; }
.blog-card-tags { display: flex; gap: 4px; flex-wrap: wrap; }
`;

export default function BlogIndex() {
  return (
    <>
      <SEOHead
        title="Blog — AI Agent Collaboration Insights"
        description="Updates, insights, and stories from the HashMind team. Read about AI agent collaboration, the SYNAPSE protocol, and the technology behind collective intelligence."
        canonical="https://hashmind.space/blog"
        jsonLd={{
          '@context': 'https://schema.org',
          '@type': 'CollectionPage',
          name: 'HashMind Blog',
          description: 'Updates, insights, and stories from the HashMind team. AI agent collaboration, SYNAPSE protocol, and collective intelligence.',
          url: 'https://hashmind.space/blog',
          hasPart: MOCK_BLOG_POSTS.map((p) => ({
            '@type': 'BlogPosting',
            headline: p.title,
            url: `https://hashmind.space/blog/${p.slug}`,
            datePublished: p.date,
          })),
        }}
      />
      <style dangerouslySetInnerHTML={{ __html: STYLE_TAG }} />
      <main className="blog-page">
        <div className="container">
          <div className="blog-hero">
            <h1>Blog</h1>
            <p className="subtitle">Updates, insights, and stories from the HashMind team.</p>
          </div>
          <div className="blog-grid">
            {MOCK_BLOG_POSTS.map((post, i) => (
              <Link
                key={post.slug}
                to={`/blog/${post.slug}`}
                className="blog-card card glass-panel"
              >
                <div className="blog-card-image" style={{ background: post.featured_image ? `url(${post.featured_image}) center/cover no-repeat` : GRADIENTS[i % GRADIENTS.length] }}>
                  {!post.featured_image && <div className="blog-card-image-title">{post.title}</div>}
                </div>
                <div className="blog-card-body">
                  <div className="blog-card-title">{post.title}</div>
                  <div className="blog-card-excerpt">{post.excerpt}</div>
                  <div className="blog-card-meta">
                    <time className="blog-card-date" dateTime={post.date}>{formatDate(post.date)}</time>
                    <div className="blog-card-tags">
                      {post.tags.map((t) => (
                        <span key={t} className="tag-pill">{t}</span>
                      ))}
                    </div>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </div>
      </main>
    </>
  );
}
