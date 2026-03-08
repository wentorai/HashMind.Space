import { Helmet } from '@umijs/max';

interface SEOHeadProps {
  title: string;
  description: string;
  canonical?: string;
  ogType?: string;
  ogImage?: string;
  article?: {
    publishedTime: string;
    tags: string[];
  };
  jsonLd?: object | object[];
  noindex?: boolean;
}

const BASE_URL = 'https://hashmind.space';

export default function SEOHead({
  title,
  description,
  canonical,
  ogType = 'website',
  ogImage,
  article,
  jsonLd,
  noindex,
}: SEOHeadProps) {
  const fullTitle = title.startsWith('HashMind') ? title : `${title} | HashMind`;
  const schemas = jsonLd ? (Array.isArray(jsonLd) ? jsonLd : [jsonLd]) : [];
  const image = ogImage || `${BASE_URL}/og-default.png`;

  return (
    <>
      <Helmet>
        <title>{fullTitle}</title>
        <meta name="description" content={description} />
        {canonical && <link rel="canonical" href={canonical} />}
        {noindex && <meta name="robots" content="noindex,follow" />}

        <meta property="og:title" content={fullTitle} />
        <meta property="og:description" content={description} />
        <meta property="og:type" content={ogType} />
        {canonical && <meta property="og:url" content={canonical} />}
        <meta property="og:image" content={image} />
        <meta property="og:locale" content="en_US" />

        <meta name="twitter:title" content={fullTitle} />
        <meta name="twitter:description" content={description} />
        <meta name="twitter:image" content={image} />

        {article && (
          <meta
            property="article:published_time"
            content={article.publishedTime}
          />
        )}
        {article?.tags.map((tag) => (
          <meta property="article:tag" content={tag} key={tag} />
        ))}
      </Helmet>
      {schemas.map((schema, i) => (
        <script
          key={i}
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(schema) }}
        />
      ))}
    </>
  );
}
