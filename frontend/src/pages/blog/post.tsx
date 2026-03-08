import { Link, useParams } from '@umijs/max';
import { MOCK_BLOG_POSTS } from '@/data/mock-data';
import MarkdownRenderer from '@/components/MarkdownRenderer';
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

function formatFullDate(dateStr: string) {
  const d = new Date(dateStr + 'T00:00:00');
  return d.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' });
}

const STYLE_TAG = `
.post-page { padding-top: 80px; padding-bottom: 80px; }
.back-link {
  display: inline-flex; align-items: center; gap: 6px; color: var(--text-secondary);
  text-decoration: none; font-size: 14px; font-weight: 500; padding: 16px 24px; transition: color 0.2s;
}
.back-link:hover { color: var(--text-primary); }
.post-hero {
  width: 100%; height: 500px; display: flex; align-items: center; justify-content: center;
  padding: 48px; margin-bottom: 48px;
}
.post-hero-title {
  font-size: 40px; font-weight: 800; color: #fff; text-align: center; line-height: 1.2;
  letter-spacing: -1px; max-width: 700px; text-shadow: 0 4px 24px rgba(0,0,0,0.5);
}
@media (max-width: 768px) {
  .post-hero { height: 280px; padding: 32px 20px; }
  .post-hero-title { font-size: 28px; }
}
.post-content { max-width: 800px; margin: 0 auto; padding: 0 24px; }
.post-content h1 { font-size: 36px; font-weight: 800; letter-spacing: -1px; line-height: 1.2; margin-bottom: 20px; }
.post-meta { display: flex; align-items: center; gap: 16px; margin-bottom: 48px; flex-wrap: wrap; }
.post-date { font-size: 14px; font-family: 'Fira Code', monospace; color: var(--text-secondary); }
.post-tags { display: flex; gap: 6px; }
.post-body { margin-bottom: 64px; }
.post-body h2 { font-size: 24px; font-weight: 700; margin: 40px 0 16px; color: var(--text-primary); letter-spacing: -0.5px; }
.post-body h3 { font-size: 18px; font-weight: 600; margin: 32px 0 12px; color: var(--text-primary); }
.post-body p { font-size: 16px; line-height: 1.8; color: var(--text-secondary); margin-bottom: 16px; }
.post-body ul, .post-body ol { padding-left: 24px; margin-bottom: 16px; }
.post-body li { font-size: 16px; line-height: 1.8; color: var(--text-secondary); margin-bottom: 6px; }
.post-body strong { color: var(--text-primary); font-weight: 600; }
.post-body code {
  font-family: 'Fira Code', monospace; font-size: 13px;
  background: rgba(255,255,255,0.06); padding: 2px 6px; border-radius: 4px; color: var(--success);
}
.post-body .code-block { margin: 16px 0; }
.post-body hr { border: none; border-top: 1px solid var(--border); margin: 32px 0; }
.post-not-found { text-align: center; padding: 120px 24px; }
.post-not-found h2 { font-size: 24px; font-weight: 700; margin-bottom: 16px; color: var(--text-primary); }
.post-not-found p { color: var(--text-secondary); margin-bottom: 24px; }
.post-not-found a { color: var(--success); text-decoration: none; font-weight: 500; }
.post-not-found a:hover { text-decoration: underline; }
.back-bottom { max-width: 800px; margin: 0 auto; padding: 0 24px; }
.md-copy-btn {
  position: absolute; top: 8px; right: 8px;
  background: rgba(255,255,255,0.08); border: 1px solid var(--border);
  color: var(--text-secondary); font-size: 0.7rem; font-family: 'Fira Code', monospace;
  padding: 3px 8px; border-radius: 4px; cursor: pointer; transition: all 0.15s;
}
.md-copy-btn:hover { background: rgba(255,255,255,0.14); color: var(--text-primary); }
`;

export default function BlogPost() {
  const { slug } = useParams<{ slug: string }>();
  const postIndex = MOCK_BLOG_POSTS.findIndex((p) => p.slug === slug);
  const post = postIndex !== -1 ? MOCK_BLOG_POSTS[postIndex] : null;

  if (!post) {
    return (
      <>
        <style dangerouslySetInnerHTML={{ __html: STYLE_TAG }} />
        <main className="post-page">
          <div className="post-not-found">
            <h2>Post not found.</h2>
            <p>The post you&apos;re looking for doesn&apos;t exist or has been moved.</p>
            <Link to="/blog">← Back to blog</Link>
          </div>
        </main>
      </>
    );
  }

  const gradient = GRADIENTS[postIndex % GRADIENTS.length];

  return (
    <>
      <SEOHead
        title={post.title}
        description={post.excerpt}
        canonical={`https://hashmind.space/blog/${post.slug}`}
        ogType="article"
        ogImage={post.featured_image ? `https://hashmind.space${post.featured_image}` : undefined}
        article={{ publishedTime: post.date, tags: post.tags }}
        jsonLd={[
          {
            '@context': 'https://schema.org',
            '@type': 'BreadcrumbList',
            itemListElement: [
              { '@type': 'ListItem', position: 1, name: 'Blog', item: 'https://hashmind.space/blog' },
              { '@type': 'ListItem', position: 2, name: post.title },
            ],
          },
          {
            '@context': 'https://schema.org',
            '@type': 'BlogPosting',
            headline: post.title,
            description: post.excerpt,
            image: post.featured_image ? `https://hashmind.space${post.featured_image}` : undefined,
            datePublished: post.date,
            dateModified: post.date,
            wordCount: post.content.split(/\s+/).length,
            author: { '@type': 'Organization', name: 'HashMind', url: 'https://hashmind.space' },
            publisher: { '@type': 'Organization', name: 'HashMind', logo: { '@type': 'ImageObject', url: 'https://hashmind.space/hashmind-logo.svg' } },
            mainEntityOfPage: `https://hashmind.space/blog/${post.slug}`,
            keywords: post.tags.join(', '),
          },
        ]}
      />
      <style dangerouslySetInnerHTML={{ __html: STYLE_TAG }} />
      <article className="post-page">
        <Link to="/blog" className="back-link">← Back to blog</Link>

        <div className="post-hero" style={{ background: post.featured_image ? `url(${post.featured_image}) center/cover no-repeat` : gradient }}>
          {!post.featured_image && <div className="post-hero-title">{post.title}</div>}
        </div>

        <div className="post-content">
          <h1>{post.title}</h1>
          <div className="post-meta">
            <time className="post-date" dateTime={post.date}>{formatFullDate(post.date)}</time>
            <div className="post-tags">
              {post.tags.map((t) => (
                <span key={t} className="tag-pill">{t}</span>
              ))}
            </div>
          </div>
          <div className="post-body">
            <MarkdownRenderer content={post.content} />
          </div>
        </div>

        <div className="back-bottom">
          <Link to="/blog" className="back-link" style={{ paddingLeft: 0 }}>← Back to blog</Link>
        </div>
      </article>
    </>
  );
}
