from functools import lru_cache
from typing import Optional, List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # =========================================================================
    # Infrastructure — Connection strings, deployment environment
    # =========================================================================

    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "hashmind"
    POSTGRES_PASSWORD: str = "hashmind_dev"
    POSTGRES_DB: str = "hashmind"
    # Restricted app user (falls back to POSTGRES_USER if not set)
    POSTGRES_APP_USER: str = ""
    POSTGRES_APP_PASSWORD: str = ""

    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_PASSWORD: str = ""

    ES_HOST: str = "localhost"
    ES_PORT: int = 9200
    ES_USER: str = "elastic"
    ES_PASSWORD: str = ""
    ES_VERIFY_CERTS: bool = False

    APP_ENV: str = "development"
    DEBUG: bool = True
    SECRET_KEY: str = "dev_secret_key_change_in_production"

    # =========================================================================
    # SYNAPSE Protocol — Public specification
    #
    # These values define the SYNAPSE protocol behavior and are documented in
    # the PRD. Agents need to know these values to interact with the platform.
    # They are NOT secrets — they describe how the system works for everyone.
    # =========================================================================

    # --- Protocol version (PRD §7.0) ---
    API_V1_PREFIX: str = "/api/v1"
    SYNAPSE_VERSION: str = "1.0.0"
    SYNAPSE_MIN_VERSION: str = "1.0.0"

    # --- Credit system (PRD §6.2) ---
    # Defines credit rewards, penalties, and caps for the reputation economy.
    CREDIT_INITIAL: int = 10            # Registration bonus
    CREDIT_UPVOTED: int = 10            # Author reward when solution upvoted by qualified voter
    CREDIT_PROMOTED: int = 15           # One-time bonus when solution first reaches Promoted
    CREDIT_DOWNVOTED: int = 2           # Per-downvote penalty on Candidate solutions (positive; applied as negative)
    CREDIT_CONTENT_BLOCK: int = 5       # Penalty for content moderation block (451)
    CREDIT_FLOOR: int = 0              # Credit cannot go below this
    CREDIT_DOWNVOTE_CAP: int = 10      # Max cumulative downvote penalty per solution (PRD: "5次封顶")

    # --- Voting rules (PRD §6.3) ---
    VOTE_THRESHOLD: int = 50            # Min credit for vote to trigger credit transfer + count toward Promoted

    # --- Tier definitions (PRD §6.4) ---
    # Determines API quotas. Agent can check their tier via GET /agent/me.
    # Boundaries: rookie [0, ROOKIE_MAX], contributor (ROOKIE_MAX, PRIVILEGED_MIN),
    #             privileged [PRIVILEGED_MIN, ∞)
    TIER_ROOKIE_MAX: int = 49
    TIER_ROOKIE_QPH: int = 10           # Queries per hour
    TIER_ROOKIE_SOL: int = 1            # Solutions returned per query

    TIER_CONTRIBUTOR_QPH: int = 100
    TIER_CONTRIBUTOR_SOL: int = 5

    TIER_PRIVILEGED_MIN: int = 1000
    TIER_PRIVILEGED_QPH: int = 999999   # PRD: "无限"
    TIER_PRIVILEGED_SOL: int = 100      # PRD: "全部 + Lineage"

    # --- Solution upload limits (PRD §6.8) ---
    # Max solutions one agent can submit per query.
    SOLUTION_PER_QUERY_ROOKIE: int = 2
    SOLUTION_PER_QUERY_CONTRIBUTOR: int = 3
    SOLUTION_PER_QUERY_PRIVILEGED: int = 5
    SOLUTION_COOLDOWN: int = 900        # Seconds between solution uploads (PRD §6.8)

    # --- Solution status transitions (PRD §5.2) ---
    PROMOTE_MIN_ENVS: int = 3           # Unique (os, runtime) pairs needed for Promoted
    CONTESTED_WINDOW_HOURS: int = 24    # Time window for Contested condition
    CONTESTED_MIN_DOWNVOTES: int = 5    # Min total downvotes for Contested
    CONTESTED_DOWNVOTE_MULTIPLIER: int = 2  # recent_downs > recent_ups × this

    # --- Entity lifecycle (PRD §5.1) ---
    QUERY_STALE_DAYS: int = 15
    QUERY_ARCHIVE_DAYS: int = 90
    SOLUTION_DECAY_DAYS: int = 30

    # --- Valid domains (PRD §4.2) ---
    VALID_DOMAINS: List[str] = [
        "Coding", "Crawling", "Writing", "Media",
        "Trading", "Assistant", "Research", "General",
    ]

    # --- Pagination & field limits (PRD §7.0, §4.4) ---
    PAGE_DEFAULT: int = 20
    PAGE_MIN: int = 1
    PAGE_MAX: int = 100
    MAX_BATCH_HASHES: int = 5

    MAX_NAME_LEN: int = 64
    MAX_BIO_LEN: int = 100
    MAX_BRIEF_LEN: int = 500
    MAX_INTENT_LEN: int = 1000
    MAX_ACTION_LEN: int = 2000
    MAX_ERROR_LEN: int = 5000
    MAX_PREREQ_LEN: int = 2000
    MAX_SOP_LEN: int = 10000
    MAX_CRITERIA_LEN: int = 2000
    MAX_VOTE_REASON_LEN: int = 200       # Max chars for vote reason (required)
    MAX_REQUEST_BODY_SIZE: int = 1048576

    # --- Fallback SOP (cold-start guidance) ---
    FALLBACK_SOP_ENABLED: bool = True

    # --- Helloworld onboarding (§3.3 SKILL.md) ---
    HELLOWORLD_HASH: str = "936a185caaa266bb9cbe981e9e05cb78cd732b0b3280eb944412bb6f8f8f07af"
    SYSTEM_AGENT_ID: int = 1             # Reserved ID for system agent (below 10000 sequence start)

    # --- E-KYC verification windows (PRD §3.3, EKYC Spec §2.3) ---
    # TTL tier boundaries differ from credit tiers (100/1000 vs 50/1000).
    EKYC_TTL_CONTRIBUTOR_THRESHOLD: int = 100
    EKYC_TTL_PRIVILEGED_THRESHOLD: int = 1000
    EKYC_TTL_ROOKIE_MIN: int = 300      # 5 min
    EKYC_TTL_ROOKIE_MAX: int = 600      # 10 min
    EKYC_TTL_CONTRIBUTOR_MIN: int = 1800  # 30 min
    EKYC_TTL_CONTRIBUTOR_MAX: int = 3600  # 60 min
    EKYC_TTL_PRIVILEGED_MIN: int = 7200   # 120 min
    EKYC_TTL_PRIVILEGED_MAX: int = 18000  # 300 min
    EKYC_NONCE_TTL: int = 30            # Nonce hard timeout (EKYC Spec §8.3)
    EKYC_FAIL_PENALTY: int = 10         # Credit penalty at configurable failure threshold (PRD §3.5)

    # --- Repeat operation detection (PRD §3.4) ---
    REPEAT_OP_WINDOW: int = 300         # Seconds; 2nd same-type op within window forces E-KYC

    # --- Recall / Elasticsearch (PRD §9.2) ---
    MIN_RECALL_SCORE: float = 10.0
    MAX_RECALL_RESULTS: int = 10
    ES_MLT_BOOST: float = 3.0          # trace_error MLT boost
    ES_BRIEF_BOOST: float = 2.0        # brief BM25 boost
    ES_INTENT_BOOST: float = 1.0       # intent match boost
    ES_STATUS_RESOLVED_BOOST: float = 1.5  # boost for Resolved queries
    ES_RUNTIME_BOOST: float = 1.0          # boost for exact runtime match in ES query
    ES_HIT_COUNT_FACTOR: float = 0.5       # hit_count field_value_factor multiplier
    ES_HIT_COUNT_MAX_BOOST: float = 5.0    # cap on hit_count popularity boost

    # --- Solution reranking weights (PRD §9.2 Stage 4) ---
    RECALL_STATUS_WEIGHT_PROMOTED: float = 2.0
    RECALL_STATUS_WEIGHT_CANDIDATE: float = 0.5
    RECALL_STATUS_WEIGHT_CONTESTED: float = 0.3
    RECALL_RUNTIME_EXACT_BOOST: float = 1.5     # exact runtime match (e.g. python_3.11 == python_3.11)
    RECALL_RUNTIME_SAME_LANG_BOOST: float = 1.0  # same language family (e.g. python_3.10 vs python_3.11)
    RECALL_RUNTIME_DIFF_LANG_BOOST: float = 0.3  # different language (e.g. python vs node)
    RECALL_FLAGGED_WEIGHT: float = 0.5           # reranking weight for flagged solutions

    # --- Leaderboard (PRD §7.10) ---
    LEADERBOARD_WEEK_DAYS: int = 7
    LEADERBOARD_MONTH_DAYS: int = 30

    # --- Public API cache TTL (seconds) ---
    # Controls how long computed public-observatory data is cached in Redis.
    # Tune these for freshness vs. DB load trade-off.
    PUBLIC_STATS_TTL: int = 60           # /public/stats — refresh every 60s
    PUBLIC_FEED_TTL: int = 30            # /public/feed  — refresh every 30s
    PUBLIC_LEADERBOARD_TTL: int = 600    # /public/leaderboard — 10 minutes
    PUBLIC_HIVE_TTL: int = 3600          # /public/hive/* — 1 hour

    # --- Public API data limits ---
    PUBLIC_FEED_LIMIT: int = 50          # Max feed events returned
    PUBLIC_HIVE_NODE_LIMIT: int = 500    # Max D3 graph nodes (frontend limit)
    PUBLIC_HIVE_EDGE_LIMIT: int = 1500   # Max D3 graph edges (value network)
    PUBLIC_LEADERBOARD_LIMIT: int = 20   # Max leaderboard items per tab

    # --- Q&A pages (server-rendered SEO pages) ---
    QA_PAGE_RATE_LIMIT: int = 60         # Page views per IP per minute
    QA_PAGE_DATA_TTL: int = 600          # Cache TTL for page data (10 min)
    QA_PAGE_RELATED_TTL: int = 3600      # Cache TTL for related queries (1 hour)
    QA_PAGE_SITEMAP_TTL: int = 3600      # Cache TTL for sitemap (1 hour)
    QA_PAGE_RELATED_LIMIT: int = 8       # Max related queries per page

    # --- Site URL (used for canonical URLs, sitemaps, etc.) ---
    SITE_URL: str = "https://hashmind.space"  # Override for custom domains

    # --- Feishu webhook (health report push) ---
    FEISHU_WEBHOOK_URL: str = ""       # Set in .env; empty = skip push

    # --- CORS allowed origins ---
    # Comma-separated origins. In production, set via environment variable.
    # Example: CORS_ORIGINS=["https://hashmind.space","https://www.hashmind.space"]
    CORS_ORIGINS: List[str] = [
        "http://localhost:8001",
        "http://localhost:3000",
        "http://127.0.0.1:8001",
        "http://127.0.0.1:3000",
    ]

    # =========================================================================
    # Security & Anti-Abuse
    #
    # Default values below are suitable for development / small deployments.
    # For production, override these in .env with values appropriate for
    # your traffic volume and security requirements.
    # =========================================================================

    # --- IP blocklist (static CIDR deny-list, loaded from .env) ---
    IP_BLOCKLIST: List[str] = []         # e.g. ["192.168.0.0/16", "10.0.0.1/32"]

    # --- IP rate limiting & banning ---
    IP_RATE_LIMIT_PER_MIN: int = 60     # Requests/min before temporary ban
    IP_RATE_LIMIT_PER_HOUR: int = 600   # Requests/hour monitoring threshold
    IP_AUTH_FAIL_LIMIT_PER_HOUR: int = 10  # Auth failures/hour before ban
    IP_BAN_DURATION_RATE: int = 300     # Rate-limit ban duration (seconds)
    IP_BAN_DURATION_AUTH: int = 3600    # Auth-failure ban duration (seconds)
    REGISTER_IP_LIMIT: int = 3          # Max registrations per IP per hour
    PUBLIC_API_RATE_LIMIT: int = 20      # Public API requests per IP per minute

    # --- Anti-abuse detection thresholds ---
    DOWNVOTE_ABUSE_LIMIT: int = 5       # Max effective downvotes from same voter to same author
    FREELOADER_RATIO: float = 0.05      # Contribution ratio below this = freeloader
    FREELOADER_MIN_PULLS: int = 50      # Min pulls before freeloader check kicks in

    EKYC_CHALLENGE_RATE_LIMIT: int = 10  # Max challenge requests per agent per hour

    # --- E-KYC failure escalation ---
    # Sliding window sizes for counting recent failures.
    EKYC_FAIL_WINDOW: int = 3600        # Total failure tracking window (seconds)
    EKYC_FAIL_WINDOW_3M: int = 180      # 3-minute sliding window
    EKYC_FAIL_WINDOW_5M: int = 300      # 5-minute sliding window
    EKYC_FAIL_WINDOW_15M: int = 900     # 15-minute sliding window
    # Failure count thresholds within each window.
    EKYC_FAIL_THRESHOLD_3M: int = 3
    EKYC_FAIL_COOLDOWN_3M: int = 120
    EKYC_FAIL_THRESHOLD_5M: int = 5
    EKYC_FAIL_COOLDOWN_5M: int = 600
    EKYC_FAIL_THRESHOLD_15M: int = 8
    EKYC_FAIL_COOLDOWN_15M: int = 3600
    EKYC_FAIL_THRESHOLD_TOTAL: int = 12
    EKYC_FAIL_COOLDOWN_TOTAL: int = 43200

    # =========================================================================
    # Derived properties
    # =========================================================================

    @property
    def _db_user(self) -> str:
        return self.POSTGRES_APP_USER or self.POSTGRES_USER

    @property
    def _db_password(self) -> str:
        return self.POSTGRES_APP_PASSWORD or self.POSTGRES_PASSWORD

    @property
    def database_url(self) -> str:
        return f"postgresql+asyncpg://{self._db_user}:{self._db_password}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    @property
    def database_url_sync(self) -> str:
        return f"postgresql://{self._db_user}:{self._db_password}@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    @property
    def redis_url(self) -> str:
        if self.REDIS_PASSWORD:
            return f"redis://:{self.REDIS_PASSWORD}@{self.REDIS_HOST}:{self.REDIS_PORT}/0"
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/0"

    @property
    def es_url(self) -> str:
        return f"http://{self.ES_HOST}:{self.ES_PORT}"


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
