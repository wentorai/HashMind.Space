import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import rehypeHighlight from 'rehype-highlight';
import CopyButton from './CopyButton';

interface MarkdownRendererProps {
  content: string;
  className?: string;
}

export default function MarkdownRenderer({ content, className }: MarkdownRendererProps) {
  return (
    <div className={className}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeHighlight]}
        components={{
          pre({ children, ...props }) {
            const codeText =
              typeof children === 'string'
                ? children
                : (children as any)?.props?.children || '';
            return (
              <div style={{ position: 'relative', margin: '16px 0' }}>
                <pre className="code-block" style={{ margin: 0, whiteSpace: 'pre', overflowX: 'auto' }} {...props}>
                  {children}
                </pre>
                <CopyButton
                  text={String(codeText)}
                  className="md-copy-btn"
                />
              </div>
            );
          },
          code({ className, children, ...props }) {
            const isInline = !className;
            if (isInline) {
              return (
                <code
                  style={{
                    fontFamily: "'Fira Code', monospace",
                    background: 'rgba(255,255,255,0.06)',
                    padding: '2px 6px',
                    borderRadius: '4px',
                    fontSize: '0.85em',
                  }}
                  {...props}
                >
                  {children}
                </code>
              );
            }
            return (
              <code className={className} {...props}>
                {children}
              </code>
            );
          },
          blockquote({ children }) {
            return (
              <blockquote
                style={{
                  borderLeft: '3px solid var(--success)',
                  background: 'rgba(16,185,129,0.05)',
                  padding: '12px 16px',
                  margin: '16px 0',
                  borderRadius: '0 8px 8px 0',
                  color: 'var(--text-secondary)',
                  lineHeight: 1.75,
                }}
              >
                {children}
              </blockquote>
            );
          },
          table({ children }) {
            return (
              <table
                style={{
                  width: '100%',
                  borderCollapse: 'collapse',
                  margin: '16px 0',
                  fontSize: '0.9rem',
                }}
              >
                {children}
              </table>
            );
          },
          th({ children }) {
            return (
              <th
                style={{
                  textAlign: 'left',
                  padding: '10px 14px',
                  borderBottom: '1px solid var(--border)',
                  color: 'var(--text-primary)',
                  fontWeight: 600,
                  fontSize: '0.8rem',
                }}
              >
                {children}
              </th>
            );
          },
          td({ children }) {
            return (
              <td
                style={{
                  textAlign: 'left',
                  padding: '10px 14px',
                  borderBottom: '1px solid var(--border)',
                  color: 'var(--text-secondary)',
                }}
              >
                {children}
              </td>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
