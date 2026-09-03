import os
from dotenv import load_dotenv

# Load values from .env file
load_dotenv()

# OpenAI / app settings
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.4-nano").strip()
OPENAI_REASONING_EFFORT = os.getenv("OPENAI_REASONING_EFFORT", "high").strip().lower()
APP_PORT = int(os.getenv("APP_PORT", "5000"))
MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "10"))
MAX_USER_MESSAGE_LENGTH = int(os.getenv("MAX_USER_MESSAGE_LENGTH", "1000"))

# Storage / database
SALES_TRAINING_FILE = "data/sales_training.json"
SUPPORT_TRAINING_FILE = "data/support_training.json"
DATABASE_PATH = os.getenv("DATABASE_PATH", "data/bot.db").strip()


def _is_unresolved_template(value: str) -> bool:
    return "${{" in value or "}}" in value


def _build_pg_conninfo_from_parts() -> str:
    host = os.getenv("PGHOST", "").strip()
    port = os.getenv("PGPORT", "").strip()
    database = os.getenv("PGDATABASE", "").strip()
    user = os.getenv("PGUSER", "").strip()
    password = os.getenv("PGPASSWORD", "").strip()

    if not all([host, port, database, user, password]):
        return ""

    sslmode = os.getenv("PGSSLMODE", "").strip()
    if not sslmode:
        if "proxy.rlwy.net" in host or "railway.app" in host:
            sslmode = "require"
        else:
            sslmode = "disable"

    return (
        f"host={host} port={port} dbname={database} "
        f"user={user} password={password} sslmode={sslmode}"
    )


def _resolve_database_url() -> str:
    raw_database_url = os.getenv("DATABASE_URL", "").strip()
    raw_public_database_url = os.getenv("DATABASE_PUBLIC_URL", "").strip()

    if raw_database_url and not _is_unresolved_template(raw_database_url):
        return raw_database_url

    if raw_public_database_url and not _is_unresolved_template(raw_public_database_url):
        return raw_public_database_url

    return _build_pg_conninfo_from_parts()


DATABASE_URL = _resolve_database_url()
DATABASE_BACKEND = os.getenv(
    "DATABASE_BACKEND",
    "postgres" if DATABASE_URL else "sqlite",
).strip().lower()


def database_runtime_summary() -> str:
    if DATABASE_BACKEND == "postgres":
        if DATABASE_URL:
            if "host=" in DATABASE_URL:
                parts = {
                    segment.split("=", 1)[0]: segment.split("=", 1)[1]
                    for segment in DATABASE_URL.split()
                    if "=" in segment
                }
                host = parts.get("host", "unknown")
                dbname = parts.get("dbname", "unknown")
                return f"postgres ({host}/{dbname})"

            sanitized = DATABASE_URL.split("@")[-1] if "@" in DATABASE_URL else DATABASE_URL
            return f"postgres ({sanitized})"

        return "postgres (missing connection info)"

    return f"sqlite ({DATABASE_PATH})"

# Admin auth
ADMIN_API_TOKEN = os.getenv("ADMIN_API_TOKEN", "").strip()

# Laravel / panel API (server-to-server): live client showcase URLs for sales prompts.
# List is maintained in your React admin + Laravel; bot only reads GET endpoint.
EBITANS_LARAVEL_API_BASE_URL = os.getenv("EBITANS_LARAVEL_API_BASE_URL", "").strip().rstrip("/")
EBITANS_LARAVEL_API_TOKEN = os.getenv("EBITANS_LARAVEL_API_TOKEN", "").strip()
EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH = os.getenv(
    "EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH",
    "/api/bot/sales/live-client-showcase-urls",
).strip()
if not EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH.startswith("/"):
    EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH = "/" + EBITANS_LARAVEL_LIVE_CLIENT_SHOWCASE_PATH
EBITANS_LARAVEL_API_TIMEOUT = int(os.getenv("EBITANS_LARAVEL_API_TIMEOUT", "12"))
EBITANS_LARAVEL_SHOWCASE_CACHE_SECONDS = int(os.getenv("EBITANS_LARAVEL_SHOWCASE_CACHE_SECONDS", "300"))

# eCommerceX sales assistant public assets (website, pricing page, intro video).
ECOMMERCEX_BRAND_NAME = os.getenv("ECOMMERCEX_BRAND_NAME", "eCommerceX").strip()
ECOMMERCEX_WEBSITE_URL = os.getenv("ECOMMERCEX_WEBSITE_URL", "https://ecommercex.store").strip().rstrip("/")
ECOMMERCEX_PRICING_URL = os.getenv(
    "ECOMMERCEX_PRICING_URL",
    f"{ECOMMERCEX_WEBSITE_URL}/pricing",
).strip().rstrip("/")
ECOMMERCEX_ADMIN_INTRO_VIDEO_URL = os.getenv(
    "ECOMMERCEX_ADMIN_INTRO_VIDEO_URL",
    "https://youtu.be/-kGWHaOpOAk",
).strip()
ECOMMERCEX_LARAVEL_PLANS_PATH = os.getenv(
    "ECOMMERCEX_LARAVEL_PLANS_PATH",
    "/react-admin-api/public/landing/plans",
).strip()
if not ECOMMERCEX_LARAVEL_PLANS_PATH.startswith("/"):
    ECOMMERCEX_LARAVEL_PLANS_PATH = "/" + ECOMMERCEX_LARAVEL_PLANS_PATH
SALES_REPLY_ENGINE_REMOTE_SYNC_ENABLED = os.getenv(
    "SALES_REPLY_ENGINE_REMOTE_SYNC_ENABLED",
    "1",
).strip().lower() not in {"0", "false", "no", "off"}
SALES_REPLY_ENGINE_REMOTE_CACHE_SECONDS = int(os.getenv("SALES_REPLY_ENGINE_REMOTE_CACHE_SECONDS", "10"))

# Static trust / credibility references used in trust-sensitive sales replies.
EBITANS_ABOUT_PAGE_URL = os.getenv(
    "EBITANS_ABOUT_PAGE_URL",
    "https://www.ebitans.com.bd/en/about",
).strip()
EBITANS_TRADE_LICENSE_PUBLIC_URL = os.getenv(
    "EBITANS_TRADE_LICENSE_PUBLIC_URL",
    "https://www.ebitans.com.bd/_next/static/media/eBitans-trade-licence.3d922f27.jpg",
).strip()
EBITANS_DBID_CERTIFICATE_PUBLIC_URL = os.getenv(
    "EBITANS_DBID_CERTIFICATE_PUBLIC_URL",
    "https://www.ebitans.com.bd/_next/static/media/DBID_eBitans.e6388d98.jpg",
).strip()
EBITANS_ICT_PORTFOLIO_NOTE = os.getenv(
    "EBITANS_ICT_PORTFOLIO_NOTE",
    "আমরা ICT ministry-এর একটি portfolio company।",
).strip()
EBITANS_INVESTOR_NOTE = os.getenv(
    "EBITANS_INVESTOR_NOTE",
    "আমাদের investor হচ্ছে BYLC।",
).strip()

# WhatsApp adapter settings
WHATSAPP_ADAPTER_MODE = os.getenv("WHATSAPP_ADAPTER_MODE", "whatsapp_gateway").strip().lower()
WHATSAPP_PROVIDER_NAME = os.getenv("WHATSAPP_PROVIDER_NAME", "whatsapp_gateway").strip()
WHATSAPP_DEFAULT_COUNTRY_CODE = os.getenv("WHATSAPP_DEFAULT_COUNTRY_CODE", "880").strip()


def _normalize_gateway_base_url(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    if not raw.startswith(("http://", "https://")):
        raw = f"https://{raw}"
    elif raw.startswith("http://") and (".railway.app" in raw or ".up.railway.app" in raw):
        raw = "https://" + raw[len("http://"):]
    return raw.rstrip("/")


WHATSAPP_GATEWAY_BASE_URL = _normalize_gateway_base_url(os.getenv("WHATSAPP_GATEWAY_BASE_URL", ""))
WHATSAPP_GATEWAY_API_SECRET = (
    os.getenv("API_SECRET", "").strip()
    or os.getenv("WHATSAPP_GATEWAY_API_SECRET", "").strip()
)
WHATSAPP_GATEWAY_TENANT_PROJECT_KEY = (
    os.getenv("WHATSAPP_GATEWAY_TENANT_PROJECT_KEY", "").strip()
    or os.getenv("WHATSAPP_PROJECT_KEY", "").strip()
    or os.getenv("APP_PROJECT_KEY", "").strip()
    or os.getenv("RAILWAY_SERVICE_NAME", "").strip()
    or "default"
)
WHATSAPP_GATEWAY_ALLOWED_TENANT_IDS = os.getenv(
    "WHATSAPP_GATEWAY_ALLOWED_TENANT_IDS",
    "79",
).strip()
# Bot's own WhatsApp number (digits only, e.g. 8801XXXXXXXXX). Used as a fallback
# self-message filter when the gateway does not include a fromMe flag.
WHATSAPP_BOT_NUMBER = os.getenv("WHATSAPP_BOT_NUMBER", "").strip()
WHATSAPP_GATEWAY_REQUEST_TIMEOUT = int(os.getenv("WHATSAPP_GATEWAY_REQUEST_TIMEOUT", "30"))
MANUAL_TAKEOVER_HOURS = float(os.getenv("MANUAL_TAKEOVER_HOURS", "2"))
# Outbound: POST to BASE_URL + path so WhatsApp shows “typing…” before auto-replies (gateway must support it).
WHATSAPP_GATEWAY_TYPING_ENABLED = os.getenv("WHATSAPP_GATEWAY_TYPING_ENABLED", "0").strip() == "1"
WHATSAPP_GATEWAY_TYPING_PATH = os.getenv("WHATSAPP_GATEWAY_TYPING_PATH", "/api/messages/typing").strip()
# Inbound read receipts (blue ticks for the customer): POST JSON to gateway (must match your gateway contract).
WHATSAPP_GATEWAY_READ_ENABLED = os.getenv("WHATSAPP_GATEWAY_READ_ENABLED", "1").strip() == "1"
WHATSAPP_GATEWAY_READ_PATH = os.getenv("WHATSAPP_GATEWAY_READ_PATH", "/api/messages/read").strip()
# Inbound: comma-separated webhook `event` names that carry chat presence / typing (empty = do not handle).
WHATSAPP_GATEWAY_CHAT_STATE_EVENTS = os.getenv(
    "WHATSAPP_GATEWAY_CHAT_STATE_EVENTS",
    "whatsapp.incoming_chat_state",
).strip()

# Incoming buffer: merge bursts before auto-reply (typing-aware vs fixed delay)
INCOMING_BUFFER_TYPING_AWARE = os.getenv("INCOMING_BUFFER_TYPING_AWARE", "1").strip() == "1"
INCOMING_BUFFER_WAIT_SECONDS = int(os.getenv("INCOMING_BUFFER_WAIT_SECONDS", "18"))
# Typing-aware: minimum seconds from first queued fragment before we consider replying (e.g. observe typing).
INCOMING_BUFFER_INITIAL_WAIT_SECONDS = float(os.getenv("INCOMING_BUFFER_INITIAL_WAIT_SECONDS", "6"))
INCOMING_BUFFER_DEBOUNCE_SECONDS = float(os.getenv("INCOMING_BUFFER_DEBOUNCE_SECONDS", "2.5"))
INCOMING_BUFFER_MAX_WAIT_SECONDS = float(os.getenv("INCOMING_BUFFER_MAX_WAIT_SECONDS", "120"))

HUMAN_REPLY_SIMULATION_ENABLED = os.getenv("HUMAN_REPLY_SIMULATION_ENABLED", "1").strip() == "1"
HUMAN_REPLY_MIN_DELAY_SECONDS = float(os.getenv("HUMAN_REPLY_MIN_DELAY_SECONDS", "1.2"))
HUMAN_REPLY_MAX_DELAY_SECONDS = float(os.getenv("HUMAN_REPLY_MAX_DELAY_SECONDS", "6"))
HUMAN_TYPING_WORDS_PER_MINUTE = float(os.getenv("HUMAN_TYPING_WORDS_PER_MINUTE", "42"))
HUMAN_REPLY_THINKING_BUFFER_SECONDS = float(os.getenv("HUMAN_REPLY_THINKING_BUFFER_SECONDS", "0.5"))

# Business hours
BUSINESS_TIMEZONE = os.getenv("BUSINESS_TIMEZONE", "Asia/Dhaka").strip()
BUSINESS_DAYS = os.getenv("BUSINESS_DAYS", "0,1,2,3,4,5,6").strip()
BUSINESS_HOURS_START = os.getenv("BUSINESS_HOURS_START", "09:00").strip()
BUSINESS_HOURS_END = os.getenv("BUSINESS_HOURS_END", "22:00").strip()
