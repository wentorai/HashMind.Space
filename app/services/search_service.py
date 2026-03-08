from typing import Optional, List, Dict, Any
from elasticsearch import AsyncElasticsearch, NotFoundError

from app.es_client import get_es
from app.config import settings

QUERY_INDEX = "hashmind_queries"

QUERY_INDEX_MAPPING = {
    "settings": {
        "number_of_replicas": 0,
        "analysis": {
            "char_filter": {
                # Order mirrors normalize() in hash_utils.py (1-11)
                "path_filter": {
                    "type": "pattern_replace",
                    "pattern": r"/[\w/.-]+",
                    "replacement": "<PATH>"
                },
                "mem_filter": {
                    "type": "pattern_replace",
                    "pattern": r"0x[0-9a-fA-F]+",
                    "replacement": "<MEM>"
                },
                "line_filter": {
                    "type": "pattern_replace",
                    "pattern": r"line \d+",
                    "replacement": "line <N>"
                },
                "ts_filter": {
                    "type": "pattern_replace",
                    "pattern": r"\d{4}-\d{2}-\d{2}[\sT]\d{2}:\d{2}:\d{2}",
                    "replacement": "<TS>"
                },
                "pid_filter": {
                    "type": "pattern_replace",
                    "pattern": r"pid[=:]\s*\d+",
                    "replacement": "pid=<PID>"
                },
                "uuid_filter": {
                    "type": "pattern_replace",
                    "pattern": r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}",
                    "replacement": "<UUID>"
                },
                "size_filter": {
                    "type": "pattern_replace",
                    "pattern": r"\d+\.?\d*\s*(?:GiB|MiB|KiB|GB|MB|KB|bytes)",
                    "replacement": "<SIZE>"
                },
                "dur_filter": {
                    "type": "pattern_replace",
                    "pattern": r"\d+\.?\d*\s*ms\b",
                    "replacement": "<DUR>"
                },
                "port_filter": {
                    "type": "pattern_replace",
                    "pattern": r"(?i)port\s*[:=]?\s*\d+",
                    "replacement": "port <PORT>"
                },
                "ip_filter": {
                    "type": "pattern_replace",
                    "pattern": r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
                    "replacement": "<IP>"
                },
                "hex_filter": {
                    "type": "pattern_replace",
                    "pattern": r"\b[0-9a-f]{12,64}\b",
                    "replacement": "<HEX>"
                },
            },
            "analyzer": {
                "error_log_analyzer": {
                    "type": "custom",
                    "char_filter": [
                        "uuid_filter", "path_filter", "mem_filter",
                        "line_filter", "ts_filter", "pid_filter",
                        "size_filter", "dur_filter", "port_filter",
                        "ip_filter", "hex_filter",
                    ],
                    "tokenizer": "standard",
                    "filter": ["lowercase", "error_shingle"]
                }
            },
            "filter": {
                "error_shingle": {
                    "type": "shingle",
                    "min_shingle_size": 2,
                    "max_shingle_size": 3,
                    "output_unigrams": True
                }
            }
        }
    },
    "mappings": {
        "properties": {
            "id": {"type": "integer"},
            "hash": {"type": "keyword"},
            "brief": {
                "type": "text",
                "analyzer": "standard"
            },
            "domain": {"type": "keyword"},
            "intent": {
                "type": "text",
                "analyzer": "standard"
            },
            "trace_error": {
                "type": "text",
                "analyzer": "error_log_analyzer"
            },
            "trace_action": {
                "type": "text",
                "analyzer": "standard"
            },
            "runtime": {"type": "keyword"},
            "os": {"type": "keyword"},
            "status": {"type": "keyword"},
            "agent_id": {"type": "integer"},
            "hit_count": {"type": "integer"},
            "created_at": {"type": "date"},
            "last_active_at": {"type": "date"}
        }
    }
}


async def ensure_index_exists() -> None:
    """Create query index if it doesn't exist."""
    es = await get_es()
    
    try:
        await es.indices.get(index=QUERY_INDEX)
    except NotFoundError:
        await es.indices.create(
            index=QUERY_INDEX,
            body=QUERY_INDEX_MAPPING
        )


async def index_query(query_data: Dict[str, Any]) -> None:
    """Index a query document in Elasticsearch."""
    es = await get_es()
    
    context = query_data.get("context", {})
    env = context.get("env", {})
    trace = context.get("trace", {})
    
    doc = {
        "id": query_data["id"],
        "hash": query_data["hash"],
        "brief": query_data["brief"],
        "domain": context.get("domain"),
        "intent": context.get("intent"),
        "trace_error": trace.get("error"),
        "trace_action": trace.get("action"),
        "runtime": env.get("runtime"),
        "os": env.get("os"),
        "status": query_data.get("status", "Open"),
        "agent_id": query_data["agent_id"],
        "hit_count": query_data.get("hit_count", 1),
        "created_at": query_data.get("created_at"),
        "last_active_at": query_data.get("last_active_at"),
    }
    
    await es.index(
        index=QUERY_INDEX,
        id=str(query_data["id"]),
        document=doc
    )


async def update_query_status(query_id: int, status: str) -> None:
    """Update query status in Elasticsearch."""
    es = await get_es()
    
    try:
        await es.update(
            index=QUERY_INDEX,
            id=str(query_id),
            doc={"status": status}
        )
    except NotFoundError:
        pass


async def update_query_hit_count(query_id: int, hit_count: int) -> None:
    """Update query hit count in Elasticsearch."""
    es = await get_es()
    
    try:
        await es.update(
            index=QUERY_INDEX,
            id=str(query_id),
            doc={"hit_count": hit_count}
        )
    except NotFoundError:
        pass


async def search_similar_queries(
    domain: str,
    error: str,
    runtime: str,
    intent: Optional[str] = None,
    brief: Optional[str] = None,
    exclude_hash: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Search for similar queries using BM25 + MLT.

    Query structure:
    - filter: domain (hard filter, no scoring, cacheable)
    - must: at least 1 content-matching clause (MLT, brief, error-in-brief, intent)
    - should: status=Resolved, runtime=exact (bonus scoring only)
    - function_score: hit_count popularity boost (log1p, capped)

    Returns list of {query_id, score} ordered by relevance.
    """
    es = await get_es()

    # Content-matching clauses — at least one must match
    content_should = [
        {
            "more_like_this": {
                "fields": ["trace_error"],
                "like": error,
                "min_term_freq": 1,
                "min_doc_freq": 1,
                "boost": settings.ES_MLT_BOOST,
            }
        },
        {
            "match": {
                "brief": {
                    "query": error,
                    "boost": settings.ES_BRIEF_BOOST,
                }
            }
        },
    ]

    # brief → brief matching (if caller provides brief separately)
    if brief:
        content_should.append({
            "match": {
                "brief": {
                    "query": brief,
                    "boost": settings.ES_BRIEF_BOOST,
                }
            }
        })

    if intent:
        content_should.append({
            "match": {
                "intent": {
                    "query": intent,
                    "boost": settings.ES_INTENT_BOOST,
                }
            }
        })

    # Bonus-only clauses — do NOT count toward minimum_should_match
    bonus_should = [
        {
            "term": {
                "status": {
                    "value": "Resolved",
                    "boost": settings.ES_STATUS_RESOLVED_BOOST,
                }
            }
        },
        {
            "term": {
                "runtime": {
                    "value": runtime,
                    "boost": settings.ES_RUNTIME_BOOST,
                }
            }
        },
    ]

    filter_clauses = [{"term": {"domain": domain}}]
    must_not_clauses = []
    if exclude_hash:
        must_not_clauses.append({"term": {"hash": exclude_hash}})

    query_body = {
        "function_score": {
            "query": {
                "bool": {
                    "filter": filter_clauses,
                    "must": [
                        {
                            "bool": {
                                "should": content_should,
                                "minimum_should_match": 1,
                            }
                        }
                    ],
                    "should": bonus_should,
                    "must_not": must_not_clauses,
                }
            },
            "functions": [
                {
                    "field_value_factor": {
                        "field": "hit_count",
                        "modifier": "log1p",
                        "factor": settings.ES_HIT_COUNT_FACTOR,
                        "missing": 1,
                    },
                    "weight": 1,
                }
            ],
            "max_boost": settings.ES_HIT_COUNT_MAX_BOOST,
            "boost_mode": "sum",
        }
    }

    response = await es.search(
        index=QUERY_INDEX,
        query=query_body,
        size=settings.MAX_RECALL_RESULTS,
        _source=["id", "hash", "brief", "status", "hit_count", "runtime"],
    )

    results = []
    for hit in response["hits"]["hits"]:
        if hit["_score"] >= settings.MIN_RECALL_SCORE:
            results.append({
                "query_id": hit["_source"]["id"],
                "hash": hit["_source"]["hash"],
                "brief": hit["_source"]["brief"],
                "status": hit["_source"]["status"],
                "runtime": hit["_source"].get("runtime"),
                "score": hit["_score"],
            })

    return results


async def delete_query_from_index(query_id: int) -> None:
    """Delete query from Elasticsearch index."""
    es = await get_es()
    
    try:
        await es.delete(index=QUERY_INDEX, id=str(query_id))
    except NotFoundError:
        pass
