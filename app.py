import os
import re
import threading
import time
import tempfile
from http.cookies import SimpleCookie
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from flask import Flask, request, jsonify, redirect, send_from_directory
from openai import OpenAI
import traceback
import requests

from bot.config import (
    APP_PORT,
    OPENAI_MODEL,
    OPENAI_REASONING_EFFORT,
    MAX_USER_MESSAGE_LENGTH,
    database_runtime_summary,
    EBITANS_LARAVEL_API_BASE_URL,
    WHATSAPP_GATEWAY_API_SECRET,
    WHATSAPP_BOT_NUMBER,
    INCOMING_BUFFER_WAIT_SECONDS,
    INCOMING_BUFFER_TYPING_AWARE,
    INCOMING_BUFFER_INITIAL_WAIT_SECONDS,
    INCOMING_BUFFER_DEBOUNCE_SECONDS,
    INCOMING_BUFFER_MAX_WAIT_SECONDS,
)
from bot.utils import normalize_text, truncate_text
from bot.db import init_db
from bot.auth import require_admin_token
from bot.memory import (
    get_sales_history,
    get_sales_history_records,
    save_sales_history,
    append_sales_history_message,
    delete_history_message_by_id,
    reset_sales_history,
    get_support_history,
    get_support_history_records,
    save_support_history,
    append_support_history_message,
    reset_support_history,
)
from bot.lead_manager import (
    upsert_lead,
    get_all_leads,
    get_lead_by_session,
    find_session_id_by_whatsapp_jid,
    set_lead_whatsapp_push_name,
    set_lead_whatsapp_jids,
    mark_followup_required,
    update_promised_payment_at,
    update_lead_status,
    set_auto_reply_enabled,
    update_irrelevant_message_state,
    update_unclear_message_streak,
)
from bot.followup_manager import (
    create_followup,
    get_pending_followups,
    mark_followup_sent,
)
from bot.followup_plan_manager import (
    ALLOWED_REASONS,
    ALLOWED_PRIORITIES,
    create_followup_plan,
    get_followup_plans,
    get_followup_plan_by_id,
    update_followup_plan_status,
    delete_followup_plan,
    mark_followup_plan_sent,
    auto_create_followup_plan_if_missing,
    cancel_pending_followup_plans,
)
from bot.tag_manager import (
    create_tag,
    get_all_tags,
    assign_tag_to_lead,
    remove_tag_from_lead,
    get_tags_for_lead,
    get_tag_rows_for_lead,
    get_leads_by_tag,
    was_tag_recently_removed_manually,
)
from bot.campaign_manager import (
    ALLOWED_CAMPAIGN_TYPES,
    create_campaign,
    get_all_campaigns,
    get_campaign_by_id,
    update_campaign_status,
    queue_campaign_recipients,
    get_campaign_recipients,
    mark_campaign_recipient_sent,
)
from bot.outbound_dispatcher import (
    ALLOWED_SOURCE_TYPES,
    ALLOWED_MESSAGE_TYPES,
    ALLOWED_OUTBOUND_STATUSES,
    queue_outbound_message,
    get_outbound_messages,
    get_latest_outbound_message,
    get_outbound_message_by_id,
    get_outbound_message_by_provider_id,
    get_recent_processing_bot_outbound,
    update_outbound_status,
    delete_outbound_message,
    cancel_pending_outbound_messages,
    queue_followup_to_outbound,
    queue_campaign_recipient_to_outbound,
    bulk_queue_pending_followups_to_outbound,
    bulk_queue_campaign_recipients_to_outbound,
)
from bot.sales.demo_followup import (
    maybe_send_sales_demo_customization_followup,
    maybe_queue_demo_interest_followup,
)
from bot.sales.demo_sites import DEMO_WEBSITE_GROUPS, EBITANS_THEMES_AND_DEMOS_URL
from bot.reply_feedback_manager import build_reply_feedback_context_block, build_pattern_blacklist_hint
from bot.sales.reply_guardrails import apply_reply_guardrails
from bot.sales.sales_followup_sequences import detect_escalation_request, detect_back_to_bot
from bot.sales.customer_success import (
    get_payment_handoff_message,
    get_onboarding_message,
)
from bot.sales.live_client_portfolio import get_live_client_showcase_items, get_live_client_showcase_urls
from bot.sales_content_library import build_sales_content_context_block, find_relevant_sales_content
from bot.sales.domain_manager import (
    build_domain_availability_reply,
    looks_like_domain_availability_question,
    looks_like_domain_price_question,
)
from bot.sales.direct_question_answers import (
    build_question_answer_contract,
    build_package_hosting_inclusion_answer,
    detect_primary_question_topic,
    looks_like_package_hosting_inclusion_question,
)
from bot.sales.trust_reassurance import (
    build_targeted_sales_proof_block,
    build_trust_context_block,
    maybe_send_sales_trust_reassurance_followup,
)
from bot.sales.lead_intelligence import (
    build_package_fit_summary,
    detect_explicit_package_selection,
    is_lower_package,
    normalize_package_key,
    package_display_name,
    recommend_package_for_context,
)
from bot.whatsapp_sender import (
    adapter_info,
    dispatch_one_outbound,
    dispatch_bulk_queued_outbound,
    maybe_mark_whatsapp_inbound_read,
)
from bot.auto_rules import (
    apply_automatic_tags_and_followups,
    auto_detect_smart_followup_candidates,
    detect_interaction_type,
    detect_promised_payment_at,
    get_followup_reasons_to_cancel_for_new_intent,
    sync_lead_tags_from_history,
)
from bot.webhook_dedupe import (
    has_processed_webhook,
    mark_webhook_processed,
)
from bot.whatsapp_gateway_webhook import (
    extract_whatsapp_gateway_notification,
    extract_whatsapp_gateway_call,
    extract_chat_state_for_realtime,
    jid_to_session_id,
    is_call_gateway_event,
    is_supported_gateway_event,
    is_chat_state_gateway_event,
    build_gateway_webhook_key,
    guess_bot_type_from_text,
)
from bot.whatsapp_tenant_guard import (
    allowed_whatsapp_gateway_tenant_ids,
    extract_whatsapp_gateway_tenant_id,
    is_allowed_whatsapp_gateway_tenant_id,
)
from bot.handoff_rules import (
    should_trigger_handoff,
    activate_handoff,
    resolve_handoff,
    is_handoff_active,
    handoff_reply_message,
    get_handoff_state,
)
from bot.manual_takeover import (
    activate_manual_takeover,
    is_manual_takeover_active,
    note_customer_message_during_takeover,
    release_expired_manual_takeovers,
)
from bot.moderation_rules import (
    contains_abuse,
    contains_link,
    is_irrelevant_message,
    is_service_related_message,
    is_unclear_text_message,
)
from bot.working_hours import (
    is_within_working_hours,
    working_hours_summary,
    after_hours_reply_message,
    handoff_after_hours_reply_message,
)
from bot.scheduler_rules import (
    run_due_followup_scheduler,
    run_due_handoff_reminder_scheduler,
)
from bot.operator_dashboard import get_operator_dashboard
from bot.learning_manager import (
    detect_learning_gap_reason,
    log_learning_question,
    get_learning_questions,
    get_learning_question_by_id,
    resolve_learning_question,
)
from bot.gender_hint import (
    infer_gender_from_whatsapp_push_name,
    infer_gender_hint,
    message_gender_respecting_sticky,
)
from bot.lead_memory_manager import (
    get_active_lead_memory,
    get_any_active_lead_memory,
    update_lead_memory_from_message,
    build_memory_context_block,
    run_lead_memory_maintenance,
)
from bot.realtime_events import emit_realtime_event
from bot.sales.prompt import get_sales_prompt
from bot.sales.conversation_flow import extract_personal_name_from_push_name, build_sales_pipeline_hint_block
from bot.sales.agent_persona import (
    get_or_assign_sales_agent_persona,
    build_sales_agent_persona_context,
    build_sales_agent_self_intro,
)
from bot.sales.overview_reply import (
    build_ebitans_overview_reply,
    build_service_intent_correction_reply,
    looks_like_ebitans_overview_request,
    looks_like_generic_service_info_request,
    looks_like_payment_topic_denial,
)
from bot.sales.conversion import maybe_append_sales_cta
from bot.sales.static_replies import detect_sales_static_reply
from bot.sales.trainer import (
    add_sales_training_data,
    build_sales_knowledge_block,
    get_sales_training_data,
    delete_sales_training_data,
)
from bot.support.prompt import SUPPORT_SYSTEM_PROMPT
from bot.support.static_replies import detect_support_static_reply
from bot.support.trainer import (
    add_support_training_data,
    build_support_knowledge_block,
    get_support_training_data,
    delete_support_training_data,
)
from bot.admin_api import register_admin_routes
from bot.app_settings import get_sales_prompt_variant
from bot.sales_v2.dispatcher import dispatch_sales_message
from bot.sales_v2.customer_tracker import (
    record_customer_inbound_event,
    refresh_customer_tracking,
)
from bot.sales_v2.whatsapp_lists import (
    handle_whatsapp_list_event,
    is_whatsapp_list_event,
)
from bot.customer_typing_state import set_customer_chat_presence, is_customer_chat_blocking
from bot.incoming_buffer_manager import (
    queue_incoming_message,
    get_due_incoming_batches,
    wait_for_incoming_buffer_ready,
    claim_incoming_batch,
    clear_incoming_buffer,
    mark_incoming_batch_processed,
    release_incoming_batch,
    merge_buffered_messages,
    iter_sessions_with_pending_incoming_buffer,
)
from bot.voice_transcript import classify_voice_transcript_quality

app = Flask(__name__)
app.config["JSON_AS_ASCII"] = False
try:
    app.json.ensure_ascii = False
except Exception:
    pass
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

init_db()
print(f"[startup] database backend: {database_runtime_summary()}")

INTERNAL_SCHEDULER_ENABLED = os.getenv("INTERNAL_SCHEDULER_ENABLED", "1").strip() == "1"
INTERNAL_SCHEDULER_INTERVAL_SECONDS = int(os.getenv("INTERNAL_SCHEDULER_INTERVAL_SECONDS", "30"))
IRRELEVANT_CHAT_DROP_THRESHOLD = int(os.getenv("IRRELEVANT_CHAT_DROP_THRESHOLD", "7"))
_internal_scheduler_started = False
_incoming_batch_workers: set[tuple[str, str]] = set()
APP_LOCAL_TIMEZONE = ZoneInfo(os.getenv("BUSINESS_TIMEZONE", "Asia/Dhaka"))
OPENAI_STT_MODEL = os.getenv("OPENAI_STT_MODEL", "gpt-4o-mini-transcribe").strip()
VOICE_DOWNLOAD_TIMEOUT_SECONDS = int(os.getenv("VOICE_DOWNLOAD_TIMEOUT_SECONDS", "45"))
FRONTEND_DIST_DIR = os.path.abspath(
    os.getenv(
        "FRONTEND_DIST_DIR",
        os.path.join(os.path.dirname(__file__), "frontend_dist"),
    )
)
FRONTEND_AUTH_COOKIE_DOMAIN = os.getenv(
    "WHATSAPP_REACT_COOKIE_DOMAIN",
    ".ebitans.com",
).strip() or None
FRONTEND_AUTH_EXCHANGE_TIMEOUT_SECONDS = int(
    os.getenv("WHATSAPP_AUTH_EXCHANGE_TIMEOUT_SECONDS", "30")
)


def _frontend_is_available() -> bool:
    return os.path.isfile(os.path.join(FRONTEND_DIST_DIR, "index.html"))


def _serve_frontend_index():
    response = send_from_directory(FRONTEND_DIST_DIR, "index.html")
    response.headers["Cache-Control"] = "no-cache"
    return response


def _extract_auth_cookie(response) -> tuple[str, str, int | None]:
    cookie_header = response.headers.get("Set-Cookie", "")
    parsed = SimpleCookie()
    parsed.load(cookie_header)

    configured_name = os.getenv(
        "WHATSAPP_REACT_COOKIE_NAME",
        "whatsapp_react_session",
    ).strip()
    morsel = parsed.get(configured_name)
    if morsel is None:
        return "", "", None

    max_age = None
    if morsel["max-age"]:
        try:
            max_age = int(morsel["max-age"])
        except ValueError:
            pass

    return configured_name, morsel.value, max_age

PACKAGE_DETAILS = {
    "basic": {"label": "Basic", "monthly": "849", "yearly": "10188", "limit": "50"},
    "standard": {"label": "Standard", "monthly": "1490", "yearly": "17880", "limit": "400"},
    "standard plus": {"label": "Standard Plus", "monthly": "2500", "yearly": "30000", "limit": "1000"},
    "premium": {"label": "Premium", "monthly": "3990", "yearly": "47880", "limit": "Unlimited"},
}

SPECIAL_OFFER_REPLY_VARIANTS = [
    "তবে আপনি চাইলে *{label}* প্যাকেজের yearly option-এ আমি আপনার জন্য personally একটা special offer manage করে দিতে পারি। মানে শুধু আপনার জন্যই একটু specialভাবে দেখার চেষ্টা করবো।",
    "আপনি যদি *{label}* প্যাকেজটা yearly নিতে চান, আমি personally আপনার জন্য একটা special offer arrange করার চেষ্টা করতে পারি। একদম আপনার case ধরেই দেখবো।",
    "yearly-তে গেলে *{label}* প্যাকেজের জন্য আমি আপনার হয়ে একটু special consideration নিয়ে কথা বলতে পারি। চাইলে শুধু আপনার জন্য একটা ভালো offer manage করার চেষ্টা করবো।",
    "monthly-তে price fixed থাকে, তবে *{label}* প্যাকেজ yearly নিলে আমি personally আপনার জন্য special offer-এর দিকটা দেখে দিতে পারি। একটু premiumভাবে handle করবো।",
    "আপনি চাইলে *{label}* প্যাকেজের yearly plan-এ আমি শুধু আপনার জন্য একটা exclusive offer manage করার চেষ্টা করতে পারি। আগে আপনার জন্য best side-টা দেখে নিই।",
]

ABOUT_EBITANS_REPLY_VARIANTS = [
    (
        "eBitans হলো একটি *AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম*{address_text}। "
        "এখান থেকে আপনি নিজের business-এর জন্য professional online store তৈরি করে product, order, customer, payment আর courier সব manage করতে পারবেন। "
        "সহজভাবে বললে, Facebook বা offline sale-কে নিজের brand website দিয়ে আরও professionalভাবে online-এ নেওয়ার solution।"
    ),
    (
        "সহজভাবে বললে{address_text}, eBitans হচ্ছে *AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম*। "
        "আপনি এখানে নিজের website বানিয়ে product upload, order/customer manage, payment gateway, courier integration আর design customization করতে পারবেন। "
        "মানে businessটা শুধু page-এর উপর না রেখে নিজের brand website-এ নিয়ে আসা যায়।"
    ),
    (
        "eBitans মূলত business owner-দের জন্য *AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম*। "
        "আমরা এমন website setup করতে help করি যেখানে product সাজানো, order নেওয়া, customer manage, payment gateway, courier আর reporting এক জায়গা থেকে করা যায়। "
        "যারা online sale আরও professional করতে চান, তাদের জন্যই serviceটা।"
    ),
    (
        "আমাদের serviceটা হলো{address_text} — eBitans দিয়ে একটি professional *ই-কমার্স ওয়েবসাইট* তৈরি ও manage করা। "
        "এটা *AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম*, তাই product, order, payment, courier, customer আর design control এক জায়গা থেকেই পাওয়া যায়। "
        "ফলে আপনার business online-এ আরও trusted আর organized দেখায়।"
    ),
    (
        "eBitans কে আপনি নিজের online business-এর website system বলতে পারেন{address_text}। "
        "এটা একটি *AI পাওয়ার্ড ই-কমার্স ওয়েবসাইট তৈরির প্ল্যাটফর্ম*, যেখানে website তৈরি থেকে product upload, order, payment, courier আর support পর্যন্ত সবকিছু manage করা যায়। "
        "লক্ষ্য হলো আপনার business-কে professional brand website-এর মাধ্যমে sale-ready করা।"
    ),
]

PRICE_DISCOVERY_REPLY_VARIANTS = [
    "বর্তমানে আমাদের কিছু offer চলছে। বিস্তারিত জানতে চাইলে আপনার mobile number এবং কথা বলার suitable time share করে রাখুন, আমাদের প্রতিনিধি call করে package/offer details বুঝিয়ে বলবেন।",
    "এই মুহূর্তে package অনুযায়ী কিছু special offer available আছে। আপনার mobile number আর convenient time দিলে আমাদের representative call করে আপনার need অনুযায়ী details share করবেন।",
    "Price/offer details এখন representative call-এর মাধ্যমে bestভাবে explain করা হচ্ছে। আপনার mobile number এবং কখন কথা বলা সুবিধা হবে জানালে team থেকে call করে পুরোটা বুঝিয়ে দেবে।",
    "বর্তমান offer ও suitable package নিয়ে বিস্তারিত জানতে আপনার contact number এবং preferred call time share করুন। আমাদের প্রতিনিধি আপনাকে call করে পরিষ্কারভাবে সব details জানাবে।",
]

PACKAGE_RECOMMENDATION_REPLY_VARIANTS = [
    (
        "আপনার যদি *{range_text} product* থাকে, তাহলে *{label}* প্যাকেজ ভালো fit হবে। "
        "{reason} বর্তমান offer details জানতে আপনার mobile number ও suitable time দিলে আমাদের প্রতিনিধি call করে বুঝিয়ে বলবেন।"
    ),
    (
        "*{range_text} product* ধরলে আমি safe side থেকে *{label}* suggest করব। "
        "{reason} package/offer details call-এ clear করে বলা ভালো হবে; আপনার number আর convenient time share করবেন?"
    ),
    (
        "এই range-এর জন্য *{label}* প্যাকেজটাই practical হবে। "
        "{reason} এখন কিছু offer চলছে, বিস্তারিত জানাতে আমাদের representative আপনার সাথে call-এ কথা বলতে পারবেন।"
    ),
    (
        "আপনার product count *{range_text}* হলে *{label}* দিয়েই শুরু করা ভালো। "
        "{reason} আপনার mobile number ও suitable time দিলে team থেকে call করে offer details জানাবে।"
    ),
]

MONTHLY_RENEW_REPLY_VARIANTS = [
    (
        "মাসিক প্যাকেজ নিলে যতদিন website active রাখতে চান, ততদিন প্রতি মাসে renew করতে হবে। "
        "বর্তমান offer ও renew details জানতে আপনার mobile number এবং suitable time share করলে representative call করে পরিষ্কারভাবে বুঝিয়ে বলবেন।"
    ),
    (
        "জি, monthly plan হলে প্রতি মাসে renew করতে হয়। "
        "package-wise offer/renew details এখন call-এ explain করা হচ্ছে; আপনার number ও কথা বলার convenient time দিলে team contact করবে।"
    ),
    (
        "মাসিকভাবে নিলে paymentটা monthly চলবে—যতদিন service ব্যবহার করবেন, ততদিন renew করবেন। "
        "আপনার need অনুযায়ী exact offer জানতে mobile number আর suitable time share করে রাখুন।"
    ),
    (
        "Monthly package subscription-এর মতো কাজ করে। "
        "বর্তমান offer details আমাদের representative call করে সুন্দরভাবে বুঝিয়ে দিতে পারবেন।"
    ),
]

ONE_TIME_YEARLY_REPLY_VARIANTS = [
    (
        "একবারে নেওয়ার জন্য আপনি *Yearly Plan* নিতে পারেন। "
        "তাহলে প্রতি মাসে আলাদা renew করার ঝামেলা থাকবে না, একবার payment করলেই *1 বছরের জন্য* website active থাকবে। "
        "বর্তমান yearly offer জানতে আপনার mobile number ও suitable time share করুন, representative call করে details জানাবেন।"
    ),
    (
        "জি, monthly না নিয়ে একবারে yearly নেওয়ার option আছে। "
        "এই মুহূর্তে yearly side-এ কিছু offer চলছে; বিস্তারিত call-এ explain করলে সবচেয়ে clear হবে।"
    ),
    (
        "একবারে payment করতে চাইলে yearly plan সবচেয়ে clean option। "
        "আপনার mobile number আর convenient time দিলে team থেকে call করে offer details share করবে।"
    ),
    (
        "হ্যাঁ, একবারে নেওয়া যাবে yearly হিসেবে। "
        "current offer details জানতে আপনার contact number ও suitable time share করে রাখুন।"
    ),
]


KNOWN_FACT_QUESTION_RULES = [
    {
        "memory_key": "business_type",
        "patterns": [
            r"আপনি কী ধরনের (?:ব্যবসা|business) করেন\??",
            r"কি ধরনের (?:ব্যবসা|business) করেন\??",
            r"কোন ধরনের (?:ব্যবসা|business) করেন\??",
            r"what kind of business.*\??",
        ],
    },
    {
        "memory_key": "sku_count",
        "patterns": [
            r"আনুমানিক (?:কয়টা|কয়টা|কতগুলো|কতটি) (?:product|পণ্য|sku) থাকবে\??",
            r"(?:কয়টা|কয়টা|কতগুলো|কতটি) (?:product|পণ্য|sku) (?:আছে|থাকবে)\??",
            r"how many (?:products|sku).*",
        ],
    },
    {
        "memory_key": "suggested_package",
        "patterns": [
            r"কোন package.*\??",
            r"কোন প্যাকেজ.*\??",
            r"which package.*\??",
        ],
    },
]

PRICE_QUESTION_PATTERNS = [
    r"\bprice\b",
    r"\bpricing\b",
    r"\bcost\b",
    r"\bmonthly\b",
    r"\byearly\b",
    r"দাম",
    r"প্রাইস",
    r"কত টাকা",
    r"price koto",
]

MONTHLY_RENEW_QUESTION_PATTERNS = [
    r"masik\s+plan.*(?:koto|koto mas|kotodin|taka diye jete)",
    r"monthly\s+plan.*(?:how long|koto|renew|continue)",
    r"(?:প্রতি|প্রত্যেক)\s+মাসে\s+(?:টাকা|পেমেন্ট|payment)",
    r"মাসিক\s+(?:প্ল্যান|প্যাকেজ).*(?:কতদিন|কত মাস|renew|রিনিউ|টাকা)",
    r"কত\s+মাস\s+টাকা\s+দিয়ে\s+যেতে\s+হবে",
]

ONE_TIME_OR_YEARLY_QUESTION_PATTERNS = [
    r"ekbare\s+(?:niye|payment|nile|deya|dewar)",
    r"একবারে\s+(?:নিতে|নিলে|নেওয়ার|পেমেন্ট|দিতে)",
    r"one\s*time\s+(?:payment|pay)",
    r"lifetime",
    r"yearly\s+(?:nile|plan|payment)",
    r"বাৎসরিক\s+(?:প্ল্যান|প্যাকেজ|নিলে|নেওয়া)",
]

OFFER_REQUEST_PATTERNS = [
    r"\boffer\b",
    r"\bdiscount\b",
    r"কম\s*(?:হবে|করেন|করা|দেন|রাখেন)",
    r"কমিয়ে\s*দেন",
    r"কমান",
    r"last\s*price",
    r"best\s*price",
    r"special\s*price",
    r"দাম\s*কম",
    r"দাম\s*বেশি",
    r"অফার",
    r"ডিসকাউন্ট",
    r"price\s*kom",
]

OFFER_TOTAL_PRICE_PATTERNS = [
    r"offer.*(?:mot|মোট|total|final)",
    r"discount.*(?:mot|মোট|total|final)",
    r"(?:mot|মোট|total|final)\s*(?:koto|কত)",
    r"(?:kom[ea]?|কমে)\s*(?:koto|কত)",
    r"discount\s*er\s*por.*(?:koto|total|mot)",
    r"offer\s*er\s*por.*(?:koto|total|mot)",
    r"offer\s*korle.*(?:koto|total|mot)",
    r"discount\s*dile.*(?:koto|total|mot)",
    r"final\s*price",
    r"special\s*price",
    r"offer.*price",
    r"discounted\s*price",
]

PACKAGE_CHOICE_PATTERNS = [
    r"কোনটা\s+(?:নিবেন|নেবেন|হবে)",
    r"কোনটি\s+(?:নিবেন|নেবেন|হবে)",
    r"which\s+one",
    r"choose",
]

STAFF_TEAM_PATTERNS = [
    r"staff",
    r"team\s*(?:size)?",
    r"কতজন\s*(?:staff|team|কাজ করবে)",
    r"team[- ]?e\s+কতজন",
]

BUSINESS_TYPE_ASK_PATTERNS = [
    r"কী ধরনের\s*(?:ব্যবসা|business)",
    r"কি ধরনের\s*(?:ব্যবসা|business)",
    r"কোন ধরনের\s*(?:ব্যবসা|business)",
    r"what kind of\s*(?:business|product)",
    r"business type",
    r"ব্যবসার ধরন",
]

SKU_ASK_PATTERNS = [
    r"কয়টা\s*(?:product|পণ্য|sku)",
    r"কয়টা\s*(?:product|পণ্য|sku)",
    r"কতগুলো\s*(?:product|পণ্য|sku)",
    r"কতটা\s*(?:product|পণ্য|sku)",
    r"how many\s*(?:products|product|sku)",
    r"product.*কত",
]

PLATFORM_STATUS_ASK_PATTERNS = [
    r"(?:শুধু\s*)?facebook\s*(?:থেকে)?\s*(?:sell|sale)",
    r"ফেসবুক\s*(?:থেকে)?\s*(?:সেল|বিক্রি)",
    r"আগে\s*(?:থেকে)?\s*(?:website|ওয়েবসাইট|ওয়েবসাইট)",
    r"already\s*(?:website|site)",
    r"website\s*(?:আছে|ache)",
]

PAYMENT_METHOD_ASK_PATTERNS = [
    r"cod.*online\s*payment",
    r"online\s*payment.*cod",
    r"payment\s*gateway",
    r"অনলাইন\s*পেমেন্ট",
    r"cash\s*on\s*delivery",
    r"\bcod\b",
]

SYSTEM_EXPLAIN_PATTERNS = [
    r"বিস্তারিত",
    r"\bdetails?\b",
    r"\bexplain\b",
    r"(?:কিভাবে|কীভাবে|kibhabe|kivabe).*(?:কাজ|kaj|work|চলবে|cholbe)",
    r"(?:website|ওয়েবসাইট|ওয়েবসাইট).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|কেমন|kemon)",
    r"(?:order|অর্ডার).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|asbe|আসবে|manage)",
    r"(?:admin panel|এডমিন|অ্যাডমিন|management|ম্যানেজ).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|করব|করবো|manage)",
    r"(?:payment method|পেমেন্ট মেথড|payment system).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|চলবে|কাজ)",
    r"(?:courier|delivery|কুরিয়ার|কুরিয়ার|ডেলিভারি).*(?:কিভাবে|কীভাবে|kibhabe|kivabe|manage|চলবে)",
    r"(?:সব|sob).*(?:বলুন|bolen|bolun|বলেন|details|explain)",
]

DESIGN_REFERENCE_ASK_PATTERNS = [
    r"reference\s*(?:design|website|site)",
    r"রেফারেন্স\s*(?:ডিজাইন|ওয়েবসাইট|ওয়েবসাইট|সাইট)",
    r"design\s*(?:reference|পছন্দ)",
    r"কেমন\s*design",
]

CUSTOMER_NAME_ASK_PATTERNS = [
    r"আপনার\s*নাম",
    r"নামটা",
    r"what\s*is\s*your\s*name",
    r"your\s*name",
]

GENERIC_PROBING_QUESTION_PATTERNS = [
    r"বলুন,\s*(?:কী|কি)\s*জানতে\s*চাচ্ছেন",
    r"(?:আরও|আরো)\s*(?:কিছু)?\s*জানতে\s*চান",
    r"(?:কী|কি)\s*ভাবে\s*help\s*করতে\s*পারি",
    r"how\s*can\s*i\s*help",
    r"details\s*বলুন",
]

CONFUSION_PATTERNS = [
    r"\bbujhi nai\b",
    r"\bbujhlam na\b",
    r"\bbujte par(?:i|si) na\b",
    r"\bbujhte par(?:i|si) na\b",
    r"\bbujhte pari nai\b",
    r"\bki boltesen\b",
    r"\bki bolchen\b",
    r"\bami to boli nai\b",
    r"\bnijer mon moton\b",
    r"\bnijer moto\b",
    r"\bsame kotha\b",
    r"\bbar bar\b",
    r"বুঝি নাই",
    r"বুঝলাম না",
    r"কি বলতেছেন",
    r"কি বলছেন",
    r"আমি তো বলি নাই",
    r"নিজের মন মতো",
    r"বারবার",
]

GREETING_ONLY_PATTERNS = [
    r"\bassalamualaikum\b",
    r"\bassalamuyalakum\b",
    r"\bassalamuyalaikum\b",
    r"\bassalamu alaikum\b",
    r"\bwalaikum assalam\b",
    r"\bhi\b",
    r"\bhello\b",
    r"\bhey\b",
    r"আসসালামুয়ালাইকুম",
    r"আস্সালামুয়ালাইকুম",
    r"ওয়ালাইকুম আসসালাম",
    r"হ্যালো",
    r"হাই",
    r"নমস্কার",
    r"নমষ্কার",
]

RELATION_FOLLOWUP_PATTERNS = [
    r"^\s*(?:and\s+)?apni[?.! ]*\s*$",
    r"^\s*আর?\s*আপনি[?.! ]*\s*$",
    r"^\s*apni\s+kemon\s+asen[?.! ]*\s*$",
    r"^\s*আপনি\s+কেমন\s+আছেন[?.! ]*\s*$",
    r"^\s*apnr?[?.! ]*\s*$",
    r".*\balhamdulillah\b.*\bapni\b.*",
    r".*আলহামদুলিল্লাহ.*আপনি.*",
]

AVAILABILITY_PING_PATTERNS = [
    r"^\s*(?:hello|hi|hey|হ্যালো|হাই)?\s*(?:vai|ভাই|ভাইজান|apu|আপু|sir)?\s*achen[?.! ]*\s*$",
    r"^\s*(?:hello|hi|hey|হ্যালো|হাই)?\s*(?:vai|ভাই|ভাইজান|apu|আপু|sir)?\s*asen[?.! ]*\s*$",
    r"^\s*(?:hello|hi|hey|হ্যালো|হাই)?\s*(?:vai|ভাই|ভাইজান|apu|আপু|sir)?\s*আছেন[?.! ]*\s*$",
    r"^\s*(?:hello|hi|hey|হ্যালো|হাই)?\s*(?:vai|ভাই|ভাইজান|apu|আপু|sir)?\s*আসেন[?.! ]*\s*$",
    r"^\s*এছেন[?.! ]*\s*$",
]

SUPPORT_CONTACT_REPLY = "সাপোর্ট টিম:: https://wa.me/+8801886515578"
SUPPORT_CONTACT_PATTERNS = [
    r"(?:support|সাপোর্ট).{0,40}(?:team|টিম|number|num|নম্বর|নাম্বার|contact|যোগাযোগ|whatsapp|হোয়াটসঅ্যাপ|হোয়াটসঅ্যাপ)",
    r"(?:number|num|নম্বর|নাম্বার|contact|যোগাযোগ).{0,40}(?:support|সাপোর্ট)",
    r"(?:support|সাপোর্ট)\s*(?:er|এর|এর\s*জন্য)?\s*(?:number|num|নম্বর|নাম্বার)\s*(?:den|দেন|দিন)?",
]

WEBSITE_INTENT_PATTERNS = [
    r"\bwebsite\s+(?:banate|korte)\s+(?:chacchi|chachchi|chacchilam|chachchilam)\b",
    r"\bekta\s+website\b",
    r"ওয়েবসাইট\s+(?:বানাতে|করতে)\s+(?:চাচ্ছি|চাচ্ছিলাম)",
    r"একটা\s+ওয়েবসাইট",
]

DELIVERY_TIMELINE_PATTERNS = [
    r"(?:কত|কয়|কয়)\s*দিন.*(?:লাগবে|সময়|সময়)",
    r"(?:কখন|কবে).*(?:পাব|হাতে পাব|ডেলিভারি|ready|রেডি)",
    r"(?:develop|development|ডেভেলপ).*(?:time|সময়|সময়|কত)",
    r"(?:setup|সেটআপ).*(?:কত|কয়|কয়|দিন|time|সময়|সময়)",
    r"(?:website|ওয়েবসাইট).*(?:ready|রেডি|deliver|ডেলিভার|হাতে)",
    r"how\s+long.*(?:website|setup|develop)",
]

ABOUT_EBITANS_PATTERNS = [
    r"(?:what|wht)\s+is\s+e?bitans",
    r"e?bitans\s+(?:ki|kita|kire|what)",
    r"e?bitans.*(?:service|সার্ভিস|কি|কী)",
    r"(?:আপনাদের|apnader)\s+(?:service|সার্ভিস)\s+(?:ki|কী|কি)",
    r"(?:কি|কী)\s+(?:service|সার্ভিস)\s+(?:den|দেন|দিয়ে থাকেন)",
    r"e?bitans\s+মানে\s+(?:কি|কী)",
]

OFFICE_MEETING_POLICY_PATTERNS = [
    r"(?:apnader|আপনারা|tomra|তোমরা).*(?:amader|আমাদের|client er|ক্লায়েন্টের|ক্লায়েন্টের).*(?:office|অফিস).*(?:jaben|যাবেন|ashben|আসবেন|giye|গিয়ে|meet|dekha)",
    r"(?:client er|ক্লায়েন্টের|ক্লায়েন্টের).*(?:office|অফিস).*(?:jeye|giye|গিয়ে|meet|dekha)",
    r"(?:office e|অফিসে).*(?:giye|গিয়ে).*(?:service|কাজ|confirm)",
    r"(?:training|ট্রেনিং).*(?:office|অফিস)",
]

PAYMENT_GATEWAY_FEATURE_PATTERNS = [
    r"(?:payment|online payment|ssl|gateway|sslcommerz).*(?:ache|আছে|thakbe|থাকবে|add|যোগ|support|jabe|যাবে|kina|কিনা)",
    r"(?:পেমেন্ট\s*গেটওয়ে|পেমেন্ট\s*গেটওয়ে|অনলাইন\s*পেমেন্ট).*(?:আছে|থাকবে|যাবে|কিনা)",
]

PAYMENT_PROCESS_PATTERNS = [
    r"(?:payment|pay|bkash|nagad|merchant).*(?:kivabe|কিভাবে|korbo|করবো|dibo|দিবো|den|দেন)",
    r"(?:কিভাবে|কোথায়|কোথায়).*(?:payment|পেমেন্ট|bkash|nagad|টাকা)",
]

THEME_PREVIEW_PATTERNS = [
    r"(?:theme|থিম).*(?:dekh|দেখ|preview|sample|demo)",
    r"(?:theme|থিম).*(?:ache|আছে|kemon|কেমন)",
]

DEMO_ONLY_PATTERNS = [
    r"(?:demo|ডেমো).*(?:dekh|দেখ|share|পাঠা|den|দেন)",
    r"^\s*(?:any\s*)?demo\s*$",
    r"(?:demo|ডেমো).*(?:chai|চাই|ache|আছে|ase|পাব|pabo)",
    r"(?:sample|preview|reference).*(?:dekh|দেখ|পাঠা)",
    r"(?:website|site|ওয়েবসাইট|ওয়েবসাইট|সাইট).*(?:sample|demo|ডেমো|preview|দেখান|dekhan|link)",
    r"(?:live\s*site|live\s*demo|theme\s*demo|demo\s*link|sample\s*site)",
    r"(?:theme|থিম).*(?:dekh|দেখ|preview|sample|demo|ache|আছে|kemon|কেমন)",
]

REFERENCE_WEBSITE_PATTERNS = [
    r"(?:reference|রেফারেন্স).*(?:website|site|ওয়েবসাইট|ওয়েবসাইট|সাইট)",
    r"(?:website|site|ওয়েবসাইট|ওয়েবসাইট|সাইট).*(?:mot[o]?|moto|like this|like|er moto|এর মতো)",
    r"(?:star\s*tech|startech|স্টার\s*টেক|স্টারটেক)",
    r"(?:chal\s*dal|chaldal|চাল\s*ডাল|চালডাল)",
    r"(?:ghorer\s*bazar|ঘরের\s*বাজার)",
    r"(?:daraz|দারাজ)",
]

LOGO_CREATION_PATTERNS = [
    r"(?:logo|লোগো).*(?:banan|বানান|বানানো|toiri|তৈরি|create|design)",
]

LOGO_UPLOAD_PATTERNS = [
    r"(?:logo|লোগো).*(?:bosano|বসানো|upload|আপলোড|add|এড|দেওয়া|দেওয়া)",
]

PAY_AFTER_WORK_PATTERNS = [
    r"(?:আগে|age).*(?:কাজ|kaj|setup|website).*(?:কর[েe]\s*দিন|kore den|করে দেন).*(?:পরে|pore).*(?:payment|পেমেন্ট|টাকা)",
    r"(?:পরে|pore).*(?:payment|পেমেন্ট|টাকা).*(?:করব|korbo).*(?:আগে|age).*(?:কাজ|kaj)",
    r"(?:আগে|age).*(?:demo|ডেমো|website|setup).*(?:dekh[ei]|dekhe).*(?:payment|পেমেন্ট|টাকা)",
]

CLEAR_PURCHASE_COMMITMENT_PATTERNS = [
    r"\b(?:nibo|nebo|nib|niye\s*nibo)\b",
    r"(?:নেব|নিব|নিতে চাই|নিতে চাচ্ছি)",
    r"(?:start|shuru|শুরু).*(?:korbo|korte chai|করব|করবো|করতে চাই)",
    r"(?:payment|পেমেন্ট).*(?:korbo|korte chai|dibo|দিব|দেব|করব|করবো|করতে চাই|দিতে চাই)",
    r"(?:bkash|nagad|rocket|বিকাশ|নগদ|রকেট).*(?:number|নাম্বার|den|din|দেন|দিন)",
    r"(?:final|confirm|ফাইনাল|কনফার্ম).*(?:korun|kori|করুন|করি|hobe|হবে)",
    r"(?:ei|এই).*(?:package|প্যাকেজ|plan|প্ল্যান).*(?:nibo|nebo|নেব|নিব|confirm|কনফার্ম)",
    r"(?:ready|রেডি).*(?:payment|পেমেন্ট|start|শুরু)",
]

MONTHLY_TO_YEARLY_UPGRADE_PATTERNS = [
    r"(?:monthly|মাসিক).*(?:pore|পরে|por).*(?:yearly|বার্ষিক)",
    r"(?:yearly|বার্ষিক).*(?:nite|নিতে|nibo|নিব|neya|নেয়া|newa).*(?:parbo|পারবো|jabe|যাবে)",
    r"(?:ei mas|এই মাস).*(?:monthly|মাসিক).*(?:por|পরে).*(?:yearly|বার্ষিক)",
    r"(?:monthly package|মাসিক প্যাকেজ).*(?:yearly package|বার্ষিক প্যাকেজ)",
]

TECH_STACK_PATTERNS = [
    r"(?:technology|tech stack|technology stack|টেকনোলজি|technology use|কি technology|কী technology)",
    r"(?:কি|কী).*(?:technology|tech stack|framework|টেকনোলজি|framework)",
    r"(?:laravel|react|next\.?js|nextjs)",
    r"(?:website|ওয়েবসাইট|ওয়েবসাইট).*(?:banate|বানাতে|toiri|তৈরি).*(?:কি|কী).*(?:technology|tech|টেকনোলজি)",
]

INDUSTRY_EXPERIENCE_PATTERNS = [
    r"(?:কতদিন|কয়দিন|কয়দিন|how long).*(?:আছেন|asen|achhen|service|industry|ইন্ডাস্ট্রি)",
    r"(?:কত|how many).*(?:year|years|বছর).*(?:আছেন|industry|service|ইন্ডাস্ট্রি)",
    r"(?:এই সেবায়|এই সার্ভিসে|এই service).*(?:কতদিন|কয়দিন|কয়দিন|বছর)",
]

CHEAP_COMPETITOR_PATTERNS = [
    r"(?:কম\s*দামে|cheap|low price|less price|সস্তা).*(?:website|ওয়েবসাইট|ওয়েবসাইট)",
    r"(?:অন্যরা|onnora|others).*(?:কম|cheap|সস্তা).*(?:দিচ্ছে|dicche|website|ওয়েবসাইট|ওয়েবসাইট)",
    r"(?:আপনার|tomader|apnader).*(?:দাম|price).*(?:বেশি|beshi|high)",
]

CODE_SHARE_PATTERNS = [
    r"(?:কোড|code).*(?:শেয়ার|share|দেন|দিবেন|পাব|পাওয়া)",
    r"(?:source code|সোর্স কোড)",
]

IP_BLOCK_PATTERNS = [
    r"(?:ip|আইপি).*(?:block|ব্লক)",
    r"(?:fake order|ফেক অর্ডার).*(?:block|ব্লক)",
    r"(?:customer|কাস্টমার).*(?:block|ব্লক).*(?:order|অর্ডার)",
]

LANDING_PAGE_PATTERNS = [
    r"(?:landing page|ল্যান্ডিং পেজ).*(?:বানাতে|করতে|toiri|তৈরি|banan|বানান)",
    r"(?:website|ওয়েবসাইট|ওয়েবসাইট).*(?:ভেতরে|ভিতরে|inside).*(?:landing page|ল্যান্ডিং পেজ)",
]

PACKAGE_DOMAIN_HOSTING_PATTERNS = [
    r"(?:package|প্যাকেজ).*(?:domain|ডোমেইন).*(?:hosting|হোস্টিং)",
    r"(?:domain hosting|ডোমেইন হোস্টিং).*(?:thakbe|থাকবে|ache|আছে|pabo|পাবো)",
]

OWN_DOMAIN_HOSTING_PATTERNS = [
    r"(?:amar|আমার|নিজের).*(?:domain|ডোমেইন).*(?:hosting|হোস্টিং).*(?:ache|আছে|kina|কিনা|কেনা)",
    r"(?:নিজের|amar|আমার).*(?:domain|ডোমেইন).*(?:use|ব্যবহার).*(?:parbo|পারবো|jabe|যাবে)",
    r"(?:hosting|হোস্টিং).*(?:beobohar|ব্যবহার).*(?:parbo|পারবো|jabe|যাবে)",
]


def validate_message_input(data: dict):
    session_id = normalize_text(data.get("session_id") or "default")
    user_message = normalize_text(data.get("message") or "")

    if not user_message:
        return None, None, jsonify({
            "success": False,
            "error": "Message is required"
        }), 400

    user_message = truncate_text(user_message, MAX_USER_MESSAGE_LENGTH)
    return session_id, user_message, None, None


def _strip_known_fact_questions(bot_reply: str, memory_state: dict | None):
    if not bot_reply or not memory_state:
        return bot_reply

    answered = set()
    if memory_state.get("business_type"):
        answered.add("business_type")
    if memory_state.get("sku_count"):
        answered.add("sku_count")
    if memory_state.get("suggested_package"):
        answered.update({"package_choice", "staff_team"})
    if memory_state.get("team_size"):
        answered.add("staff_team")
    if memory_state.get("platform_status"):
        answered.add("platform_status")
    if memory_state.get("payment_gateway_needed"):
        answered.add("payment_method")
    if memory_state.get("customer_name"):
        answered.add("customer_name")

    safe_parts: list[str] = []
    for sentence in _split_reply_into_sentences(bot_reply):
        if not _is_question_like_sentence(sentence):
            safe_parts.append(sentence)
            continue
        category = _question_category(sentence)
        if category and category in answered:
            continue
        safe_parts.append(sentence)

    cleaned_reply = " ".join(safe_parts).strip()

    cleaned_reply = re.sub(r"\n{3,}", "\n\n", cleaned_reply)
    cleaned_reply = re.sub(r"\s{2,}", " ", cleaned_reply)
    cleaned_reply = re.sub(r"\s+([।!?])", r"\1", cleaned_reply)
    cleaned_reply = re.sub(r"([।!?])\s*([।!?])+", r"\1", cleaned_reply)

    return cleaned_reply.strip()


def _history_text_by_role(history: list[dict], role: str) -> str:
    wanted = normalize_text(role).lower()
    parts: list[str] = []
    for item in history or []:
        if normalize_text(item.get("role") or "").lower() != wanted:
            continue
        content = normalize_text(item.get("content") or "")
        if content:
            parts.append(content)
    return "\n".join(parts).lower()


def _matches_any_pattern(text: str, patterns: list[str]) -> bool:
    normalized = normalize_text(text).lower()
    if not normalized:
        return False
    return any(re.search(pattern, normalized, re.IGNORECASE) for pattern in patterns)


def _question_category(text: str) -> str:
    if _matches_any_pattern(text, BUSINESS_TYPE_ASK_PATTERNS):
        return "business_type"
    if _matches_any_pattern(text, SKU_ASK_PATTERNS):
        return "sku_count"
    if _matches_any_pattern(text, STAFF_TEAM_PATTERNS):
        return "staff_team"
    if _matches_any_pattern(text, PACKAGE_CHOICE_PATTERNS):
        return "package_choice"
    if _matches_any_pattern(text, PLATFORM_STATUS_ASK_PATTERNS):
        return "platform_status"
    if _matches_any_pattern(text, PAYMENT_METHOD_ASK_PATTERNS):
        return "payment_method"
    if _matches_any_pattern(text, DESIGN_REFERENCE_ASK_PATTERNS):
        return "design_reference"
    if _matches_any_pattern(text, CUSTOMER_NAME_ASK_PATTERNS):
        return "customer_name"
    if _matches_any_pattern(text, GENERIC_PROBING_QUESTION_PATTERNS):
        return "generic_probe"
    return ""


def _answered_question_categories(memory_state: dict | None, history: list[dict], user_message: str) -> set[str]:
    memory_state = memory_state or {}
    user_history = f"{_history_text_by_role(history, 'user')}\n{normalize_text(user_message).lower()}"
    answered: set[str] = set()

    if memory_state.get("business_type"):
        answered.add("business_type")
    if memory_state.get("sku_count"):
        answered.add("sku_count")
    if memory_state.get("team_size"):
        answered.add("staff_team")
    if memory_state.get("suggested_package"):
        answered.add("package_choice")
    if memory_state.get("platform_status"):
        answered.add("platform_status")
    if memory_state.get("customer_name"):
        answered.add("customer_name")
    if memory_state.get("budget_concern"):
        answered.add("budget")
    if memory_state.get("payment_gateway_needed"):
        answered.add("payment_method")

    if re.search(r"\b(cod|cash on delivery)\b|ক্যাশ\s*অন\s*ডেলিভারি", user_history, re.IGNORECASE) and re.search(
        r"online\s*payment|payment\s*gateway|ssl|অনলাইন\s*পেমেন্ট|পেমেন্ট\s*গেটওয়ে|পেমেন্ট\s*গেটওয়ে",
        user_history,
        re.IGNORECASE,
    ):
        answered.add("payment_method")
    if re.search(r"\b\d{1,5}\b.*(?:staff|team|কাজ করবে|জন)", user_history, re.IGNORECASE):
        answered.add("staff_team")
    if re.search(r"reference|রেফারেন্স|design|ডিজাইন|screenshot|স্ক্রিনশট|pinterest", user_history, re.IGNORECASE):
        answered.add("design_reference")

    return answered


def _asked_question_categories(history: list[dict]) -> set[str]:
    assistant_history = _history_text_by_role(history, "assistant")
    categories: set[str] = set()
    for chunk in re.split(r"[\n।!?]+", assistant_history):
        category = _question_category(chunk)
        if category:
            categories.add(category)
    return categories


def _is_question_like_sentence(sentence: str) -> bool:
    text = normalize_text(sentence).lower()
    if not text:
        return False
    if "?" in text:
        return True
    return any(
        marker in text
        for marker in [
            "বলুন",
            "জানাবেন",
            "জানালে",
            "চাচ্ছেন",
            "চাইবেন",
            "লাগবে কি",
            "লাগবে কিনা",
            "করবেন কি",
            "করতে চান",
        ]
    )


def _split_reply_into_sentences(reply: str) -> list[str]:
    text = normalize_text(reply)
    if not text:
        return []
    # Keep separators attached enough for natural reconstruction.
    parts = re.split(r"(?<=[।!?])\s+|\n+", text)
    return [part.strip() for part in parts if part and part.strip()]


def _current_topic_allows_question(category: str, user_message: str, memory_state: dict | None) -> bool:
    text = normalize_text(user_message).lower()
    memory_state = memory_state or {}

    if category in {"business_type", "sku_count"}:
        return _looks_like_website_intent_message(user_message) or any(
            marker in text for marker in ["package", "প্যাকেজ", "plan", "প্ল্যান", "website", "ওয়েবসাইট", "ওয়েবসাইট", "business", "ব্যবসা"]
        )
    if category == "payment_method":
        return any(
            marker in text
            for marker in ["payment", "পেমেন্ট", "cod", "cash on delivery", "ssl", "gateway", "checkout"]
        )
    if category == "design_reference":
        return any(
            marker in text
            for marker in ["design", "ডিজাইন", "demo", "ডেমো", "reference", "রেফারেন্স", "look", "লুক"]
        )
    if category == "platform_status":
        return not (memory_state.get("business_type") or memory_state.get("sku_count") or memory_state.get("suggested_package"))
    if category == "staff_team":
        return False
    if category == "package_choice":
        return False
    if category == "generic_probe":
        return False
    return True


def _build_topic_continuation_reply(memory_state: dict | None, user_message: str) -> str:
    memory_state = memory_state or {}
    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    details = PACKAGE_DETAILS.get(package_key)
    sku_count = memory_state.get("sku_count")

    if details and sku_count:
        return (
            f"আপনার {sku_count}টা product অনুযায়ী *{details['label']}* প্যাকেজটাই ধরে এগোনো ভালো। "
            "এখন আমি চাইলে ওই প্যাকেজে আপনার জন্য কোন কোন সুবিধা কাজে লাগবে সেটা topic ধরে short করে বুঝিয়ে দিতে পারি।"
        )
    if details:
        return (
            f"*{details['label']}* প্যাকেজটাই ধরে এগোনো ভালো হবে। "
            "এখন আপনার current topic অনুযায়ী সুবিধাগুলো short করে বুঝিয়ে দিচ্ছি।"
        )
    if _looks_like_ssl_or_payment_feature_question(user_message):
        return "জি 🙂 *COD* আর *online payment gateway* দুটোই রাখা যাবে, যাতে customer নিজের সুবিধামতো payment করতে পারে।"
    text = normalize_text(user_message).lower()
    continuation_variants = [
        "জি 🙂 বুঝতে পারছি আপনি এই দিকটাই clear করতে চাচ্ছেন। একটু বলুন, কোন partটা আপনার কাছে বেশি important লাগছে?",
        "আচ্ছা 🙂 এই pointটা ধরেই আগাই। আপনি চাইলে এক লাইনে বলুন, ঠিক কোন জিনিসটা নিয়ে বেশি নিশ্চিত হতে চাচ্ছেন?",
        "বুঝেছি 🙂 তাহলে এই topic-টাই ধরে clear করি। আপনার main concernটা কোনটা—feature, setup, নাকি price side?",
        "জি ঠিক আছে 🙂 আমি এই দিকটাই সহজ করে বলছি। আপনার জন্য কোন partটা সবচেয়ে দরকারি, সেটা বললে আরও exactভাবে বলতে পারব।",
    ]
    if any(token in text for token in ["delivery", "courier", "কুরিয়ার", "ডেলিভারি", "pathao", "steadfast", "redx"]):
        continuation_variants = [
            "জি 🙂 delivery sideটা clear করি। আপনি কি courier integration রাখতে চাচ্ছেন, নাকি নিজে আর courier দুইভাবেই manage করবেন?",
            "বুঝেছি 🙂 delivery flowটাই আপনার জন্য important। আপনি কি local delivery আর courier দুটোই রাখতে চান?",
        ]
    elif any(token in text for token in ["price", "দাম", "package", "প্যাকেজ", "monthly", "yearly", "offer"]):
        continuation_variants = [
            "জি 🙂 price/package sideটা clear করি। আপনি monthly ভাবছেন, নাকি yearly optionটাও compare করতে চান?",
            "বুঝেছি 🙂 এই জায়গাটাই important। আপনি চাইলে আমি short করে বলি, কোন packageটা practical হবে আর কেন।",
        ]
    elif any(token in text for token in ["design", "theme", "ডিজাইন", "থিম", "demo", "ডেমো", "reference", "রেফারেন্স"]):
        continuation_variants = [
            "জি 🙂 design sideটা ধরেই আগাই। আপনি কি theme/look বেশি দেখতে চাচ্ছেন, নাকি feature মিলবে কি না সেটা?",
            "আচ্ছা 🙂 design/reference নিয়েই বলি। কোন partটা আপনার কাছে বেশি important—look, layout, নাকি customization?",
        ]
    elif any(token in text for token in ["payment", "gateway", "ssl", "cod", "checkout", "পেমেন্ট"]):
        continuation_variants = [
            "জি 🙂 payment sideটা clear করি। আপনি কি payment gateway support নিয়ে জানতে চাচ্ছেন, নাকি payment process কীভাবে হবে সেটা?",
            "বুঝেছি 🙂 payment topicটাই important। আপনি feature sideটা জানতে চাচ্ছেন, নাকি setup/process sideটা?",
        ]
    elif any(token in text for token in ["domain", ".com", ".shop", ".store", ".xyz", "ডোমেইন", "hosting", "হোস্টিং"]):
        continuation_variants = [
            "জি 🙂 domain/hosting sideটা clear করি। আপনার কি আগে domain আছে, নাকি নতুন domain নিয়েই শুরু করতে চান?",
            "আচ্ছা 🙂 domain topicটাই ধরি। আপনি availability check করতে চাচ্ছেন, নাকি price sideটা জানতে চাচ্ছেন?",
        ]

    return continuation_variants[abs(hash(text or "topic_continuation")) % len(continuation_variants)]


def _build_ad_default_intro_only_reply(
    session_id: str,
    user_message: str,
    sales_persona: dict | None = None,
) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    intro = _sales_first_message_agent_intro(sales_persona, [])
    return f"আসসালামু আলাইকুম{address_text} 🙂{intro}"


def _guard_repeated_or_unrelated_questions(
    bot_reply: str,
    memory_state: dict | None,
    user_message: str,
    session_id: str = "",
    bot_type: str = "sales",
) -> str:
    if not bot_reply or bot_type != "sales":
        return bot_reply

    history = get_sales_history_records(session_id, limit=200) if session_id else []
    if session_id and _looks_like_ad_default_website_opener(
        user_message,
        history_records=history,
        memory_state=memory_state,
        current_lead=get_lead_by_session(session_id) or {},
    ):
        normalized_reply = normalize_text(bot_reply).lower()
        if (
            "note করলাম" in normalized_reply
            or "next stepটা short করে" in normalized_reply
            or "এই topic ধরেই" in normalized_reply
        ):
            return _build_ad_default_intro_only_reply(
                session_id,
                user_message,
                get_or_assign_sales_agent_persona(session_id),
            )

    answered = _answered_question_categories(memory_state, history, user_message)
    asked = _asked_question_categories(history)

    kept: list[str] = []
    kept_question_count = 0
    removed_question = False

    for sentence in _split_reply_into_sentences(bot_reply):
        if not _is_question_like_sentence(sentence):
            kept.append(sentence)
            continue

        category = _question_category(sentence)
        if category and category in answered:
            removed_question = True
            continue
        if category and category in asked:
            removed_question = True
            continue
        if category and not _current_topic_allows_question(category, user_message, memory_state):
            removed_question = True
            continue
        if kept_question_count >= 1:
            removed_question = True
            continue

        kept.append(sentence)
        kept_question_count += 1

    cleaned = " ".join(kept).strip()
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([।!?])", r"\1", cleaned)

    if not cleaned or (removed_question and len(normalize_text(cleaned)) < 24):
        return _build_topic_continuation_reply(memory_state, user_message)

    return cleaned


def _is_simple_greeting_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False

    if len(text.split()) > 4:
        return False

    return any(re.search(pattern, text, re.IGNORECASE) for pattern in GREETING_ONLY_PATTERNS)


def _classify_greeting_style(user_message: str) -> str:
    text = normalize_text(user_message).lower()
    if any(item in text for item in [
        "assalamualaikum", "assalamu alaikum", "assalamuyalakum", "assalamuyalaikum",
        "আসসালামুয়ালাইকুম", "আস্সালামুয়ালাইকুম", "সালাম",
    ]):
        return "salam"
    if any(item in text for item in ["নমস্কার", "নমষ্কার"]):
        return "nomoskar"
    if any(item in text for item in ["hello", "হ্যালো"]):
        return "hello"
    if any(item in text for item in ["hi", "হাই", "hey"]):
        return "hi"
    return "generic"


def _asked_relation_checkin_recently(session_id: str, within_hours: int = 18) -> bool:
    history = get_sales_history_records(session_id)
    if not history:
        return False

    now_local = datetime.now(APP_LOCAL_TIMEZONE)

    for item in reversed(history):
        if normalize_text(item.get("role") or "").lower() != "assistant":
            continue

        content = normalize_text(item.get("content") or "")
        if not content:
            continue

        if "কেমন আছেন" not in content and "kemon achen" not in content.lower():
            continue

        created_at = _parse_db_datetime(item.get("created_at"))
        if not created_at:
            return True

        created_local = created_at.astimezone(APP_LOCAL_TIMEZONE)
        if (now_local - created_local).total_seconds() <= max(1, int(within_hours or 18)) * 3600:
            return True

    return False


def _looks_like_availability_ping(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if "কেমন আছেন" in text or "kemon achen" in text or "kemon asen" in text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in AVAILABILITY_PING_PATTERNS)


def _looks_like_context_sensitive_confusion(user_message: str) -> str:
    text = normalize_text(user_message).lower()
    if not text:
        return ""
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in PAYMENT_GATEWAY_FEATURE_PATTERNS):
        return "payment_gateway_feature"
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in PAYMENT_PROCESS_PATTERNS):
        return "payment_process"
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in THEME_PREVIEW_PATTERNS):
        return "theme_preview"
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in DEMO_ONLY_PATTERNS):
        return "demo_request"
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in LOGO_CREATION_PATTERNS):
        return "logo_creation_service"
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in LOGO_UPLOAD_PATTERNS):
        return "logo_upload_feature"
    return ""


def _looks_like_clear_purchase_commitment(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in CLEAR_PURCHASE_COMMITMENT_PATTERNS)


def _looks_like_reference_website_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in REFERENCE_WEBSITE_PATTERNS)


def _classify_reference_website_type(user_message: str) -> str:
    text = normalize_text(user_message).lower()
    if any(token in text for token in ["star tech", "startech", "স্টার টেক", "স্টারটেক"]):
        return "electronics"
    if any(token in text for token in ["chal dal", "chaldal", "চাল ডাল", "চালডাল", "ghorer bazar", "ঘরের বাজার"]):
        return "grocery"
    if any(token in text for token in ["daraz", "দারাজ"]):
        return "marketplace"
    return "generic"


def _build_reference_website_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    reference_type = _classify_reference_website_type(user_message)

    if reference_type == "electronics":
        return (
            f"জি{address_text} 🙂 *Star Tech* type reference ধরে কাছাকাছি look, category flow, brand-wise product সাজানো, "
            "search/filter feel-এর মতো structure করা সম্ভব। "
            "তবে exact copy না, আপনার business অনুযায়ী *90% থেকে 95% পর্যন্ত customize* করে similar version তৈরি হবে। "
            "চাইলে আমি short করে বলি, আপনি design/look বেশি important ধরছেন নাকি category+filter partটা?"
        )

    if reference_type == "grocery":
        return (
            f"জি{address_text} 🙂 *Chaldal* বা *ঘরের বাজার* type reference ধরে grocery-style layout, category browsing, "
            "offer section আর daily-use product flow-এর মতো setup করা সম্ভব। "
            "তবে exact same copy না, আপনার need অনুযায়ী *90% থেকে 95% পর্যন্ত customize* করে similar website করা যাবে। "
            "চাইলে আমি short করে বলি, আপনি grocery-style designটা চান নাকি order flow/cart partটা বেশি important?"
        )

    if reference_type == "marketplace":
        return (
            f"জি{address_text} 🙂 *Daraz* type reference ধরে marketplace-feel, banner/category/product presentation-এর মতো look-and-feel "
            "অনেকটাই করা সম্ভব। "
            "তবে exact copy না, আপনার business need অনুযায়ী *90% থেকে 95% পর্যন্ত customize* করে similar version তৈরি হবে। "
            "আপনি কি single vendor website চান, নাকি multi-vendor marketplace type কিছু ভাবছেন?"
        )

    return (
        f"জি{address_text} 🙂 reference website ধরে কাছাকাছি look, layout আর important flow অনুযায়ী website করা সম্ভব। "
        "তবে exact copy না, আপনার business type অনুযায়ী *90% থেকে 95% পর্যন্ত customize* করে similar version তৈরি হবে। "
        "চাইলে reference site-এর কোন partটা আপনার বেশি ভালো লেগেছে সেটা বলুন, আমি realisticভাবে short করে বলে দিচ্ছি কোনগুলো একইভাবে করা যাবে।"
    )


def _should_handoff_reference_review(user_message: str) -> bool:
    if not _looks_like_reference_website_request(user_message):
        return False
    if contains_link(user_message):
        return True
    return _classify_reference_website_type(user_message) == "generic"


def _build_reference_review_handoff_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    return (
        f"জি{address_text} 🙂 reference website টা properly check করে accurate suggestion দিতে "
        "একটু time লাগবে। আমি এটা note করে রাখছি, দেখে আপনাকে জানানো হবে ইনশাআল্লাহ।"
    )


def _build_context_sensitive_confusion_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    confusion_type = _looks_like_context_sensitive_confusion(user_message)
    if confusion_type == "payment_gateway_feature":
        return (
            f"জি{address_text} 🙂 *payment gateway support* আছে। "
            "bKash, Nagad, Rocket আর SSLCommerz side configure করা যায়। "
            "চাইলে আমি short করে বলি, এটা setup করতে কী কী লাগবে?"
        )
    if confusion_type == "payment_process":
        return (
            f"জি{address_text} 🙂 payment করতে চাইলে আমি stepটা short করে বলে দিচ্ছি। "
            "আপনি চাইলে bKash / Nagad merchant payment details এখনই দিতে পারি।"
        )
    if confusion_type == "theme_preview":
        return (
            f"জি{address_text} 🙂 theme / design preview দেখা যাবে। "
            "আপনি চাইলে আমি আপনার business type অনুযায়ী relevant theme/demo short করে share করতে পারি।"
        )
    if confusion_type == "demo_request":
        return (
            f"অবশ্যই{address_text} 🙂 demo/reference দেখা যাবে। "
            "আপনি চাইলে আমি আপনার business type অনুযায়ী 1-2টা relevant demo পাঠাতে পারি।"
        )
    if confusion_type == "logo_creation_service":
        return (
            f"জি{address_text} 🙂 *Brand Logo Design* add-on service আছে। "
            "বর্তমান add-on offer/details জানতে আপনার mobile number ও suitable time দিলে representative call করে বুঝিয়ে বলবেন। "
            "চাইলে logoটা কেমন style-এ চান সেটা short করে বলতে পারেন।"
        )
    if confusion_type == "logo_upload_feature":
        return (
            f"জি{address_text} 🙂 website-এ নিজের logo upload / বসানো যাবে। "
            "admin panel থেকেই এটা change করা যায়।"
        )
    return ""


def _looks_like_system_explain_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in SYSTEM_EXPLAIN_PATTERNS)


def _build_system_explain_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    text = normalize_text(user_message).lower()

    if any(token in text for token in ["payment method", "পেমেন্ট মেথড", "payment system", "payment kivabe", "payment kibhabe"]):
        return (
            f"জি{address_text} 🙂 payment side short করে বলি। "
            "Website-এ customer order দিলে আপনি admin panel থেকে order দেখবেন; payment manual COD, bKash/Nagad info, বা online gateway setup অনুযায়ী নেওয়া যায়। "
            "Payment confirm হলে order status update করাও admin panel থেকেই করা যাবে। "
            "আপনি কি online gateway চান, নাকি manual/COD payment flow রাখবেন?"
        )

    if any(token in text for token in ["admin panel", "এডমিন", "অ্যাডমিন", "management", "ম্যানেজ"]):
        return (
            f"জি{address_text} 🙂 admin panel থেকেই website manage করা যায়। "
            "আপনি product add/edit, price/stock update, order list, customer info আর basic website content control করতে পারবেন। "
            "মানে daily operation-এর জন্য developer লাগবে না। "
            "আপনি কি product manage partটা আগে বুঝতে চান, নাকি order management?"
        )

    if any(token in text for token in ["order", "অর্ডার"]):
        return (
            f"জি{address_text} 🙂 order flowটা এমন: customer website-এ product দেখে cart/checkout থেকে order করবে, "
            "আর আপনি admin panel-এ order details, customer info আর delivery/payment status দেখতে পারবেন। "
            "এরপর নিজে delivery দিলে manual update, courier দিলে courier process অনুযায়ী manage করা যায়। "
            "আপনি delivery নিজে করবেন, নাকি courier ব্যবহার করবেন?"
        )

    if any(token in text for token in ["courier", "delivery", "কুরিয়ার", "কুরিয়ার", "ডেলিভারি"]):
        return (
            f"জি{address_text} 🙂 delivery side আপনি দুইভাবে রাখতে পারেন। "
            "কাছাকাছি হলে নিজে delivery, আর দূরে হলে courier দিয়ে পাঠানো যাবে; order status admin panel থেকে track/update করা যাবে। "
            "আপনি কি local delivery আর courier দুটোই রাখতে চান?"
        )

    memory_state = get_any_active_lead_memory(session_id) or {}
    return build_ebitans_overview_reply(
        address=address,
        business_type=memory_state.get("business_type") or "",
    )


FEATURE_EXPLANATION_PLAYBOOK = [
    {
        "topic": "payment_gateway",
        "patterns": [
            r"payment\s*gateway", r"online\s*payment", r"ssl\s*commerce", r"sslcommerz",
            r"gateway.*(?:connect|setup|add|ache|আছে)", r"পেমেন্ট.*(?:গেটওয়ে|গেটওয়ে)",
            r"অনলাইন\s*পেমেন্ট", r"online.*pay",
        ],
        "reply": (
            "জি{address_text} 🙂 *payment gateway* রাখা যাবে। "
            "Customer website checkout থেকে online payment করতে পারবে; পাশাপাশি চাইলে COD/manual bKash-Nagad flow-ও রাখা যায়। "
            "আপনি gateway connect করতে চান, নাকি শুরুতে COD/manual payment রাখবেন?"
        ),
    },
    {
        "topic": "payment_process",
        "patterns": [
            r"payment.*(?:kivabe|কিভাবে|কীভাবে|process|flow|kaj)", r"পেমেন্ট.*(?:কিভাবে|কীভাবে|প্রসেস)",
            r"customer.*payment.*(?:করবে|korbe|pay)", r"checkout.*payment",
        ],
        "reply": (
            "জি{address_text} 🙂 payment flowটা সহজ: customer checkout করবে, তারপর আপনার setup অনুযায়ী COD/manual payment বা online gateway দিয়ে pay করবে। "
            "Admin panel থেকে order আর payment status update/track করা যাবে। "
            "আপনি COD, manual bKash/Nagad, নাকি online gateway—কোনটা রাখতে চান?"
        ),
    },
    {
        "topic": "courier_fraud",
        "patterns": [
            r"fake\s*(?:customer|order)", r"fraud", r"ফেক\s*(?:কাস্টমার|অর্ডার)", r"ভুয়া\s*(?:কাস্টমার|অর্ডার)",
            r"courier\s*fraud", r"return\s*(?:check|risk)", r"রিটার্ন.*(?:চেক|কম)",
        ],
        "reply": (
            "জি{address_text} 🙂 *Courier Fraud Check* feature আছে। "
            "Customer-এর mobile number দিয়ে courier-wise previous delivery/cancel/return history দেখা যায়, তাই risky order বুঝে advance বা caution নেওয়া সহজ হয়। "
            "আপনার business-এ কি fake order/return issue বেশি হচ্ছে?"
        ),
    },
    {
        "topic": "courier_delivery",
        "patterns": [
            r"courier", r"delivery", r"redx", r"pathao", r"steadfast", r"ecourier",
            r"কুরিয়ার", r"কুরিয়ার", r"ডেলিভারি",
        ],
        "reply": (
            "জি{address_text} 🙂 delivery দুইভাবেই manage করা যাবে—local হলে নিজে delivery, আর দূরে হলে courier। "
            "Courier integration থাকলে order থেকে delivery process আর status tracking manage করা সহজ হয়। "
            "আপনি কি local delivery আর courier দুটোই রাখতে চান?"
        ),
    },
    {
        "topic": "admin_panel",
        "patterns": [
            r"admin\s*panel", r"dashboard", r"management", r"manage\s*(?:korbo|করবো|করব)",
            r"এডমিন", r"অ্যাডমিন", r"ম্যানেজ",
        ],
        "reply": (
            "জি{address_text} 🙂 admin panel থেকেই daily operation manage হবে। "
            "Product add/edit, stock/price update, order list, customer info আর website content control করা যায়। "
            "আপনি product manage partটা আগে বুঝতে চান, নাকি order management?"
        ),
    },
    {
        "topic": "order_management",
        "patterns": [
            r"order.*(?:manage|track|asbe|আসবে|কিভাবে|কীভাবে)", r"অর্ডার.*(?:ম্যানেজ|আসবে|কিভাবে|কীভাবে)",
            r"order\s*management", r"cart", r"checkout",
        ],
        "reply": (
            "জি{address_text} 🙂 customer website থেকে cart/checkout করে order দিলে admin panel-এ order details, customer info, payment/delivery status দেখা যাবে। "
            "এতে Facebook inbox-এর মতো order হারানোর chance কমে। "
            "আপনি orderগুলো নিজে handle করবেন, নাকি team member-ও access পাবে?"
        ),
    },
    {
        "topic": "inventory",
        "patterns": [
            r"stock", r"inventory", r"out\s*of\s*stock", r"স্টক", r"ইনভেন্টরি", r"শেষ হয়ে যায়", r"শেষ হয়ে যায়",
        ],
        "reply": (
            "জি{address_text} 🙂 product stock/inventory website admin থেকে manage করা যাবে। "
            "Price, quantity, availability update করলে customer side-এও সেই অনুযায়ী show করবে। "
            "আপনার product-এ size/color variant থাকবে?"
        ),
    },
    {
        "topic": "staff_access",
        "patterns": [
            r"staff", r"team\s*(?:member|access|user)", r"member\s*access", r"user\s*access",
            r"employee", r"permission", r"role", r"স্টাফ", r"টিম", r"কর্মচারী", r"পারমিশন",
        ],
        "reply": (
            "জি{address_text} 🙂 team/staff access role অনুযায়ী manage করা যায়। "
            "মানে owner, manager বা staff—কার কী access থাকবে সেটা আলাদা করে রাখা যায়। "
            "আপনার team-এ কয়জন website/order manage করবে?"
        ),
    },
    {
        "topic": "design_customization",
        "patterns": [
            r"customi[sz]e", r"customi[sz]ation", r"custom\s*design", r"design\s*change",
            r"theme.*(?:change|custom|edit)", r"layout", r"কাস্টমাইজ", r"কাস্টম", r"ডিজাইন.*(?:চেঞ্জ|বদল|কাস্টম)",
        ],
        "reply": (
            "জি{address_text} 🙂 আপনার need অনুযায়ী *90% থেকে 95% পর্যন্ত customize* করা সম্ভব। "
            "Design/layout, banner, category section, color, content—এই sideগুলো business অনুযায়ী সাজানো যায়। "
            "আপনি design look, feature, নাকি admin flow—কোন sideটা customize করতে চান?"
        ),
    },
    {
        "topic": "sms_notification",
        "patterns": [
            r"\bsms\b", r"notification", r"notify", r"message\s*(?:send|path|পাঠ)",
            r"এসএমএস", r"নোটিফিকেশন", r"মেসেজ.*(?:পাঠ|যাবে)",
        ],
        "reply": (
            "জি{address_text} 🙂 order/customer update-এর জন্য SMS/notification flow রাখা যায়। "
            "তবে SMS cost আলাদা package/provider আর কতগুলো SMS যাবে সেটার উপর depend করে। "
            "আপনি customer order confirmation SMS চান, নাকি admin notification?"
        ),
    },
    {
        "topic": "product_variant",
        "patterns": [
            r"variant", r"size", r"color", r"colour", r"variation", r"সাইজ", r"কালার", r"রং", r"ভ্যারিয়েন্ট",
        ],
        "reply": (
            "জি{address_text} 🙂 product variant রাখা যাবে—যেমন size, color বা model অনুযায়ী option। "
            "এতে customer order করার সময় নিজের পছন্দের variant select করতে পারবে। "
            "আপনার product-এ size/color দুটোই থাকবে, নাকি শুধু একটি?"
        ),
    },
    {
        "topic": "seo",
        "patterns": [
            r"\bseo\b", r"google", r"search", r"rank", r"organic", r"গুগল", r"সার্চ", r"র‍্যাঙ্ক",
        ],
        "reply": (
            "জি{address_text} 🙂 website-এ SEO side রাখা যায়—product/page title, meta info, sitemap ইত্যাদি ঠিকভাবে সাজালে Google discover করতে সুবিধা হয়। "
            "তবে SEO result time নেয়; এটা instant sales guarantee না। "
            "আপনি Google search visibility চান, নাকি ad tracking বেশি important?"
        ),
    },
    {
        "topic": "analytics_pixel",
        "patterns": [
            r"facebook\s*pixel", r"\bpixel\b", r"\bga4\b", r"google\s*analytics", r"analytics",
            r"conversion\s*tracking", r"অ্যানালিটিক্স", r"পিক্সেল", r"রিপোর্ট",
        ],
        "reply": (
            "জি{address_text} 🙂 GA4 / Facebook Pixel integration রাখা যায়। "
            "এতে visitor, traffic source আর ad conversion tracking বুঝতে সুবিধা হয়, কোন campaign কাজ করছে সেটা দেখা যায়। "
            "আপনি Facebook ad চালাবেন, নাকি Google/analytics tracking দরকার?"
        ),
    },
    {
        "topic": "android_app",
        "patterns": [
            r"android\s*app", r"mobile\s*app", r"web\s*view", r"play\s*store", r"অ্যান্ড্রয়েড", r"অ্যাপ",
        ],
        "reply": (
            "জি{address_text} 🙂 website-এর সাথে Android app/WebView option নেওয়া যায়। "
            "এটা mobile customerদের জন্য convenient, তবে core selling system website/admin panel-ই থাকে। "
            "আপনার জন্য আগে website launch দরকার, নাকি app optionটাও শুরুতেই ভাবছেন?"
        ),
    },
    {
        "topic": "feature_list",
        "patterns": [
            r"(?:ki|কি|কী).*(?:feature|ফিচার).*(?:ache|আছে|pabo|পাব)", r"feature.*list",
            r"সুবিধা.*(?:কি|কী|কি কি)", r"কি কি পাব", r"কী কী পাব",
        ],
        "reply": (
            "জি{address_text} 🙂 core feature হিসেবে product/category setup, order management, payment/COD flow, delivery/courier support, admin panel আর basic tracking/reporting থাকে। "
            "সব একসাথে long list না দিয়ে আপনার business অনুযায়ী relevant partটাই explain করলে বেশি useful হবে। "
            "আপনি কোন sideটা আগে জানতে চান—order, payment, delivery, নাকি admin panel?"
        ),
    },
]


def _match_feature_playbook_topic(user_message: str) -> dict | None:
    text = normalize_text(user_message).lower()
    if not text:
        return None
    for item in FEATURE_EXPLANATION_PLAYBOOK:
        if any(re.search(pattern, text, re.IGNORECASE) for pattern in item["patterns"]):
            return item
    return None


def _looks_like_feature_explanation_question(user_message: str) -> bool:
    return _match_feature_playbook_topic(user_message) is not None


def _build_feature_explanation_reply(session_id: str, user_message: str) -> str:
    item = _match_feature_playbook_topic(user_message)
    if not item:
        return ""
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    return item["reply"].format(address_text=address_text)


ULTRA_SHORT_BUSINESS_NEW_ANSWERS = {
    "new", "notun", "নতুন", "start", "start korbo", "start korte chai",
    "notun bhabe shuru korbo", "ekdom notun bhabe shuru korbo",
    "notun vabe shuru korbo", "ekdom notun vabe shuru korbo",
    "শুরু", "শুরু করবো", "শুরু করতে চাই", "একদম নতুনভাবে শুরু করবো",
}
ULTRA_SHORT_BUSINESS_EXISTING_ANSWERS = {
    "already", "ache", "আছে", "yes", "ha", "হ্যাঁ", "হ্যা", "facebook", "fb",
    "online", "online a", "online e", "করছি", "korsi", "kortesi",
}
ULTRA_SHORT_DEMO_CONFIRM_ANSWERS = {
    "den", "দেন", "din", "দিন", "pathan", "পাঠান", "send", "share",
    "জি", "ji", "ha", "হ্যাঁ", "হ্যা", "yes", "ok", "okay", "dekhan", "দেখান",
}
ULTRA_SHORT_CATEGORY_ALIASES = {
    "gadget": {
        "g", "gejet", "gajet", "gadget", "gadgets", "electronics", "electronic",
        "গ্যাজেট", "ইলেকট্রনিক্স", "ইলেকট্রনিক",
    },
    "clothing": {
        "cloth", "clothes", "clothing", "fashion", "dress", "garments",
        "পোশাক", "কাপড়", "কাপড়", "ড্রেস",
    },
    "grocery": {
        "grocery", "groceries", "food", "khawar", "খাবার", "গ্রোসারি",
    },
    "cosmetics": {
        "cosmetic", "cosmetics", "beauty", "skincare", "skin care",
        "কসমেটিকস", "বিউটি",
    },
}
ULTRA_SHORT_CATEGORY_LABELS = {
    "gadget": "গ্যাজেট/electronics",
    "clothing": "পোশাক/clothing",
    "grocery": "grocery/food",
    "cosmetics": "cosmetics/beauty",
}
ULTRA_SHORT_EXPLAIN_PART_ALIASES = {
    "order": {"order", "order flow", "অর্ডার"},
    "admin": {"admin", "admin panel", "এডমিন", "অ্যাডমিন"},
    "payment": {"payment", "payment method", "gateway", "পেমেন্ট", "গেটওয়ে", "গেটওয়ে"},
    "courier": {"courier", "delivery", "কুরিয়ার", "কুরিয়ার", "ডেলিভারি"},
}


def _normalize_ultra_short_answer(user_message: str) -> str:
    text = normalize_text(user_message).lower().strip()
    text = text.strip(" \t\r\n\"'`“”‘’.,;:!?।")
    text = re.sub(r"\s+", " ", text)
    return text


def _is_ultra_short_answer(user_message: str) -> bool:
    text = _normalize_ultra_short_answer(user_message)
    if not text:
        return False
    return len(text) <= 60 and len(text.split()) <= 5


def _last_assistant_question_text(history: list | None) -> str:
    for item in reversed(history or []):
        if normalize_text((item or {}).get("role") or "").lower() != "assistant":
            continue
        content = normalize_text((item or {}).get("content") or "")
        if not content:
            continue
        lowered = content.lower()
        if (
            "?" in content
            or any(token in lowered for token in ["কী", "কি", "কোন", "কত", "কয়টা", "কয়টা"])
            or any(token in lowered for token in ["বলবেন", "বলুন", "চান", "পাঠাতে", "share", "monthly", "yearly"])
        ):
            return content
    return ""


def _classify_last_question_type(question_text: str) -> str:
    text = normalize_text(question_text).lower()
    if not text:
        return ""
    if any(
        token in text
        for token in [
            "কয়টা product", "কয়টা product", "কতগুলো product", "কতটা product",
            "কয়টা প্রোডাক্ট", "কয়টা প্রোডাক্ট", "কতগুলো প্রোডাক্ট",
            "product count", "how many product", "how many sku", "sku",
            "আনুমানিক কয়টা", "আনুমানিক কতটা", "মোট কত", "কতগুলো আলাদা product",
        ]
    ):
        return "sku_count"
    if any(token in text for token in ["demo", "ডেমো", "reference", "রেফারেন্স", "sample"]):
        if any(token in text for token in ["পাঠাতে", "পাঠাব", "share", "দিতে পারি", "দেখতে", "দেখা যাবে", "দেখে"]):
            return "demo"
    if (
        any(token in text for token in ["কোন part", "which part", "কোন জিনিসটা", "কোন side", "কোনটা আগে"])
        and any(token in text for token in ["order", "অর্ডার", "admin", "এডমিন", "payment", "পেমেন্ট", "courier", "delivery"])
    ):
        return "explain_part"
    if any(token in text for token in ["monthly", "মাসিক"]) and any(token in text for token in ["yearly", "বার্ষিক", "বাৎসরিক"]):
        return "pricing_preference"
    if any(
        token in text
        for token in [
            "category", "ক্যাটাগরি", "কী ধরনের", "কি ধরনের", "কোন ধরনের",
            "business type", "পণ্য/সেবা", "পণ্য বা সেবা", "product/service",
        ]
    ):
        return "category"
    if any(token in text for token in ["already online", "online-এ business", "online e business", "নতুনভাবে start", "নতুনভাবে শুরু", "already business"]):
        return "business_status"
    return ""


def _infer_ultra_short_business_status(answer: str, question_text: str) -> str:
    if answer in ULTRA_SHORT_BUSINESS_NEW_ANSWERS:
        return "new"
    if (
        any(marker in answer for marker in ["notun bhabe", "notun vabe", "newly", "নতুনভাবে", "নতুন ভাবে"])
        and any(marker in answer for marker in ["shuru", "start", "শুরু"])
    ):
        return "new"
    if answer in ULTRA_SHORT_BUSINESS_EXISTING_ANSWERS:
        return "existing"
    if answer in {"na", "no", "না"} and "already" in normalize_text(question_text).lower():
        return "new"
    return ""


def _infer_ultra_short_category(answer: str) -> str:
    for category, aliases in ULTRA_SHORT_CATEGORY_ALIASES.items():
        if answer in aliases:
            return category
    return ""


def _parse_ultra_short_sku_count(answer: str) -> int | None:
    if any(token in answer for token in ["tk", "taka", "টাকা", "৳", "trx", "tranx", "transaction", "call", "কল"]):
        return None
    range_match = re.search(r"(\d{1,5})\s*(?:-|–|—|to|theke|থেকে)\s*(\d{1,5})", answer, re.IGNORECASE)
    if range_match:
        try:
            value = max(int(range_match.group(1)), int(range_match.group(2)))
            return value if 1 <= value <= 50000 else None
        except Exception:
            return None
    count_match = re.search(r"(\d{1,5})", answer)
    if count_match:
        try:
            value = int(count_match.group(1))
            return value if 1 <= value <= 50000 else None
        except Exception:
            return None
    return None


def _infer_ultra_short_explain_part(answer: str) -> str:
    for part, aliases in ULTRA_SHORT_EXPLAIN_PART_ALIASES.items():
        if answer in aliases:
            return part
    return ""


def _build_ultra_short_business_status_reply(session_id: str, user_message: str, status: str) -> str:
    if status == "existing":
        return (
            "বুঝলাম 🙂 তাহলে আপনি already online-এ sell করছেন। "
            "এখন website দিয়ে কোন sideটা improve করতে চান—order management, trust/branding, নাকি Facebook-এর বাইরে direct order?"
        )
    return (
        "দারুণ 🙂 তাহলে নতুনভাবে start করছেন। "
        "আপনার product/service কোন ক্যাটাগরির হবে—যেমন পোশাক, খাবার, gadget, নাকি অন্য কিছু?"
    )


def _build_ultra_short_category_reply(session_id: str, user_message: str, category: str) -> str:
    label = ULTRA_SHORT_CATEGORY_LABELS.get(category, category)
    return (
        f"{label} বুঝলাম 🙂 "
        "আনুমানিক কয়টা product/SKU দিয়ে start করবেন—১০-২০, ৫০+, নাকি ১০০+?"
    )


def _build_ultra_short_explain_part_reply(session_id: str, user_message: str, part: str) -> str:
    sample_questions = {
        "order": "order flow kivabe kaj korbe?",
        "admin": "admin panel kivabe manage korbo?",
        "payment": "payment method kivabe kaj korbe?",
        "courier": "courier delivery kivabe manage hobe?",
    }
    return _build_system_explain_reply(session_id, sample_questions.get(part, user_message))


def _build_ultra_short_pricing_preference_reply(session_id: str, user_message: str, memory_state: dict | None, preference: str) -> str:
    memory_state = memory_state or {}
    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    details = PACKAGE_DETAILS.get(package_key) or PACKAGE_DETAILS["basic"]
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""

    if preference == "yearly":
        return (
            f"ঠিক আছে{address_text} 🙂 *{details['label']}* yearly option নেওয়া যাবে। "
            "বর্তমান offer details জানতে আপনার mobile number এবং suitable time share করলে representative call করে বুঝিয়ে বলবেন।"
        )
    return (
        f"ঠিক আছে{address_text} 🙂 *{details['label']}* monthly option নেওয়া যাবে। "
        "package/offer details জানতে আপনার mobile number ও কথা বলার convenient time share করে রাখুন।"
    )


def _resolve_ultra_short_reply(
    session_id: str,
    user_message: str,
    history: list | None,
    memory_state: dict | None,
) -> tuple[str, str]:
    if not _is_ultra_short_answer(user_message):
        return "", ""

    answer = _normalize_ultra_short_answer(user_message)
    last_question = _last_assistant_question_text(history)
    question_type = _classify_last_question_type(last_question)
    if not question_type:
        status = _infer_ultra_short_business_status(answer, last_question)
        if status and _has_recent_ad_default_website_context(user_message, history):
            return _build_ultra_short_business_status_reply(
                session_id,
                user_message,
                status,
            ), "ultra_short_business_status"
        return "", ""

    if question_type == "demo" and answer in ULTRA_SHORT_DEMO_CONFIRM_ANSWERS:
        return _build_demo_priority_reply(session_id, user_message), "ultra_short_demo_confirm"

    if question_type == "business_status":
        status = _infer_ultra_short_business_status(answer, last_question)
        if status:
            return _build_ultra_short_business_status_reply(session_id, user_message, status), "ultra_short_business_status"

    if question_type == "category":
        category = _infer_ultra_short_category(answer)
        if category:
            return _build_ultra_short_category_reply(session_id, user_message, category), "ultra_short_category"
        if (
            answer not in {"ji", "জি", "ha", "হ্যাঁ", "হ্যা", "yes", "ok", "okay"}
            and not re.search(r"\d", answer)
            and answer not in ULTRA_SHORT_BUSINESS_NEW_ANSWERS
            and answer not in ULTRA_SHORT_BUSINESS_EXISTING_ANSWERS
        ):
            return _build_ultra_short_category_reply(session_id, user_message, answer), "ultra_short_category"

    if question_type == "sku_count":
        sku_count = _parse_ultra_short_sku_count(answer)
        if sku_count:
            package_key = _infer_package_from_sku_hint(sku_count)
            reply = _build_package_recommendation_reply(
                session_id,
                sku_count,
                package_key,
                range_text=_extract_sku_display_text(user_message, sku_count),
            )
            return reply, "ultra_short_sku_count"

    if question_type == "explain_part":
        part = _infer_ultra_short_explain_part(answer)
        if part:
            return _build_ultra_short_explain_part_reply(session_id, user_message, part), "ultra_short_explain_part"

    if question_type == "pricing_preference":
        if answer in {"monthly", "masik", "মাসিক"}:
            return _build_ultra_short_pricing_preference_reply(session_id, user_message, memory_state, "monthly"), "ultra_short_pricing_preference"
        if answer in {"yearly", "annual", "বার্ষিক", "বাৎসরিক"}:
            return _build_ultra_short_pricing_preference_reply(session_id, user_message, memory_state, "yearly"), "ultra_short_pricing_preference"

    return "", ""


def _build_availability_ping_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    return f"জ্বি{address_text} 🙂 আমি আছি, বলুন কী জানতে চাচ্ছেন?"


def _looks_like_support_contact_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in SUPPORT_CONTACT_PATTERNS)


def _build_support_contact_reply() -> str:
    return SUPPORT_CONTACT_REPLY


def _looks_like_customer_price_request(user_message: str) -> bool:
    return (
        _looks_like_price_question(user_message)
        or _looks_like_offer_request(user_message)
        or _looks_like_offer_total_price_question(user_message)
        or _looks_like_domain_price_question(user_message)
        or _looks_like_monthly_renew_question(user_message)
        or _looks_like_one_time_or_yearly_question(user_message)
        or _looks_like_low_budget_message(user_message)
    )


def _reply_contains_customer_price_amount(reply_text: str) -> bool:
    text = normalize_text(reply_text).lower()
    if not text:
        return False
    known_amounts = {
        details["monthly"] for details in PACKAGE_DETAILS.values()
    } | {
        details["yearly"] for details in PACKAGE_DETAILS.values()
    } | {"1700", "500", "3000"}
    numbers = set(re.findall(r"\b\d{2,6}\b", text))
    if numbers.intersection(known_amounts):
        return True
    return bool(re.search(r"(?:৳|টাকা|taka|tk)\s*\d|\d+\s*(?:টাকা|taka|tk)", text, re.IGNORECASE))


def _sales_first_message_agent_intro(sales_persona: dict | None, history: list) -> str:
    """One-line self intro with fixed rotating name; only on first thread message."""
    if history or not sales_persona:
        return ""
    intro = build_sales_agent_self_intro(sales_persona)
    return f" {intro}" if intro else ""


def _build_relation_first_greeting_reply(
    session_id: str, user_message: str, sales_persona: dict | None = None,
) -> str:
    history = get_sales_history(session_id)
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    intro = _sales_first_message_agent_intro(sales_persona, history)
    should_ask_checkin = not _asked_relation_checkin_recently(session_id, within_hours=18)
    greeting_style = _classify_greeting_style(user_message)

    if greeting_style == "salam":
        if should_ask_checkin:
            return f"ওয়ালাইকুম আসসালাম{address_text} 🙂{intro} আপনি কেমন আছেন?"
        return f"ওয়ালাইকুম আসসালাম{address_text} 🙂{intro} বলুন, কী জানতে চাচ্ছেন?"

    if greeting_style == "nomoskar":
        if should_ask_checkin:
            return f"নমস্কার{address_text} 🙂{intro} আপনি কেমন আছেন?"
        return f"নমস্কার{address_text} 🙂{intro} বলুন, কী জানতে চাচ্ছেন?"

    if greeting_style in {"hello", "hi"}:
        if intro:
            if should_ask_checkin:
                return f"আসসালামু আলাইকুম{address_text} 🙂{intro} কেমন আছেন?"
            return f"আসসালামু আলাইকুম{address_text} 🙂{intro} বলুন, কী জানতে চাচ্ছেন?"
        if should_ask_checkin:
            return f"হ্যালো{address_text} 🙂{intro} কেমন আছেন?"
        return f"হ্যালো{address_text} 🙂{intro} বলুন, কী জানতে চাচ্ছেন?"

    if history and should_ask_checkin:
        return f"জ্বি{address_text} 🙂{intro} কেমন আছেন?"
    if history:
        return f"জ্বি{address_text} 🙂{intro} বলুন, কী জানতে চাচ্ছেন?"
    return f"জ্বি{address_text} 🙂{intro} কীভাবে হেল্প করতে পারি?"


def _looks_like_relation_followup_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in RELATION_FOLLOWUP_PATTERNS)


def _get_gender_hint(session_id: str, user_message: str) -> str:
    lead = get_lead_by_session(session_id) or {}
    push_name = normalize_text(lead.get("whatsapp_push_name") or "")
    push_g = infer_gender_from_whatsapp_push_name(push_name) if push_name else ""
    if push_g:
        return push_g

    memory_state = get_any_active_lead_memory(session_id) or {}
    mem_g = normalize_text(memory_state.get("gender_hint") or "").lower()
    if mem_g not in ("male", "female"):
        mem_g = ""

    msg_raw = infer_gender_hint(user_message)
    msg_g = message_gender_respecting_sticky(mem_g, msg_raw, user_message)
    if msg_g:
        return msg_g
    return mem_g


def _respectful_address(session_id: str, user_message: str) -> str:
    gender_hint = _get_gender_hint(session_id, user_message)
    lead = get_lead_by_session(session_id) or {}
    push = normalize_text(lead.get("whatsapp_push_name") or "")
    mem = get_any_active_lead_memory(session_id) or {}
    cust = normalize_text(mem.get("customer_name") or "")
    display = ""
    if cust:
        display = extract_personal_name_from_push_name(cust)
    elif push:
        display = extract_personal_name_from_push_name(push)

    if display and gender_hint not in ("male", "female"):
        g_from_name = infer_gender_from_whatsapp_push_name(display)
        if g_from_name in ("male", "female"):
            gender_hint = g_from_name

    if display and gender_hint == "female":
        return f"{display} আপু"
    if display and gender_hint == "male":
        return f"{display} ভাইজান"
    if gender_hint == "female":
        return "আপু"
    if gender_hint == "male":
        return "ভাইজান"
    if display:
        return display
    return ""


def _build_relation_followup_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    return f"আলহামদুলিল্লাহ{address_text} 🙂 আমিও ভালো আছি। বলুন, কী জানতে চাচ্ছেন?"


def _looks_like_delayed_start_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    delay_markers = [
        "koyek din por", "koek din por", "kichu din por", "kisu din por",
        "few days", "কয়েক দিন পর", "কয়েক দিন পর", "কয়েকদিন পর",
        "কয়েকদিন পর", "কিছু দিন পর", "কিছুদিন পর",
    ]
    start_markers = [
        "start", "shuru", "শুরু", "কাজ করব", "কাজ করবো",
        "নিব", "নেব", "নিবো", "নেবো",
    ]
    return (
        any(marker in text for marker in delay_markers)
        and any(marker in text for marker in start_markers)
    )


def _classify_pause_or_callback_request(user_message: str) -> str:
    text = normalize_text(user_message).lower()
    if not text:
        return ""

    callback_markers = [
        "call diben", "call dienen", "call dien", "call korben", "কল দিবেন",
        "কল করবেন", "phone diben", "phone korben", "ফোন দিবেন", "ফোন করবেন",
        "kal call", "কাল call", "tomorrow call", "call back", "call arrange",
        "pore call", "পরে কল", "sondhay call", "সন্ধায় call", "সন্ধ্যায় call",
        "sokal call", "সকালে call", "সকাল call", "kal sokal", "কাল সকাল",
        "kal sokale", "কাল সকালে", "tomorrow morning", "evening call",
        "পরে কথা বলব", "পরে কথা বলবো", "pore kotha bolbo", "pore kotha bolben",
        "free hole call", "ফ্রি হলে কল", "সময় হলে কল", "সময় হলে কল",
    ]
    busy_markers = [
        "busy", "byasto", "ব্যস্ত", "ekhon busy", "এখন busy", "এখন ব্যস্ত",
        "ekhon na", "এখন না", "not now", "disturb", "free hole", "ফ্রি হলে",
        "pore kotha hobe", "পরে কথা হবে", "later", "right now na",
        "ami busy", "আমি busy", "আমি ব্যস্ত", "busy achi", "ব্যস্ত আছি",
        "ekhon kaj e", "কাজে আছি", "pore bolbo", "পরে বলবো", "পরে বলব",
        "pore janabo", "পরে জানাবো", "pore dekhi", "পরে দেখি",
        "time lagbe", "সময় লাগবে", "সময় লাগবে", "ektu pore", "একটু পরে",
    ]

    relative_day_callback = bool(
        re.search(r"\b(?:after|in)\s+\d{1,2}\s+days?\b", text)
        or re.search(r"[0-9০-৯]{1,2}\s*(?:din|দিন)\s*(?:por|pore|পর|পরে)", text)
    )
    if any(marker in text for marker in callback_markers) or relative_day_callback:
        return "callback"
    if any(marker in text for marker in busy_markers) or _looks_like_delayed_start_request(text):
        return "busy"
    return ""


def _build_callback_request_reply(session_id: str, user_message: str, callback_at: datetime | None = None) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    if callback_at:
        local_dt = callback_at.astimezone(APP_LOCAL_TIMEZONE)
        today = datetime.now(APP_LOCAL_TIMEZONE).date()
        if local_dt.date() == today:
            day_text = "আজ"
        elif local_dt.date() == today + timedelta(days=1):
            day_text = "কাল"
        else:
            day_text = local_dt.strftime("%d %b")
        time_text = local_dt.strftime("%I:%M %p").lstrip("0").replace("AM", "am").replace("PM", "pm")
        return (
            f"ঠিক আছে{address_text} 🙂 {day_text} {time_text} সময়টা ধরে রাখছি। "
            "এর আগে আমি আর sales message দিয়ে disturb করব না।"
        )
    return (
        f"ঠিক আছে{address_text} 🙂 আপনি free হলে একটা convenient time লিখে দেবেন। "
        "এর আগে আমি আর disturb করছি না।"
    )


def _build_missed_call_reply(session_id: str, bot_type: str = "sales") -> str:
    address = _respectful_address(session_id, "")
    address_text = f" {address}" if address else ""
    if normalize_text(bot_type).lower() == "support":
        return (
            f"জি{address_text} 🙂 এই মুহূর্তে call receive করার মতো কেউ available ছিলেন না। "
            "আপনার numberটা note করে রাখা হয়েছে, অল্প সময়ের মধ্যে call back করা হবে ইনশাআল্লাহ।"
        )
    return (
        f"জি{address_text} 🙂 এই মুহূর্তে call receive করার মতো কোনো sales person available নেই। "
        "আপনার numberটা note করে রাখা হয়েছে, অল্প সময়ের মধ্যে call back করা হবে ইনশাআল্লাহ।"
    )


def _build_busy_pause_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    if _looks_like_delayed_start_request(user_message):
        return (
            f"ঠিক আছে{address_text} 🙂 আপনি এখন busy, কোনো সমস্যা নেই। "
            "কয়েকদিন পর ready হলে তখন থেকেই আমরা start করতে পারব। "
            "কত দিন পর আবার যোগাযোগ করলে আপনার জন্য সুবিধা হবে?"
        )
    return (
        f"ঠিক আছে{address_text} 🙂 আপনি free হলে জানাবেন। "
        "আমি এখন আর disturb করছি না।"
    )


def _looks_like_payment_proof_submission(
    session_id: str,
    user_message: str = "",
    media_type: str = "",
) -> bool:
    text = normalize_text(user_message).lower()
    memory_state = get_any_active_lead_memory(session_id) or {}
    lead_row = get_lead_by_session(session_id) or {}
    has_payment_context = bool(
        memory_state.get("payment_intent")
        or normalize_text(memory_state.get("sales_stage") or "").lower() in {"hot_lead", "converted", "handoff_needed"}
        or normalize_text(lead_row.get("last_interaction_type") or "").lower() == "payment_promise"
    )

    txid_patterns = [
        r"\btransaction\s*id\b",
        r"\btranx\s*id\b",
        r"\btrx\s*id\b",
        r"\btxid\b",
        r"\bref(?:erence)?\s*(?:id|no|number)\b",
    ]
    proof_keywords = [
        "payment screenshot",
        "screenshot dilam",
        "screen shot dilam",
        "ss dilam",
        "proof dilam",
        "payment proof",
        "trx দিলাম",
        "transaction id দিলাম",
        "ট্রানজেকশন আইডি",
        "স্ক্রিনশট",
        "screenshot",
        "proof",
        "payment done",
        "payment korechi",
        "পেমেন্ট করেছি",
        "bkash sent",
        "nagad sent",
    ]
    payment_context_keywords = ["payment", "পেমেন্ট", "bkash", "nagad", "merchant", "টাকা", "sent", "done"]

    if any(re.search(pattern, text, re.IGNORECASE) for pattern in txid_patterns):
        return True

    if any(keyword in text for keyword in proof_keywords) and (
        has_payment_context or any(keyword in text for keyword in payment_context_keywords)
    ):
        return True

    if media_type in {"image", "document"} and has_payment_context:
        return True

    return False


def _build_payment_proof_ack_reply(session_id: str, user_message: str = "") -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        f"জি{address_text} 🙂 payment proof / transaction ID note করলাম। check করে আপনাকে confirm করছি ইনশাআল্লাহ।",
        f"ঠিক আছে{address_text} 🙂 payment-এর screenshot / transaction ID পেয়ে গেলাম। verify করে আপনাকে জানানো হবে ইনশাআল্লাহ।",
        f"জি{address_text} 🙂 payment detailsটা note করা হয়েছে। check করে confirm update দিচ্ছি ইনশাআল্লাহ।",
    ]
    return variants[abs(hash(f'{session_id}:{normalize_text(user_message)}')) % len(variants)]


def _looks_like_website_intent_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in WEBSITE_INTENT_PATTERNS)


def _build_website_intent_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    return f"অবশ্যই{address_text} 🙂 কী ধরনের বিজনেসের জন্য ওয়েবসাইট করতে চাচ্ছেন?"


def _is_cold_lead_context(
    history_records: list | None,
    memory_state: dict | None,
    current_lead: dict | None,
) -> bool:
    memory_state = memory_state or {}
    current_lead = current_lead or {}
    if normalize_text(current_lead.get("status") or "").lower() in {"converted", "lost"}:
        return False
    if any(
        memory_state.get(key)
        for key in ["business_type", "sku_count", "suggested_package", "customer_selected_package", "business_path"]
    ):
        return False
    assistant_turns = sum(
        1
        for item in (history_records or [])
        if normalize_text((item or {}).get("role") or "").lower() == "assistant"
    )
    user_turns = sum(
        1
        for item in (history_records or [])
        if normalize_text((item or {}).get("role") or "").lower() == "user"
    )
    return assistant_turns == 0 and user_turns <= 1


def _is_first_contact_history(history_records: list | None) -> bool:
    return not any(
        normalize_text((item or {}).get("role") or "").lower() == "assistant"
        for item in (history_records or [])
    )


def _build_cold_lead_opener_replies(
    session_id: str,
    user_message: str,
    sales_persona: dict | None = None,
) -> tuple[str, str]:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    intro = _sales_first_message_agent_intro(sales_persona, [])
    style = _classify_greeting_style(user_message)

    if style == "salam":
        first_reply = f"ওয়ালাইকুম আসসালাম{address_text} 🙂{intro}"
    elif style == "nomoskar":
        first_reply = f"নমস্কার{address_text} 🙂{intro}"
    else:
        first_reply = f"আসসালামু আলাইকুম{address_text} 🙂{intro}"

    second_reply = _build_first_contact_service_overview_question(user_message)
    return first_reply, second_reply


def _build_first_contact_service_overview_question(user_message: str = "") -> str:
    overview = (
        "আমরা custom ও theme-based eCommerce website development service দিই, "
        "যেখানে monthly বা yearly subscription plan রয়েছে। "
    )
    topic = detect_primary_question_topic(user_message)

    if topic == "demo":
        return (
            f"{overview}আপনি কী ধরনের product বা business নিয়ে কাজ করছেন? "
            "জানালে সেই category অনুযায়ী relevant demo share করতে পারব।"
        )
    if topic in {"pricing", "subscription"}:
        return (
            f"{overview}আপনার business-এ আনুমানিক কতগুলো product থাকবে? "
            "জানালে suitable package আর exact price বলতে পারব।"
        )

    related_questions = {
        "hosting": "Hosting-এর included service নাকি existing hosting use—কোনটা জানতে চাচ্ছেন?",
        "domain": "আপনার আগে থেকেই domain আছে, নাকি নতুন domain নিতে চান?",
        "technology": "Tech stack-এর সাথে security/scalability sideটাও জানতে চান?",
        "customization": "আপনি design-এর কোন অংশটা customize করতে চাচ্ছেন?",
        "coding": "আপনি coding ছাড়াই admin panel থেকে manage করার process জানতে চান?",
        "admin_access": "Admin panel থেকে কোন কাজটা control করতে চান?",
        "delivery": "আপনার websiteটা কবে নাগাদ ready প্রয়োজন?",
        "courier": "আপনি কোন courier service ব্যবহার করতে চান?",
        "payment": "আপনি website payment gateway নাকি package payment process জানতে চাচ্ছেন?",
        "features": "আপনি কোন specific feature সম্পর্কে জানতে চান?",
    }
    if topic in related_questions:
        return f"{overview}{related_questions[topic]}"

    return (
        f"{overview}আপনি নতুন eCommerce website তৈরি করতে চান, নাকি feature, "
        "pricing, demo বা process সম্পর্কে জানতে চান?"
    )


def _looks_like_ad_default_website_opener(
    user_message: str,
    history: list | None = None,
    history_records: list | None = None,
    memory_state: dict | None = None,
    current_lead: dict | None = None,
) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False

    ad_markers = [
        "নিজের e-commerce website",
        "nijer e-commerce website",
        "নিজের ecommerce website",
        "nijer ecommerce website",
        "নিজের e-commer",
        "nijer e-commer",
        "আমি চাই আমার নিজের e-commer",
        "ami chai amar nijer e-commer",
        "e-commerce website banate chai",
        "ecommerce website banate chai",
        "নিজের website বানাতে চাই",
        "nijer website banate chai",
    ]
    greeting_markers = ["hi", "hello", "হাই", "হ্যালো"]
    if not (
        any(marker in text for marker in ad_markers)
        and any(marker in text for marker in greeting_markers)
    ):
        return False

    memory_state = memory_state or {}
    current_lead = current_lead or {}
    if any(
        memory_state.get(key)
        for key in ["business_type", "sku_count", "suggested_package", "customer_selected_package"]
    ):
        return False
    if normalize_text(current_lead.get("status") or "").lower() in {"converted", "lost"}:
        return False

    if history_records is None and history:
        history_records = history
    history_records = history_records or []
    if not history_records:
        return True

    user_turns = 0
    assistant_turns = 0
    for item in history_records:
        role = normalize_text((item or {}).get("role") or "").lower()
        if role == "user":
            user_turns += 1
        elif role == "assistant":
            assistant_turns += 1

    return user_turns <= 3 and assistant_turns <= 2


def _has_sales_intro_in_history(history_records: list | None) -> bool:
    for item in history_records or []:
        role = normalize_text((item or {}).get("role") or "").lower()
        content = normalize_text((item or {}).get("content") or "")
        if role == "assistant" and (
            "eBitans থেকে" in content
            or "eBitans-এর পক্ষ থেকে" in content
            or "eBitans-এ Sales Executive হিসেবে কর্মরত" in content
        ):
            return True
    return False


def _has_online_business_discovery_in_history(history_records: list | None) -> bool:
    for item in history_records or []:
        role = normalize_text((item or {}).get("role") or "").lower()
        content = normalize_text((item or {}).get("content") or "").lower()
        if role != "assistant" or not content:
            continue
        if (
            "already online" in content
            or "online business করছেন" in content
            or "online-এ business করছেন" in content
            or "online-এ sell করছেন" in content
            or "নতুনভাবে start" in content
        ):
            return True
    return False


def _has_recent_ad_default_website_context(
    user_message: str,
    history_records: list | None = None,
) -> bool:
    if _looks_like_ad_default_website_opener(user_message):
        return True
    for item in reversed(history_records or []):
        role = normalize_text((item or {}).get("role") or "").lower()
        content = normalize_text((item or {}).get("content") or "")
        if role == "user" and _looks_like_ad_default_website_opener(content):
            return True
    return False


def _should_force_ad_default_business_flow(
    session_id: str,
    user_message: str,
    history_records: list | None,
    memory_state: dict | None,
    current_lead: dict | None,
) -> bool:
    memory_state = memory_state or {}
    current_lead = current_lead or {}
    normalized_answer = _normalize_ultra_short_answer(user_message)
    if _infer_ultra_short_business_status(normalized_answer, ""):
        return False
    if normalize_text(current_lead.get("status") or "").lower() in {"converted", "lost"}:
        return False
    if memory_state.get("business_path") or memory_state.get("business_type"):
        return False
    if _has_online_business_discovery_in_history(history_records):
        return False
    if not _has_recent_ad_default_website_context(user_message, history_records):
        return False

    user_turns = 0
    assistant_turns = 0
    for item in history_records or []:
        role = normalize_text((item or {}).get("role") or "").lower()
        if role == "user":
            user_turns += 1
        elif role == "assistant":
            assistant_turns += 1
    return user_turns <= 4 and assistant_turns <= 3


def _build_ad_default_website_opener_replies(
    session_id: str,
    user_message: str,
    sales_persona: dict | None = None,
) -> tuple[str, str]:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    intro = _sales_first_message_agent_intro(sales_persona, [])
    style = _classify_greeting_style(user_message)
    if style == "salam":
        first_reply = f"ওয়ালাইকুম আসসালাম{address_text} 🙂{intro}"
    elif style == "nomoskar":
        first_reply = f"নমস্কার{address_text} 🙂{intro}"
    else:
        first_reply = f"আসসালামু আলাইকুম{address_text} 🙂{intro}"
    return first_reply, _build_first_contact_service_overview_question(user_message)


def _build_ad_default_business_status_question(session_id: str, user_message: str) -> str:
    return _build_first_contact_service_overview_question(user_message)


def _classify_paid_client_intent(user_message: str) -> str:
    text = normalize_text(user_message).lower()
    if not text:
        return ""

    support_keywords = [
        "সমস্যা", "problem", "issue", "কাজ হচ্ছে না", "kaj hocche na", "পারছি না",
        "কীভাবে", "কিভাবে", "how do", "login", "dashboard", "admin panel", "product upload",
        "product add", "পণ্য add", "পণ্য আপলোড", "theme", "design change", "courier",
        "delivery", "payment setup", "payment method", "gateway", "ssl", "domain", "dns",
        "settings", "setting", "order আসছে না", "order hocche na", "website open hocche na",
    ]
    upgrade_keywords = [
        "upgrade", "plan change", "higher plan", "আরো product", "আরও product", "আরো staff",
        "আরও staff", "team বেড়েছে", "team বেড়েছে", "growth", "scale", "bigger plan",
        "premium", "standard plus", "add-on", "addon", "new feature লাগবে", "extra feature",
    ]

    if any(keyword in text for keyword in support_keywords):
        return "support"
    if any(keyword in text for keyword in upgrade_keywords):
        return "upgrade"
    return ""


def _build_paid_client_onboarding_or_greeting_reply(
    session_id: str,
    user_message: str,
    memory_state: dict | None = None,
) -> str:
    memory_state = memory_state or {}
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    onboarding_step = int(memory_state.get("onboarding_step") or 0)

    if onboarding_step <= 0:
        onboarding = get_onboarding_message(1)
        return f"জ্বি{address_text} 🙂 আপনি তো already আমাদের client। {onboarding}"

    return f"জ্বি{address_text} 🙂 আপনি তো already আমাদের client। বলুন, আজ কোন জায়গায় help লাগবে?"


def _build_paid_client_support_reply(
    session_id: str,
    user_message: str,
    memory_state: dict | None = None,
) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    text = normalize_text(user_message).lower()

    if any(marker in text for marker in ["payment", "gateway", "ssl", "bkash", "nagad", "পেমেন্ট"]):
        return f"জ্বি{address_text} 🙂 আপনি তো already আমাদের client, direct help করছি। payment setup side-এ help লাগলে বলুন — আপনি শুধু *COD* রাখবেন, নাকি *online payment gateway*-ও চালু করতে চান?"
    if any(marker in text for marker in ["courier", "delivery", "কুরিয়ার", "ডেলিভারি", "pathao", "redx", "steadfast"]):
        return f"জ্বি{address_text} 🙂 courier side-এ help করছি। আপনি কোন courier connect করতে চাচ্ছেন — *Pathao*, *RedX*, নাকি *Steadfast*?"
    if any(marker in text for marker in ["product", "পণ্য", "upload", "add", "category"]):
        return f"জ্বি{address_text} 🙂 product upload side-এ help করছি। আপনি কি ১টা-২টা product manually add করতে চাচ্ছেন, নাকি অনেকগুলো একসাথে upload করার উপায় জানতে চাচ্ছেন?"
    if any(marker in text for marker in ["login", "dashboard", "admin panel", "ড্যাশবোর্ড", "লগইন"]):
        return f"জ্বি{address_text} 🙂 login/dashboard side-এ help করছি। exact কোন জায়গায় আটকে গেছেন সেটা বলুন, আমি step by step guide করছি।"
    if any(marker in text for marker in ["theme", "design", "customize", "ডিজাইন"]):
        return f"জ্বি{address_text} 🙂 design/customization side-এ help করছি। কোন sectionটা change করতে চাচ্ছেন সেটা বলুন, আমি next stepটা short করে বুঝিয়ে দিচ্ছি।"
    return f"জ্বি{address_text} 🙂 আপনি তো already আমাদের client, তাই sales side না গিয়ে direct help করছি। বলুন, কোন জায়গায় সমস্যা হচ্ছে?"


def _build_paid_client_upgrade_reply(
    session_id: str,
    user_message: str,
    memory_state: dict | None = None,
) -> str:
    memory_state = memory_state or {}
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    package_name = str(memory_state.get("suggested_package") or "").title().strip()
    if package_name:
        return (
            f"জ্বি{address_text} 🙂 আপনি যেহেতু already আমাদের client, current *{package_name}* setup ধরে upgrade/add-on sideটা দেখি। "
            "আপনার দরকারটা কি *আরো product capacity*, *team access*, নাকি *extra feature*?"
        )
    return f"জ্বি{address_text} 🙂 আপনি যেহেতু already আমাদের client, upgrade/add-on sideটা দেখে নিতে পারি। আপনার দরকারটা কি *আরো product*, *team access*, নাকি *extra feature*?"


def _looks_like_delivery_timeline_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in DELIVERY_TIMELINE_PATTERNS)


def _looks_like_about_ebitans_question(user_message: str) -> bool:
    return looks_like_ebitans_overview_request(user_message)


def _looks_like_domain_availability_question(user_message: str) -> bool:
    return looks_like_domain_availability_question(user_message)


def _looks_like_domain_price_question(user_message: str) -> bool:
    return looks_like_domain_price_question(user_message)


def _looks_like_office_meeting_policy_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in OFFICE_MEETING_POLICY_PATTERNS)


def _looks_like_pay_after_work_objection(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in PAY_AFTER_WORK_PATTERNS)


def _build_about_ebitans_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    memory_state = get_any_active_lead_memory(session_id) or {}
    return build_ebitans_overview_reply(
        address=address,
        business_type=memory_state.get("business_type") or "",
    )


def _build_office_meeting_policy_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    return (
        f"জি{address_text} 🙂 আমরা সাধারণত client-এর office-এ গিয়ে meet করি না। "
        "তবে চাইলে আপনি আমাদের office-এ এসে details দেখে service confirm করতে পারবেন। "
        "আর service নেওয়ার পর office-এ এসে training নিয়েও যেতে পারবেন।"
    )


def _looks_like_monthly_to_yearly_upgrade_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in MONTHLY_TO_YEARLY_UPGRADE_PATTERNS)


def _looks_like_yearly_subscription_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    yearly_markers = [
        "yearly subscription",
        "annual subscription",
        "yearly package",
        "annual package",
        "বার্ষিক সাবস্ক্রিপশন",
        "বাৎসরিক সাবস্ক্রিপশন",
        "বাৎসরিক subscription",
        "বার্ষিক subscription",
        "বার্ষিক প্যাকেজ",
        "বাৎসরিক প্যাকেজ",
        "বছরের package",
        "বছরের subscription",
        "1 year subscription",
        "one year subscription",
    ]
    availability_markers = [
        "ache",
        "আছে",
        "den",
        "দেন",
        "koren",
        "করেন",
        "sell",
        "বিক্রি",
        "nite parbo",
        "নিতে পারবো",
        "নিতে পারব",
        "pabo",
        "পাবো",
        "hobe",
        "হবে",
    ]
    if any(marker in text for marker in yearly_markers):
        return True
    return (
        any(marker in text for marker in ["yearly", "annual", "বার্ষিক", "বাৎসরিক"])
        and any(marker in text for marker in ["subscription", "package", "plan", "প্ল্যান", "প্যাকেজ", "সাবস্ক্রিপশন"])
        and any(marker in text for marker in availability_markers)
    )


def _build_yearly_subscription_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 হ্যাঁ, আমাদের *বার্ষিক subscription package* আছে। "
            "আপনি চাইলে মাসিক বা বার্ষিক, যেকোনো option থেকেই শুরু করতে পারেন। "
            "তবে long-term plan থাকলে yearly sideটা সাধারণত বেশি practical হয়।"
        ),
        (
            f"অবশ্যই{address_text} 🙂 yearly package নেওয়ার option আছে। "
            "চাইলে শুরুতেই 1 বছরের জন্য website subscription নিতে পারবেন। "
            "অনেকে monthly compare করে পরে yearly নেন, আবার অনেকে শুরু থেকেই yearly নিয়ে settle করেন।"
        ),
        (
            f"জি{address_text} 🙂 হ্যাঁ, আমরা website-এর *বাৎসরিক plan* দিই। "
            "মানে চাইলে একবারে yearly subscription নিয়েও শুরু করা যাবে। "
            "পরে চাইলে আমি package অনুযায়ী monthly আর yearly দুটো side short করে compare করেও বুঝিয়ে দিতে পারি।"
        ),
        (
            f"হ্যাঁ{address_text} 🙂 yearly subscription available আছে। "
            "আপনার business plan অনুযায়ী monthly বা yearly যেটা বেশি comfortable, সেখান থেকেই শুরু করা যাবে। "
            "চাইলে আমি এখন short করে yearly sideটা explain করি।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "yearly_subscription")


def _build_monthly_to_yearly_upgrade_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 অবশ্যই পারবেন। "
            "চাইলে শুরুতে *monthly package* দিয়ে শুরু করতে পারেন, পরে সুবিধামতো *yearly package*-এ চলে যেতে পারবেন। "
            "অনেকেই আগে monthly নিয়ে systemটা use করে comfortable হন, তারপর yearly-তে যান। "
            "আর yearly নিলে long term-এ better value পাওয়া যায়, তখন আমি আপনার জন্য *special offer* sideটাও দেখে দিতে পারি।"
        ),
        (
            f"অবশ্যই{address_text} 🙂 monthly থেকে পরে *yearly package*-এ যাওয়া যাবে। "
            "তাই শুরুতে monthly দিয়ে comfortable হয়ে নিতে পারেন, পরে ready feel করলে yearly-তে move করতে পারবেন। "
            "অনেকে এইভাবেই শুরু করেন। "
            "আর yearly option নিলে আমি চাইলে আপনার জন্য একটু *special offer* sideও check করে দিতে পারি।"
        ),
        (
            f"জি{address_text} 🙂 এটা possible। "
            "আপনি এখন *monthly* দিয়ে শুরু করলেও পরে *yearly package* নিতে পারবেন। "
            "শুরুতে monthly নিলে systemটা বুঝে নেওয়া easy হয়, তারপর yearly-তে গেলে long-term sideটা বেশি practical হয়। "
            "চাইলে তখন yearly optionটা আমি short করে হিসাবসহ বুঝিয়ে দেব।"
        ),
        (
            f"হ্যাঁ{address_text} 🙂 monthly plan নিয়ে পরে yearly-তে upgrade করা যাবে। "
            "তাই pressure ছাড়া monthly দিয়ে শুরু করতে পারেন, পরে যখন মনে হবে ঠিক আছে তখন yearly option-এ যেতে পারবেন। "
            "আর yearly-তে গেলে value sideটা usually better হয়, তখন আপনার জন্য personalized *offer* দেখার সুযোগও থাকে।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "monthly_to_yearly_upgrade")


def _looks_like_tech_stack_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in TECH_STACK_PATTERNS)


def _build_tech_stack_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 আমাদের platformটা modern tech stack দিয়ে build করা। "
            "আমরা মূলত *Laravel*, *React.js* আর *Next.js* use করি। "
            "এগুলোর কারণে website fast, secure আর long-term use-এর জন্য stable থাকে। "
            "সহজভাবে বললে, এটা শুধু একটা সাধারণ website না, business run করার মতো professional eCommerce system।"
        ),
        (
            f"জি{address_text} 🙂 আমরা modern technology use করি। "
            "Mainly *Laravel* backend আর *React.js*, *Next.js* frontend side-এ কাজ করে। "
            "এতে website performance ভালো থাকে, security strong থাকে, আর future-এ scale করলেও stable থাকে। "
            "মানে long-term business use-এর জন্য solid setup পাবেন।"
        ),
        (
            f"আমাদের systemটা ready-made simple কিছু না{address_text} 🙂 "
            "এটা *Laravel*, *React.js* আর *Next.js* technology-তে build করা। "
            "তাই website fast loading, secure আর scalable থাকে। "
            "সহজভাবে বললে, business grow করার মতো professional eCommerce setup-ই পাবেন।"
        ),
        (
            f"ভাইজান{address_text} 🙂 technology side থেকে আমাদের setupটা strong। "
            "আমরা *Laravel*, *React.js* আর *Next.js* use করি। "
            "এর benefit হলো website smooth থাকে, নিরাপদ থাকে, আর future growth handle করাও easy হয়। "
            "মানে শুধু design না, backend side-ও business-ready থাকে।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "tech_stack")


def _looks_like_industry_experience_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(re.search(pattern, text, re.IGNORECASE) for pattern in INDUSTRY_EXPERIENCE_PATTERNS)


def _build_industry_experience_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 আমরা প্রায় *6 বছর* ধরে এই industry-তে কাজ করছি। "
            "এখন পর্যন্ত আমাদের প্রায় *50 হাজারেরও বেশি registered client* আছে, যাদেরকে নিয়মিত service দেওয়া হচ্ছে। "
            "তাই experience side থেকে নিশ্চিন্ত থাকতে পারেন।"
        ),
        (
            f"আলহামদুলিল্লাহ{address_text} 🙂 আমরা *6 বছর* যাবৎ এই sector-এ আছি। "
            "বর্তমানে প্রায় *50,000+ registered client* আমাদের platform use করেছেন বা করছেন। "
            "মানে এটা নতুন কিছু না, long time ধরে tested একটা service।"
        ),
        (
            f"জি{address_text} 🙂 আমরা দীর্ঘ *6 বছর* ধরে এই কাজ করছি। "
            "আমাদের প্রায় *50 হাজারের বেশি registered client base* আছে, আর তাদেরকে আমরা নিয়মিত support দিয়ে যাচ্ছি। "
            "সুতরাং experience আর continuity দুটোই আছে।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "industry_experience")


def _looks_like_cheap_competitor_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(re.search(pattern, text, re.IGNORECASE) for pattern in CHEAP_COMPETITOR_PATTERNS)


def _build_cheap_competitor_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 কম দামে website পাওয়া যায় ঠিকই, কিন্তু বেশিরভাগ ক্ষেত্রে সব প্রয়োজনীয় feature একসাথে পাওয়া যায় না। "
            "শুরুতে price কম মনে হলেও পরে payment, courier, customization, support বা অন্য feature-এর জন্য extra charge আসতে পারে। "
            "আমাদের ক্ষেত্রে আপনি যে package নেন, তার ভেতরেই business-ready প্রয়োজনীয় সুবিধাগুলো একসাথে পান।"
        ),
        (
            f"এই pointটা অনেকেই জিজ্ঞেস করেন{address_text} 🙂 অন্যরা কম price দিতে পারে, কিন্তু eCommerce website-এর জন্য যত ধরনের practical feature দরকার, সবসময় সেগুলো ওই price-এর ভেতরে থাকে না। "
            "অনেক সময় website বানানোর পরে add-on feature বা support-এর জন্য আলাদা টাকা লাগে। "
            "আমরা চেষ্টা করি package-এর ভেতরেই useful সুবিধাগুলো ready করে দিতে, যাতে পরে hidden extra cost কমে।"
        ),
        (
            f"জি{address_text} 🙂 শুধু কম price দেখলে comparisonটা পুরোটা বোঝা যায় না। "
            "কারণ eCommerce website-এর আসল value থাকে feature, stability, support আর future use-এর উপর। "
            "শুরুতে কম খরচে setup করলেও পরে যদি basic জিনিসের জন্য extra দিতে হয়, তখন মোট খরচই বেশি হয়ে যায়। "
            "আমাদের package structureটা এই জায়গাতেই practical।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "cheap_competitor")


def _looks_like_code_share_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(re.search(pattern, text, re.IGNORECASE) for pattern in CODE_SHARE_PATTERNS)


def _build_code_share_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 eBitans মূলত *no-code platform* ধরনের system, তাই এখানে code share করার questionটা সেভাবে আসে না। "
            "আপনার coding জানার দরকার হবে না, admin panel থেকেই product add, design change, personal info update আর website-এর দরকারি control করতে পারবেন।"
        ),
        (
            f"আসলে{address_text} eBitans use করতে code নিয়ে কাজ করতে হয় না 🙂 "
            "আপনি account register করে admin panel থেকে website manage করতে পারবেন। "
            "তাই code share-এর বদলে আমরা full admin control দিই, যাতে non-technical user-ও সহজে সব handle করতে পারেন।"
        ),
        (
            f"জি{address_text} 🙂 এটা developer-based custom code handover model না, বরং admin panel based no-code system। "
            "মানে login করে খুব সহজে product, design, content আর basic website settings control করতে পারবেন। "
            "তাই coding knowledge ছাড়াই manage করা যাবে।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "code_share")


def _looks_like_ip_block_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(re.search(pattern, text, re.IGNORECASE) for pattern in IP_BLOCK_PATTERNS)


def _build_ip_block_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 IP block করা যায়। "
            "আর যদি বুঝতে পারেন কোনো customer fake order করছে, চাইলে তাকে সরাসরি block করেও রাখা যাবে, যাতে পরে আবার order করতে না পারে।"
        ),
        (
            f"অবশ্যই{address_text} 🙂 security side-এ block option আছে। "
            "বিশেষ করে fake order concern থাকলে suspicious customer-কে block করে future order stop করা যায়।"
        ),
        (
            f"জি{address_text} 🙂 block control দেওয়া যায়। "
            "যদি দেখেন কোনো number বা customer থেকে বারবার fake order হচ্ছে, তখন তাকে block করে রাখলে পরে আর order place করতে পারবে না।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "ip_block")


def _looks_like_landing_page_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(re.search(pattern, text, re.IGNORECASE) for pattern in LANDING_PAGE_PATTERNS)


def _build_landing_page_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 website-এর ভেতরেই landing page তৈরি করা যাবে। "
            "একই domain/hosting-এর under-এ এটা থাকবে, আর চাইলে আলাদা product বা campaign-এর জন্য আলাদা landing page-ও বানানো যাবে।"
        ),
        (
            f"অবশ্যই{address_text} 🙂 website-এর ভেতরেই landing page setup করা সম্ভব। "
            "মানে main website-এর সাথেই থাকবে, আলাদা product বা promotion-এর জন্য different landing page ব্যবহার করতে পারবেন।"
        ),
        (
            f"জি{address_text} 🙂 landing page বানানো যাবে। "
            "এটা একই website environment-এর মধ্যেই থাকবে, তাই চাইলে একেকটা product বা offer-এর জন্য আলাদা landing page করে নিতে পারবেন।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "landing_page")


def _looks_like_package_domain_hosting_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return looks_like_package_hosting_inclusion_question(text) or (
        bool(text)
        and any(re.search(pattern, text, re.IGNORECASE) for pattern in PACKAGE_DOMAIN_HOSTING_PATTERNS)
    )


def _build_package_domain_hosting_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    if looks_like_package_hosting_inclusion_question(user_message):
        return build_package_hosting_inclusion_answer(address)

    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 package-এর সাথে *cloud hosting* থাকবে, আর website fast রাখার জন্য *high bandwidth support*ও থাকে। "
            "শুরুতে একটি *free subdomain* পাবেন। "
            "নিজের custom domain নিতে চাইলে সেটাও connect করা যাবে।"
        ),
        (
            f"অবশ্যই{address_text} 🙂 hosting sideটা package-এর মধ্যেই থাকে। "
            "সাথে শুরুতে free subdomain দেওয়া হয়, আর website fast run করার জন্য cloud hosting support থাকে। "
            "পরে চাইলে নিজের domain connect করেও use করতে পারবেন।"
        ),
        (
            f"জি{address_text} 🙂 hosting included থাকবে, তাই আলাদা hosting নিয়ে ভাবতে হবে না। "
            "সাথে free subdomain দেওয়া হয়, আর custom domain চাইলে পরে সেটাও connect করা যাবে। "
            "মানে package নিয়েই website run করার base setup ready থাকবে।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "package_domain_hosting")


def _looks_like_own_domain_hosting_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return bool(text) and any(re.search(pattern, text, re.IGNORECASE) for pattern in OWN_DOMAIN_HOSTING_PATTERNS)


def _build_own_domain_hosting_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    variants = [
        (
            f"জি{address_text} 🙂 আপনার নিজের *domain* use করা যাবে। "
            "তবে existing hosting সাধারণত এখানে match করবে না, তাই hosting sideটা use করা যাবে না। "
            "আমাদের এই system run করার জন্য cloud hosting দরকার হয়, সে জন্য package-এর সাথে hosting provide করা হয়।"
        ),
        (
            f"আপনার domainটা অবশ্যই connect করতে পারবেন{address_text} 🙂 "
            "কিন্তু hosting configuration বেশিরভাগ ক্ষেত্রে আমাদের system-এর সাথে match করে না, তাই old hostingটা use করা যায় না। "
            "এই কারণেই package-এর ভেতর আমরা hosting include করি।"
        ),
        (
            f"জি{address_text} 🙂 domain use করতে পারবেন, এটা কোনো সমস্যা না। "
            "কিন্তু hosting sideটা usually compatible হয় না, কারণ আমাদের platform cloud hosting environment-এ run করে। "
            "তাই hosting আমরা package-এর সাথেই দিয়ে থাকি।"
        ),
    ]
    return _pick_non_repeated_variant(session_id, variants, "own_domain_hosting")


def _build_pay_after_work_objection_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    return (
        f"জি{address_text} 🙂 পুরো কাজ আগে complete করে তারপর payment নেওয়া আমাদের process না। "
        "কারণ website setup, design/configuration আর technical কাজ শুরু করতেই team time allocate করতে হয়। "
        "তবে আপনি comfortable feel করার জন্য আগে *demo*, *live client website*, feature details দেখে নিতে পারেন। "
        "আর চাইলে registration করে *3 দিনের free trial* নিয়েও systemটা আগে দেখে নিতে পারবেন।"
    )


def _build_delivery_timeline_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    history = get_sales_history_records(session_id) or []

    timeline_replies = 0
    for item in history:
        if normalize_text(item.get("role") or "").lower() != "assistant":
            continue
        content = normalize_text(item.get("content") or "").lower()
        if not content:
            continue
        if ("1 থেকে 5 মিনিট" in content or "৩ দিন থেকে 7 দিন" in content or "3 দিন থেকে 7 দিন" in content):
            timeline_replies += 1

    variants = [
        (
            f"জি{address_text} 🙂 ডেভেলপ করতে সাধারণত *1 থেকে 5 মিনিট* লাগে। "
            "আর পুরো সেটআপ শেষ হতে *3 দিন থেকে 7 দিন* সময় লাগে—"
            "এটা depend করে আপনি product/category/logo/color আর payment setup-এর তথ্য কত দ্রুত দেন তার উপর।"
        ),
        (
            f"অবশ্যই{address_text} 🙂 core website build খুব দ্রুত হয়, সাধারণত *1-5 মিনিটের মধ্যে*। "
            "তবে data + settings complete করে live-ready করতে *3-7 দিন* লাগতে পারে, "
            "কারণ product, category, logo, color আর payment setup inputs যত তাড়াতাড়ি পাব, তত দ্রুত handover হবে।"
        ),
        (
            f"ইনশাআল্লাহ{address_text} 🙂 basic develop part *সর্বোচ্চ 5 মিনিটের মধ্যে* করা যায়। "
            "final setup & handover timeline usually *3 থেকে 7 দিন*, "
            "যেটা মূলত আপনার পক্ষ থেকে product list, category, branding assets আর payment setup details দেওয়ার গতির উপর নির্ভর করে।"
        ),
        (
            f"নিশ্চিন্ত থাকুন{address_text} 🙂 website develop করা *1-5 মিনিট* এর কাজ। "
            "কিন্তু complete configure করে হাতে দিতে সাধারণত *3-7 দিন* সময় ধরি—"
            "বিশেষ করে product/category/logo/color + payment info কত দ্রুত finalize হচ্ছে সেটার উপর timeline ঠিক হয়।"
        ),
    ]
    return variants[timeline_replies % len(variants)]


def _build_domain_availability_reply(session_id: str, user_message: str) -> str:
    return build_domain_availability_reply(user_message)


def _build_domain_price_reply(session_id: str, user_message: str) -> str:
    return _build_price_callback_reply(session_id, user_message)


def _looks_like_price_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in PRICE_QUESTION_PATTERNS)


def _looks_like_monthly_renew_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in MONTHLY_RENEW_QUESTION_PATTERNS)


def _looks_like_one_time_or_yearly_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in ONE_TIME_OR_YEARLY_QUESTION_PATTERNS)


def _used_assistant_texts(session_id: str, limit: int = 120) -> set[str]:
    history = get_sales_history_records(session_id, limit=limit) if session_id else []
    return {
        normalize_text(item.get("content") or "")
        for item in history
        if normalize_text(item.get("role") or "").lower() == "assistant"
    }


def _pick_non_repeated_variant(session_id: str, variants: list[str], salt: str = "") -> str:
    if not variants:
        return ""
    used_texts = _used_assistant_texts(session_id)
    seed = len(used_texts) + sum(ord(ch) for ch in normalize_text(salt))
    for offset in range(len(variants)):
        candidate = variants[(seed + offset) % len(variants)]
        if normalize_text(candidate) not in used_texts:
            return candidate
    return variants[seed % len(variants)]


def _build_price_discovery_reply(session_id: str) -> str:
    return _pick_non_repeated_variant(session_id, PRICE_DISCOVERY_REPLY_VARIANTS, "price_discovery")


def _build_price_callback_reply(session_id: str, user_message: str = "") -> str:
    address = _respectful_address(session_id, user_message) if user_message else ""
    address_text = f" {address}" if address else ""
    reply = _pick_non_repeated_variant(session_id, PRICE_DISCOVERY_REPLY_VARIANTS, "price_callback")
    if address_text and reply.startswith("বর্তমানে"):
        return f"বর্তমানে{address_text} আমাদের কিছু offer চলছে। বিস্তারিত জানতে চাইলে আপনার mobile number এবং কথা বলার suitable time share করে রাখুন, আমাদের প্রতিনিধি call করে package/offer details বুঝিয়ে বলবেন।"
    return reply


def _looks_like_offer_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in OFFER_REQUEST_PATTERNS)


def _looks_like_offer_total_price_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in OFFER_TOTAL_PRICE_PATTERNS):
        return True
    if "offer" in text or "discount" in text or "অফার" in text or "ডিসকাউন্ট" in text:
        if any(token in text for token in ["mot", "মোট", "total", "final", "koto", "কত", "price", "দাম"]):
            return True
    return False


def _build_price_reply_from_memory(memory_state: dict | None) -> str:
    if not memory_state:
        return ""

    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    details = PACKAGE_DETAILS.get(package_key)
    if not details:
        return ""

    sku_count = memory_state.get("sku_count")
    intro = f"আপনার প্রায় {sku_count}টা product অনুযায়ী *{details['label']}* প্যাকেজটা fit হতে পারে। " if sku_count else f"*{details['label']}* প্যাকেজটা আপনার case-এ fit হতে পারে। "
    return (
        f"{intro}"
        "বর্তমান offer details জানতে আপনার mobile number এবং কথা বলার suitable time share করলে আমাদের প্রতিনিধি call করে পরিষ্কারভাবে বুঝিয়ে বলবেন।"
    ).strip()


def _package_recommendation_reason(package_key: str, sku_count: int | None, memory_state: dict | None = None) -> str:
    try:
        count = int(sku_count or 0)
    except Exception:
        count = 0
    memory_state = memory_state or {}
    fit_summary = build_package_fit_summary(
        {
            **memory_state,
            "sku_count": count or memory_state.get("sku_count"),
        },
        package_key,
    )

    if package_key == "basic":
        return f"কারণ {fit_summary or 'Basic-এ 50টি product পর্যন্ত রাখা যায়।'}"
    if package_key == "standard":
        if count and count > 50:
            return f"কারণ {fit_summary or 'Basic-এর limit 50টি পর্যন্ত, আর আপনার product 50-এর বেশি হতে পারে।'}"
        return f"কারণ {fit_summary or 'এতে 400টি product পর্যন্ত রাখা যায়, তাই শুরু করার জন্য যথেষ্ট safe থাকে।'}"
    if package_key == "standard plus":
        return f"কারণ {fit_summary or 'Standard 400টি পর্যন্ত, আর 400-এর বেশি হলে Standard Plus safe option।'}"
    if package_key == "premium":
        return f"কারণ {fit_summary or 'product 1000-এর বেশি হলে unlimited সুবিধার জন্য Premium দরকার হয়।'}"
    return f"কারণ {fit_summary or 'product quantity অনুযায়ী এটিই safe option।'}"


def _build_package_recommendation_reply(
    session_id: str,
    sku_count: int,
    package_key: str,
    range_text: str = "",
) -> str:
    details = PACKAGE_DETAILS.get(package_key)
    if not details:
        return ""
    range_text = range_text or f"{sku_count}টা"
    memory_state = get_active_lead_memory(session_id, "sales") or {}
    reason = _package_recommendation_reason(package_key, sku_count, memory_state=memory_state)
    template = _pick_non_repeated_variant(
        session_id,
        PACKAGE_RECOMMENDATION_REPLY_VARIANTS,
        f"recommend_{package_key}_{sku_count}",
    )
    return template.format(
        range_text=range_text,
        label=details["label"],
        monthly=details["monthly"],
        yearly=details["yearly"],
        reason=reason,
    )


def _build_monthly_renew_reply(session_id: str, memory_state: dict | None) -> str:
    memory_state = memory_state or {}
    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    details = PACKAGE_DETAILS.get(package_key) or PACKAGE_DETAILS["basic"]
    template = _pick_non_repeated_variant(
        session_id,
        MONTHLY_RENEW_REPLY_VARIANTS,
        f"monthly_renew_{details['label']}",
    )
    return template.format(label=details["label"], monthly=details["monthly"])


def _build_one_time_yearly_reply(session_id: str, memory_state: dict | None) -> str:
    memory_state = memory_state or {}
    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    details = PACKAGE_DETAILS.get(package_key) or PACKAGE_DETAILS["basic"]
    offer_template = _pick_non_repeated_variant(
        session_id,
        SPECIAL_OFFER_REPLY_VARIANTS,
        f"yearly_offer_{details['label']}",
    )
    offer_line = offer_template.format(label=details["label"])
    template = _pick_non_repeated_variant(
        session_id,
        ONE_TIME_YEARLY_REPLY_VARIANTS,
        f"one_time_{details['label']}",
    )
    return template.format(label=details["label"], yearly=details["yearly"], offer_line=offer_line)


def _build_offer_reply_from_memory(session_id: str, memory_state: dict | None) -> str:
    if not memory_state:
        return ""

    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    details = PACKAGE_DETAILS.get(package_key)
    if not details:
        return ""

    return _build_price_callback_reply(session_id)


def _build_discounted_offer_total_reply(session_id: str, memory_state: dict | None) -> str:
    return _build_price_callback_reply(session_id)


def _message_has_explicit_product_count_context(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False

    explicit_product_markers = [
        "product", "products", "item", "items", "sku", "catalog",
        "পণ্য", "প্রোডাক্ট", "জিনিস", "item থাকবে", "product থাকবে",
        "koyta product", "koto product", "product count", "count product",
        "stock item", "category product",
    ]
    reject_markers = [
        "trx", "txid", "transaction", "tranx", "ref id", "reference id",
        "bkash", "nagad", "rocket", "merchant", "payment",
        "টাকা", "taka", "tk", "৳", "price", "offer", "discount",
        "call", "phone", "meeting", "office", "baje", "tay", "টায়", "টায়",
        "logo", "domain", "hosting", "ssl", "gateway", "invoice", "order id",
        "2tai", "duitai", "দুইটাই", "দুটাই", "both", "2টাই", "2টাই থাকবে",
    ]
    if any(marker in text for marker in reject_markers):
        return False
    return any(marker in text for marker in explicit_product_markers)


def _looks_like_option_choice_answer(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if _message_has_explicit_product_count_context(text):
        return False
    patterns = [
        r"\b(?:both|duitai|2tai|দুইটাই|দুটাই|2টাই)\b",
        r"\b(?:2|dui|দুই)\s*(?:tai|টাই|টা)\s*(?:thakbe|হবে|থাকবে|asbe|আসবে|lagbe|লাগবে)?\b",
    ]
    return any(re.search(pattern, text, re.IGNORECASE) for pattern in patterns)


def _recent_bot_asked_product_count(session_id: str) -> bool:
    if not session_id:
        return False
    history_records = get_sales_history_records(session_id, limit=6)
    for item in reversed(history_records):
        role = normalize_text(item.get("role") or "").lower()
        content = normalize_text(item.get("content") or "").lower()
        if role != "assistant" or not content:
            continue
        if any(
            marker in content
            for marker in [
                "কয়টা product", "কতটা product", "কত product", "product count",
                "approx product", "মোট product", "মোট কয়টা", "আনুমানিক কয়টা",
                "কতগুলো প্রোডাক্ট", "কতটি প্রোডাক্ট",
            ]
        ):
            return True
        break
    return False


def _should_use_numeric_message_for_package_flow(session_id: str, user_message: str) -> bool:
    if _looks_like_option_choice_answer(user_message):
        return False
    if _message_has_explicit_product_count_context(user_message):
        return True
    return _recent_bot_asked_product_count(session_id)


def _looks_like_package_or_plan_query(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    markers = [
        "package", "plan", "pricing", "price", "cost", "offer",
        "প্যাকেজ", "প্ল্যান", "দাম", "price koto", "offer", "monthly", "yearly",
        "konta valo", "কোনটা ভালো", "kon package", "কি package", "recommend",
    ]
    return any(marker in text for marker in markers)


def _extract_sku_hint_from_message(session_id: str, user_message: str) -> int | None:
    text = normalize_text(user_message)
    if not text:
        return None
    if not _should_use_numeric_message_for_package_flow(session_id, text):
        return None

    range_match = re.search(r"(\d{1,5})\s*(?:-|–|—|to|theke|থেকে)\s*(\d{1,5})", text, re.IGNORECASE)
    if range_match:
        try:
            return max(int(range_match.group(1)), int(range_match.group(2)))
        except Exception:
            return None

    count_match = re.search(r"(\d{1,5})\s*(?:টা|টি|product|products|পণ্য|sku)?", text, re.IGNORECASE)
    if count_match:
        try:
            value = int(count_match.group(1))
            if 1 <= value <= 50000:
                return value
        except Exception:
            return None
    return None


def _extract_sku_display_text(user_message: str, sku_count: int | None) -> str:
    text = normalize_text(user_message)
    if not text:
        return f"{sku_count}টা" if sku_count else ""
    range_match = re.search(r"(\d{1,5})\s*(?:-|–|—|to|theke|থেকে)\s*(\d{1,5})", text, re.IGNORECASE)
    if range_match:
        return f"{range_match.group(1)}-{range_match.group(2)}টা"
    return f"{sku_count}টা" if sku_count else ""


def _build_customer_selected_package_reply(session_id: str, user_message: str, memory_state: dict | None) -> str:
    memory_state = memory_state or {}
    selected_package = normalize_package_key(detect_explicit_package_selection(user_message))
    if not selected_package:
        return ""

    recommended_package = normalize_package_key(
        memory_state.get("recommended_package_snapshot")
        or recommend_package_for_context(
            memory_state,
            existing_package=memory_state.get("suggested_package") or "",
        )
    )
    selected_label = package_display_name(selected_package)
    recommended_label = package_display_name(recommended_package)
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""

    if recommended_package and is_lower_package(selected_package, recommended_package):
        limit_text = PACKAGE_DETAILS.get(selected_package, {}).get("limit", "")
        warning_line = ""
        if limit_text:
            warning_line = f"তবে আগে একটা কথা clear করে রাখি, *{selected_label}* package-এ *{limit_text} products* পর্যন্ত safe থাকবে। "
        return (
            f"জি{address_text} 🙂 আপনার current need অনুযায়ী আমরা আগে *{recommended_label}* suggest করেছিলাম, "
            f"কারণ ওই sideটা safer ছিল। {warning_line}"
            f"তবুও আপনি চাইলে *{selected_label}* package নিয়েই আমরা এগোতে পারি। "
            "আমি তাহলে এই package ধরেই next stepটা short করে বুঝিয়ে দিচ্ছি।"
        )

    return (
        f"জি{address_text} 🙂 তাহলে *{selected_label}* package ধরেই আমরা এগোতে পারি। "
        "আমি এখন এই package-এর next stepটা short করে বুঝিয়ে দিচ্ছি।"
    )


def _infer_package_from_sku_hint(sku_count: int | None) -> str:
    try:
        value = int(sku_count or 0)
    except Exception:
        return ""
    if value <= 0:
        return ""
    if value <= 50:
        return "basic"
    if value <= 400:
        return "standard"
    if value <= 1000:
        return "standard plus"
    return "premium"


def _looks_like_category_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    category_keywords = [
        "category", "ক্যাটাগরি", "subcategory", "sub category",
        "একটা website", "একটা ওয়েবসাইট", "একটা ওয়েবসাইট",
    ]
    return any(keyword in text for keyword in category_keywords)


def _looks_like_low_budget_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return any(keyword in text for keyword in [
        "budget 300", "300 টাকা", "৳300", "কম বাজেট", "budget kom", "low budget",
    ])


def _looks_like_ssl_or_payment_feature_question(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return any(keyword in text for keyword in [
        "ssl", "payment gateway", "online payment", "ssl commerce", "sslcommerz",
        "cash on delivery", "cod", "পেমেন্ট", "অনলাইন পেমেন্ট",
    ])


def _looks_like_live_client_showcase_request(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    primary_markers = [
        "live client",
        "লাইভ ক্লায়েন্ট",
        "লাইভ client",
        "real client",
        "real example",
        "real website",
        "reference site",
        "reference website",
        "client website",
        "client site",
        "client er website",
        "clienter website",
        "customer website",
        "customer er website",
        "existing client",
        "live site",
        "example website",
        "sample website",
        "রেফারেন্স site",
        "রেফারেন্স website",
        "রেফারেন্স সাইট",
        "উদাহরণ site",
        "উদাহরণ website",
        "real site",
    ]
    soft_markers = [
        "রেফারেন্স",
        "example",
        "sample",
        "site dekhan",
        "website dekhan",
        "সাইট দেখান",
        "ওয়েবসাইট দেখান",
        "ওয়েবসাইট দেখান",
        "কোন client",
        "কোনো client",
        "website link",
        "site link",
        "link den",
        "link দেন",
        "দেখবো",
        "dekhbo",
    ]
    if any(marker in text for marker in primary_markers):
        return True
    if (
        any(marker in text for marker in soft_markers)
        and any(marker in text for marker in ["site", "website", "সাইট", "ওয়েবসাইট", "ওয়েবসাইট"])
        and any(marker in text for marker in ["client", "customer", "ক্লায়েন্ট", "কাস্টমার", "live", "real", "reference"])
    ):
        return True
    return False


def _build_live_client_showcase_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""
    memory_state = get_active_lead_memory(session_id, "sales") or {}
    business_type = normalize_text(memory_state.get("business_type") or "").lower()
    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    history_records = get_sales_history_records(session_id, limit=20) if session_id else []
    excluded_urls: list[str] = []
    for history_item in history_records:
        if normalize_text(history_item.get("role") or "").lower() != "assistant":
            continue
        for found_url in re.findall(r"https?://[^\s)>\]]+", normalize_text(history_item.get("content") or "")):
            normalized_url = normalize_text(found_url).rstrip("/").lower()
            if normalized_url and normalized_url not in excluded_urls:
                excluded_urls.append(normalized_url)

    items = find_relevant_sales_content(
        content_type="live_client",
        business_type=business_type,
        package_key=package_key,
        exclude_urls=excluded_urls,
        limit=2,
    )
    if not items:
        items = get_live_client_showcase_items(max_items=6)
        if excluded_urls:
            items = [
                item
                for item in items
                if normalize_text(item.get("url") or "").rstrip("/").lower() not in excluded_urls
            ]
        if business_type:
            preferred_items = [
                item
                for item in items
                if business_type in normalize_text(item.get("business_type") or "").lower()
            ]
            items = preferred_items or items
        items = items[:2]
    if not items:
        urls = get_live_client_showcase_urls(max_urls=2)
        items = [{"title": "", "url": url} for url in urls]
    if not items:
        return (
            f"জি{address_text} 🙂 এখনই live client link হাতে নেই। "
            "তবে চাইলে আমি আপনার business type অনুযায়ী relevant demo/reference short করে share করতে পারি।"
        )

    intro = (
        f"জি{address_text} 🙂 reference হিসেবে আমাদের কিছু live client website share করছি:"
        if address
        else "জি 🙂 reference হিসেবে আমাদের কিছু live client website share করছি:"
    )
    formatted_items: list[str] = []
    for item in items[:2]:
        title = normalize_text(item.get("title") or "")
        url = normalize_text(item.get("url") or "")
        note = normalize_text(item.get("description") or "")
        if title:
            formatted_items.append(
                f"ক্লায়েন্টের business/site name হচ্ছে *{title}* \nওনার website link হচ্ছে {url}"
            )
        else:
            formatted_items.append(f"ওনার website link হচ্ছে {url}")
        if note:
            formatted_items.append(f"এই reference টা সাধারণত {note}")
    url_lines = "\n\n".join(formatted_items)
    outro = (
        "এগুলোর প্রত্যেকটাই তারা নিজেদের পছন্দ, brand style আর business need অনুযায়ী "
        "আমাদের কাছ থেকে *90% থেকে 95% পর্যন্ত customize* করে তৈরি করিয়েছেন। চাইলে আপনার business-এর জন্যও "
        "কোন styleটা সবচেয়ে ভালো fit হবে, সেটা আমি short করে suggest করে দিতে পারি।"
    )
    return f"{intro}\n{url_lines}\n{outro}"


def _last_bot_offered_demo(history: list | None) -> bool:
    if not history:
        return False
    for message in reversed(history[-6:]):
        if normalize_text(message.get("role") or "").lower() != "assistant":
            continue
        content = normalize_text(message.get("content") or "").lower()
        if any(token in content for token in ["demo", "ডেমো", "reference", "রেফারেন্স", "live site", "sample"]):
            if any(token in content for token in ["পাঠাতে", "share", "দেখা যাবে", "দেব", "দিতে পারি", "পাঠাবো"]):
                return True
    return False


def _looks_like_demo_affirmation(user_message: str) -> bool:
    text = normalize_text(user_message).lower().strip().rstrip(".।!?")
    return text in {
        "den", "দেন", "din", "দিন", "pathan", "পাঠান", "send", "share",
        "ji", "জি", "ha", "হ্যাঁ", "হ্যা", "yes", "ok", "okay", "দেখান", "dekhan",
    }


def _looks_like_demo_priority_request(user_message: str, history: list | None = None) -> bool:
    text = normalize_text(user_message).lower()
    if not text:
        return False
    if any(re.search(pattern, text, re.IGNORECASE) for pattern in DEMO_ONLY_PATTERNS):
        return True
    if any(token in text for token in ["any demo", "demo", "ডেমো", "sample site", "website sample", "live demo"]):
        return True
    return _looks_like_demo_affirmation(user_message) and _last_bot_offered_demo(history)


def _select_demo_group_for_message(session_id: str, user_message: str) -> tuple[str, list[str]]:
    memory_state = get_active_lead_memory(session_id, "sales") or {}
    joined = " ".join(
        [
            normalize_text(user_message).lower(),
            normalize_text(memory_state.get("business_type") or "").lower(),
            normalize_text(memory_state.get("business_vertical") or "").lower(),
        ]
    )
    group_keywords = [
        (0, ["fashion", "cloth", "clothing", "dress", "baby", "kids", "leather", "lifestyle", "পোশাক", "কাপড়", "কাপড়", "বেবি"]),
        (1, ["grocery", "food", "spice", "oil", "agro", "pet", "খাবার", "গ্রোসারি", "মসলা", "তেল", "কৃষি"]),
        (2, ["beauty", "cosmetic", "wellness", "skin", "বিউটি", "কসমেটিক", "স্কিন"]),
        (3, ["gadget", "electronics", "mobile", "general", "গ্যাজেট", "ইলেকট্রনিক", "মোবাইল"]),
    ]
    for index, keywords in group_keywords:
        if any(keyword in joined for keyword in keywords):
            return DEMO_WEBSITE_GROUPS[index]
    return DEMO_WEBSITE_GROUPS[3]


def _build_demo_priority_reply(session_id: str, user_message: str) -> str:
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""

    if _looks_like_live_client_showcase_request(user_message):
        live_reply = _build_live_client_showcase_reply(session_id, user_message)
        if "এখনই live client link হাতে নেই" not in live_reply:
            return live_reply

    title, urls = _select_demo_group_for_message(session_id, user_message)
    selected_urls = urls[:3]
    url_block = "\n".join(f"- {url}" for url in selected_urls)
    return (
        f"অবশ্যই{address_text} 🙂 আগে demo/reference দেখে নিন:\n"
        f"{url_block}\n\n"
        f"আরও theme/demo একসাথে দেখতে চাইলে: {EBITANS_THEMES_AND_DEMOS_URL}\n"
        f"এইগুলোর মধ্যে কোন styleটা আপনার business-এর vibe-এর কাছাকাছি লাগছে?"
    )


def _build_specific_package_fallback_reply(user_message: str, session_id: str = "") -> str:
    text = normalize_text(user_message).lower()
    package_map = [
        ("standard plus", ["standard plus", "standard+", "স্ট্যান্ডার্ড প্লাস"]),
        ("standard", ["standard plan", "standard package", "স্ট্যান্ডার্ড প্যাকেজ", "স্ট্যান্ডার্ড প্ল্যান", " standard "]),
        ("basic", ["basic plan", "basic package", "বেসিক প্যাকেজ", "বেসিক প্ল্যান"]),
        ("premium", ["premium plan", "premium package", "প্রিমিয়াম প্যাকেজ", "প্রিমিয়াম প্ল্যান", "প্রিমিয়াম প্যাকেজ"]),
    ]

    selected_key = ""
    for package_key, variants in package_map:
        if any(variant in text for variant in variants):
            selected_key = package_key
            break

    details = PACKAGE_DETAILS.get(selected_key)
    if not details:
        return ""

    return (
        f"জি 🙂 *{details['label']}* প্যাকেজে product limit *{details['limit']}*। "
        "বর্তমান offer details জানতে আপনার mobile number এবং suitable time share করলে আমাদের representative call করে বুঝিয়ে বলবেন।"
    )


def _build_sales_emergency_fallback_reply(session_id: str, user_message: str, memory_state: dict | None) -> str:
    memory_state = memory_state or {}
    text = normalize_text(user_message)
    lowered = text.lower()
    address = _respectful_address(session_id, user_message)
    address_text = f" {address}" if address else ""

    sku_count = memory_state.get("sku_count") or _extract_sku_hint_from_message(session_id, text)
    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    if not package_key and sku_count:
        package_key = _infer_package_from_sku_hint(sku_count)
    details = PACKAGE_DETAILS.get(package_key)

    specific_package_reply = _build_specific_package_fallback_reply(user_message, session_id=session_id)
    if specific_package_reply:
        return specific_package_reply

    if _looks_like_live_client_showcase_request(user_message):
        return _build_live_client_showcase_reply(session_id, user_message)

    if _looks_like_monthly_renew_question(user_message):
        return _build_monthly_renew_reply(session_id, {
            **memory_state,
            "suggested_package": package_key or memory_state.get("suggested_package"),
        })

    if _looks_like_one_time_or_yearly_question(user_message):
        return _build_one_time_yearly_reply(session_id, {
            **memory_state,
            "suggested_package": package_key or memory_state.get("suggested_package"),
        })

    if _looks_like_offer_total_price_question(user_message):
        return _build_price_callback_reply(session_id, user_message)

    if _looks_like_offer_request(user_message) and details:
        return _build_price_callback_reply(session_id, user_message)

    if _looks_like_price_question(user_message) and details:
        return _build_price_callback_reply(session_id, user_message)

    if _looks_like_category_question(user_message):
        return (
            f"অবশ্যই{address_text} 🙂 এক website-এই অনেকগুলো category আর subcategory রাখা যাবে। "
            "তাই আলাদা আলাদা ধরনের product সুন্দরভাবে সাজিয়ে sale করা যাবে।"
        )

    if _looks_like_low_budget_message(user_message):
        return _build_price_callback_reply(session_id, user_message)

    if _looks_like_ssl_or_payment_feature_question(user_message):
        return (
            f"জি{address_text} 🙂 online payment gateway add করা যাবে, আর চাইলে *COD*-ও রাখা যাবে। "
            "আপনি কি COD-এর সাথে online payment দুটোই রাখতে চাচ্ছেন?"
        )

    if sku_count and details:
        return _build_package_recommendation_reply(session_id, int(sku_count), package_key)

    if _looks_like_website_intent_message(user_message):
        return _build_website_intent_reply(session_id, user_message)

    return f"জি{address_text} 🙂 বলুন, আমি কীভাবে help করতে পারি?"


def _build_support_emergency_fallback_reply(user_message: str) -> str:
    text = normalize_text(user_message).lower()

    if any(item in text for item in ["login", "password", "otp", "লগইন", "পাসওয়ার্ড"]):
        return "লগইন issue হলে exact error টা বলুন। চাইলে আমি step by step check করার দিকটাও বলে দিচ্ছি।"

    if any(item in text for item in ["domain", "dns", "ssl", "ডোমেইন"]):
        return "ডোমেইন বা SSL issue হলে nameserver/DNS setting আর propagation side আগে check করতে হবে। চাইলে exact domain problem টা লিখে বলুন।"

    if any(item in text for item in ["payment", "courier", "order", "পেমেন্ট", "কুরিয়ার", "অর্ডার"]):
        return "এই issue টা আমি note করেছি। exact কোথায় problem হচ্ছে, সেটা 1 line-এ বললে আমি বেশি accurate ভাবে guide করতে পারব।"

    return "ধন্যবাদ। আপনার সমস্যাটা note করেছি। একটু specific করে বললে আমি আরও accurate ভাবে সাহায্য করতে পারব।"


def _media_placeholder_text(media_type: str) -> str:
    normalized = normalize_text(media_type).lower()
    if normalized == "audio":
        return "[Voice message]"
    if normalized == "image":
        return "[Image message]"
    if normalized == "video":
        return "[Video message]"
    if normalized == "document":
        return "[Document message]"
    return "[Media message]"


def _build_unclear_voice_reply(session_id: str, bot_type: str) -> str:
    """Voice unusable — ask to resend clearer audio or type the question (no guess)."""
    address = _respectful_address(session_id, "")
    address_text = f" {address}" if address else ""
    if bot_type == "support":
        return (
            f"জি{address_text} 🙂 এই voice থেকে আপনার সমস্যাটা পুরোপুরি clear বুঝতে পারিনি। "
            "দয়া করে একটু পরিষ্কার করে আরেকবার voice দিন, "
            "অথবা same কথাটা ১–২ লাইনে text এ লিখে পাঠান—তাহলে আমি ঠিকভাবে help করতে পারব।"
        )
    return (
        f"জি{address_text} 🙂 এই voice থেকে আপনার প্রশ্নটা পুরোপুরি clear বুঝতে পারিনি। "
        "দয়া করে একটু পরিষ্কার করে আরেকবার voice দিন, "
        "অথবা যেটা জানতে চাচ্ছেন সেটা ১–২ লাইনে text এ লিখে পাঠান—তাহলে আমি ঠিকভাবে answer করতে পারব।"
    )


def _build_media_ack_reply(session_id: str, bot_type: str, media_type: str) -> str:
    address = _respectful_address(session_id, "")
    address_text = f" {address}" if address else ""
    normalized = normalize_text(media_type).lower()

    if normalized == "audio":
        return _build_unclear_voice_reply(session_id, bot_type)

    return (
        f"জি{address_text} 🙂 আপনার {normalized or 'media'} message টা পেয়েছি। "
        "এটার সাথে যদি 1টা short text লিখে দেন, তাহলে আমি বেশি accurate ভাবে reply করতে পারব।"
    )


def _parse_confidence(value) -> float | None:
    try:
        if value in ("", None):
            return None
        return float(value)
    except Exception:
        return None


def _guess_audio_file_suffix(media_public_url: str, media_mimetype: str) -> str:
    url = normalize_text(media_public_url).lower()
    mimetype = normalize_text(media_mimetype).lower()

    if ".ogg" in url or "ogg" in mimetype or "opus" in mimetype:
        return ".ogg"
    if ".mp3" in url or "mpeg" in mimetype or "mp3" in mimetype:
        return ".mp3"
    if ".wav" in url or "wav" in mimetype or "wave" in mimetype:
        return ".wav"
    if ".m4a" in url or "mp4" in mimetype or "m4a" in mimetype:
        return ".m4a"
    return ".ogg"


def transcribe_audio_from_public_url(message_id: str, media_public_url: str, media_mimetype: str = "") -> str:
    media_public_url = normalize_text(media_public_url)
    if not media_public_url:
        raise ValueError("media public URL is required for transcription")

    suffix = _guess_audio_file_suffix(media_public_url, media_mimetype)
    response = requests.get(media_public_url, timeout=VOICE_DOWNLOAD_TIMEOUT_SECONDS)
    response.raise_for_status()

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as temp_file:
        temp_file.write(response.content)
        temp_file.flush()

        with open(temp_file.name, "rb") as audio_file:
            transcription = client.audio.transcriptions.create(
                model=OPENAI_STT_MODEL,
                file=audio_file,
            )

    text = normalize_text(getattr(transcription, "text", "") or "")
    print("=== VOICE TRANSCRIPTION RESULT START ===")
    print({
        "messageId": message_id,
        "media.publicUrl": media_public_url,
        "transcript": text,
    })
    print("=== VOICE TRANSCRIPTION RESULT END ===")
    return text


def _voice_transcript_word_count(transcript: str) -> int:
    text = normalize_text(transcript)
    if not text:
        return 0
    cleaned = re.sub(r"[\W_]+", " ", text).strip()
    return len([part for part in cleaned.split() if part.strip()])


def _classify_voice_transcript_quality(transcript: str, confidence=None) -> str:
    """
    Return 'unclear' | 'partial' | 'clear' for STT text.
    - unclear: do not guess; ask to resend voice or type.
    - partial: echo best guess and ask yes/no style confirmation.
    - clear: treat as normal user text.
    """
    actionable_intent = bool(_classify_pause_or_callback_request(transcript))
    return classify_voice_transcript_quality(
        transcript,
        confidence,
        actionable_intent=actionable_intent,
    )


def _snippet_for_voice_confirm(transcript: str, max_chars: int = 160) -> str:
    t = normalize_text(transcript).strip().rstrip(" .!?")
    if not t:
        return ""
    if len(t) <= max_chars:
        return t
    return t[: max_chars - 1].rstrip() + "…"


def _build_partial_voice_confirm_reply(session_id: str, bot_type: str, transcript: str) -> str:
    address = _respectful_address(session_id, transcript)
    address_text = f" {address}" if address else ""
    snippet = _snippet_for_voice_confirm(transcript)
    if not snippet:
        return _build_unclear_voice_reply(session_id, bot_type)

    if bot_type == "support":
        return (
            f"জি{address_text} 🙂 আমি কি ঠিক বুঝেছি—আপনি *{snippet}* "
            "এই নিয়ে সমস্যাটা বুঝাতে চাচ্ছিলেন?\n"
            "ঠিক হলে “হ্যাঁ” বা “yes” লিখে দিন। "
            "না হলে আরেকবার পরিষ্কার voice দিন, অথবা একটু বিস্তারিত text এ লিখে পাঠান।"
        )
    return (
        f"জি{address_text} 🙂 আমি কি ঠিক বুঝেছি—আপনি কি *{snippet}* "
        "এই বিষয়ে জানতে চাচ্ছিলেন?\n"
        "ঠিক হলে “হ্যাঁ” বা “yes” লিখে দিন, আমি সেই অনুযায়ী বলছি। "
        "না হলে আরেকবার voice দিন, অথবা ছোট করে text এ লিখে পাঠান।"
    )


def _inject_known_fact_direction(bot_reply: str, memory_state: dict | None, user_message: str = ""):
    if not bot_reply or not memory_state:
        return bot_reply

    if memory_state.get("business_type") and memory_state.get("sku_count"):
        package_name = str(memory_state.get("suggested_package") or "").title()
        package_label = normalize_text(package_name).lower()
        reply_text = normalize_text(bot_reply).lower()
        if (
            not memory_state.get("pricing_sent")
            and not memory_state.get("demo_sent")
            and memory_state.get("suggested_package")
            and "package" not in bot_reply.lower()
            and "প্যাকেজ" not in bot_reply
            and (not package_label or package_label not in reply_text)
        ):
            user_text = normalize_text(user_message).lower()
            generic_reply = (
                len(reply_text) < 55
                or _matches_any_pattern(reply_text, GENERIC_PROBING_QUESTION_PATTERNS)
                or _matches_any_pattern(reply_text, BUSINESS_TYPE_ASK_PATTERNS)
                or _matches_any_pattern(reply_text, SKU_ASK_PATTERNS)
            )
            package_topic = any(
                marker in user_text
                for marker in [
                    "package", "প্যাকেজ", "plan", "প্ল্যান", "price", "প্রাইস", "দাম",
                    "product", "প্রোডাক্ট", "পণ্য", "koto", "কত",
                ]
            )
            feature_topic = (
                _looks_like_ssl_or_payment_feature_question(user_message)
                or _looks_like_category_question(user_message)
                or _looks_like_delivery_timeline_question(user_message)
                or _looks_like_live_client_showcase_request(user_message)
            )
            if feature_topic and not generic_reply:
                return bot_reply
            if not package_topic and not generic_reply:
                return bot_reply

            return (
                f"{bot_reply.rstrip()} "
                f"আপনার যেহেতু {memory_state['business_type']} business আর প্রায় {memory_state['sku_count']}টা product আছে, "
                f"আমার মনে হচ্ছে {package_name} package টা আপনার জন্য ভালো fit হবে।"
            ).strip()

    return bot_reply


def _enforce_known_sales_direction(bot_reply: str, memory_state: dict | None):
    if not bot_reply or not memory_state:
        return bot_reply

    package_key = normalize_text(memory_state.get("suggested_package") or "").lower()
    sku_count = memory_state.get("sku_count")
    details = PACKAGE_DETAILS.get(package_key)
    normalized_reply = normalize_text(bot_reply).lower()

    if sku_count and any(re.search(pattern, normalized_reply, re.IGNORECASE) for pattern in SKU_ASK_PATTERNS):
        if details:
            return (
                f"আপনার প্রায় {sku_count}টা product অনুযায়ী *{details['label']}* প্যাকেজটাই বেশি fit হবে। "
                "বর্তমান offer details জানতে চাইলে আপনার mobile number ও suitable time share করতে পারেন।"
            )
        return (
            f"আপনার product count আমি note করেছি, প্রায় {sku_count}টা। "
            "চাইলে আমি এখন এর ভিত্তিতে কোন প্যাকেজটা বেশি fit হবে সেটা short করে বলি।"
        )

    if details and (
        any(re.search(pattern, normalized_reply, re.IGNORECASE) for pattern in PACKAGE_CHOICE_PATTERNS)
        or any(re.search(pattern, normalized_reply, re.IGNORECASE) for pattern in STAFF_TEAM_PATTERNS)
    ):
        return (
            f"আপনার প্রায় {sku_count}টা product অনুযায়ী *{details['label']}* প্যাকেজ দিয়েই শুরু করাই বেশি ভালো হবে। "
            f"এতে আপনি প্রয়োজনীয় setup নিয়ে শুরু করতে পারবেন। "
            f"চাইলে আমি এখন main *ফিচার* short করে বলি।"
        )

    return bot_reply


def _strip_price_pitch_when_not_needed(bot_reply: str, user_message: str, memory_state: dict | None):
    if not bot_reply or not memory_state or not memory_state.get("pricing_sent"):
        return bot_reply

    if _looks_like_price_question(user_message) or _looks_like_offer_request(user_message):
        return bot_reply

    text = normalize_text(bot_reply)
    pricey_markers = [
        "মাসিক", "বার্ষিক", "price", "দাম", "special offer", "offer", "discount", "প্যাকেজটাই বেশি ভালো হবে",
    ]
    if not any(marker.lower() in text.lower() for marker in pricey_markers):
        return bot_reply

    sentences = re.split(r"(?<=[।!?])\s+", text)
    kept = []
    for sentence in sentences:
        lowered = sentence.lower()
        if any(marker.lower() in lowered for marker in ["মাসিক", "বার্ষিক", "price", "দাম", "special offer", "offer", "discount"]):
            continue
        if "প্যাকেজটাই বেশি ভালো হবে" in sentence and memory_state.get("pricing_sent"):
            continue
        if sentence.strip():
            kept.append(sentence.strip())

    cleaned = " ".join(kept).strip()
    return cleaned or bot_reply


def _strip_sale_vs_display_question(bot_reply: str):
    if not bot_reply:
        return bot_reply

    text = normalize_text(bot_reply)
    sentences = re.split(r"(?<=[।!?])\s+", text)
    filtered: list[str] = []

    for sentence in sentences:
        current = sentence.strip()
        if not current:
            continue
        lowered = current.lower()
        asks_display_vs_sale = (
            ("display" in lowered and ("sale" in lowered or "বিক্রি" in current))
            or ("ডিসপ্লে" in current and "বিক্রি" in current)
        )
        if asks_display_vs_sale:
            continue
        filtered.append(current)

    cleaned = " ".join(filtered).strip()
    if cleaned:
        return cleaned

    return "অবশ্যই 🙂 অনলাইনে বিক্রির জন্যই ওয়েবসাইট সেটআপ হবে। আপনি এখন আনুমানিক কতটা product দিয়ে শুরু করতে চাচ্ছেন?"


def _build_memory_based_fallback_reply(memory_state: dict | None):
    if not memory_state:
        return ""

    parts = []
    if memory_state.get("pricing_sent"):
        parts.append("বর্তমানে আমাদের কিছু offer চলছে; বিস্তারিত জানতে representative call-এ clear করে বলা হবে।")

    if memory_state.get("business_type") and memory_state.get("sku_count"):
        if memory_state.get("suggested_package"):
            package_name = str(memory_state["suggested_package"]).title()
            parts.append(
                f"আপনার যেহেতু {memory_state['business_type']} business আর প্রায় {memory_state['sku_count']}টা product আছে, "
                f"আমার মনে হচ্ছে {package_name} package টা আপনার জন্য ভালো fit হবে।"
            )
        else:
            parts.append(
                f"আপনার {memory_state['business_type']} business আর product quantity অনুযায়ী আমি আপনার জন্য suitable package short করে বুঝিয়ে দিতে পারি।"
            )
    elif memory_state.get("business_type"):
        parts.append(
            f"আপনার {memory_state['business_type']} business অনুযায়ী package suggest করা যাবে।"
        )

    return " ".join(parts).strip()


def _looks_like_confusion_message(user_message: str) -> bool:
    text = normalize_text(user_message).lower()
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in CONFUSION_PATTERNS)


def _build_confusion_recovery_reply(memory_state: dict | None, last_bot_reply: str = "") -> str:
    previous = normalize_text(last_bot_reply).lower()
    if any(marker in previous for marker in ["setup", "সেটআপ", "package", "প্যাকেজ", "plan", "প্ল্যান", "business online", "business offline"]):
        return (
            "সহজ করে বলি: আপনার business-এর ধরন আর product/service বুঝে আমরা কোন ধরনের eCommerce website setup বেশি practical হবে সেটা ঠিক করি। "
            "Website-এ product/service দেখানো, order বা inquiry নেওয়া, customer info manage করা এবং দরকার হলে payment/courier flow রাখা যায়। "
            "আপনি product sell করতে চান, নাকি service/inquiry নেওয়ার website চান?"
        )

    if any(marker in previous for marker in ["dbid", "trade license", "certificate", "সার্টিফিকেট", "লাইসেন্স"]):
        return (
            "সহজ করে বলি: এগুলো eBitans-এর সরকারি business registration/verification documents। "
            "এগুলো দিয়ে শুধু প্রতিষ্ঠানটি registered কি না যাচাই করা যায়। "
            "আপনি eBitans-এর service কীভাবে কাজ করে সেটা জানতে চাচ্ছেন?"
        )

    if any(marker in previous for marker in ["ecommerce website", "e-commerce website", "product ও category", "order tracking"]):
        return (
            "সহজ করে বলি: eBitans আপনার business-এর জন্য একটি online shop website তৈরি ও manage করার ব্যবস্থা দেয়। "
            "সেখান থেকে product, order, customer, payment এবং courier এক জায়গায় পরিচালনা করা যায়। "
            "আপনি চাইলে আমি next message-এ order flowটা সহজ করে বুঝিয়ে দিতে পারি।"
        )

    if any(marker in previous for marker in ["payment", "পেমেন্ট", "bkash", "nagad"]):
        return (
            "সহজ করে বলি: package ঠিক হওয়ার পর payment process শুরু হবে; তার আগে কোনো payment করতে হবে না। "
            "কোন অংশটি পরিষ্কার হয়নি?"
        )

    if memory_state and memory_state.get("sku_count") and memory_state.get("suggested_package"):
        package_name = str(memory_state["suggested_package"]).title()
        return (
            f"সরি ভাইজান, আমি আগের message-এ clear করে বলতে পারিনি। "
            f"আপনার প্রায় {memory_state['sku_count']}টা product হলে {package_name} package টা বেশি fit হবে। "
            f"এটা product limit আর business scale অনুযায়ী suggest করা হয়, যাতে পরে product add করতে গিয়ে আটকে না যান।"
        )

    if memory_state and memory_state.get("suggested_package"):
        package_name = str(memory_state["suggested_package"]).title()
        return (
            f"সরি ভাইজান, আমি clear করে বলতে পারিনি। "
            f"আমার suggestion হচ্ছে {package_name} package। "
            f"এটা আপনার current need অনুযায়ী website setup, product manage আর order flow চালানোর জন্য practical option।"
        )

    return (
        "সহজ করে বলি: eBitans দিয়ে আপনার business-এর জন্য নিজের eCommerce website setup করা যায়। "
        "সেখানে product/service দেখানো, order বা inquiry নেওয়া, customer info manage করা এবং দরকার হলে payment/courier flow রাখা যায়। "
        "আপনি product sell করতে চান, নাকি service/inquiry নেওয়ার website চান?"
    )


def _parse_db_datetime(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace(" ", "T")).replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _looks_like_greeting_reply(text: str) -> bool:
    lowered = normalize_text(text or "").lower()
    if not lowered:
        return False

    starters = (
        "হ্যালো",
        "hello",
        "hi",
        "জ্বি",
        "ওয়ালাইকুম",
        "ওয়ালাইকুম",
        "নমস্কার",
    )
    if lowered.startswith(starters):
        return True

    greeting_markers = [
        "কেমন আছেন",
        "কী জানতে চাচ্ছেন",
        "কি জানতে চাচ্ছেন",
        "কীভাবে হেল্প করতে পারি",
        "বলুন, কী জানতে চাচ্ছেন",
    ]
    return any(marker in lowered for marker in greeting_markers)


def _should_suppress_duplicate_auto_reply(session_id: str, bot_type: str, reply_text: str, window_seconds: int = 120):
    latest = get_latest_outbound_message(session_id=session_id, bot_type=bot_type)
    if not latest:
        return None

    latest_text = normalize_text(latest.get("message_text") or "")
    current_text = normalize_text(reply_text or "")
    if not latest_text:
        return None

    if (latest.get("status") or "").lower() not in {"queued", "processing", "sent"}:
        return None

    created_at = _parse_db_datetime(latest.get("created_at")) or _parse_db_datetime(latest.get("sent_at"))
    if not created_at:
        return None

    age_seconds = (datetime.now(timezone.utc) - created_at).total_seconds()
    if age_seconds > window_seconds:
        return None

    if latest_text == current_text:
        return latest

    # Soft dedupe for repeated greeting/opening variants fired back-to-back.
    if _looks_like_greeting_reply(latest_text) and _looks_like_greeting_reply(current_text):
        return latest

    return None


def guard_reply_against_known_memory(
    bot_reply: str,
    memory_state: dict | None,
    user_message: str = "",
    session_id: str = "",
    bot_type: str = "sales",
):
    guarded = _strip_known_fact_questions(bot_reply, memory_state)
    guarded = _inject_known_fact_direction(guarded, memory_state, user_message=user_message)
    guarded = _enforce_known_sales_direction(guarded, memory_state)
    guarded = _strip_price_pitch_when_not_needed(guarded, user_message, memory_state)
    guarded = _strip_sale_vs_display_question(guarded)
    guarded = _guard_repeated_or_unrelated_questions(
        guarded,
        memory_state,
        user_message,
        session_id=session_id,
        bot_type=bot_type,
    )
    if len(normalize_text(guarded)) < 20:
        fallback_reply = _build_memory_based_fallback_reply(memory_state)
        if fallback_reply:
            guarded = fallback_reply
    return guarded.strip()


def build_messages(
    system_prompt: str,
    knowledge_block: str,
    history: list,
    user_message: str,
    memory_context: str = "",
):
    def _sanitize_for_utf8(value: str) -> str:
        text = normalize_text(value)
        # Drop invalid Unicode surrogates so JSON UTF-8 encoding never crashes.
        return text.encode("utf-8", errors="ignore").decode("utf-8")

    def _build_recent_dialogue_analysis_block(items: list, current_user_message: str) -> str:
        recent_user_messages: list[str] = []
        recent_bot_messages: list[str] = []
        for item in reversed(items or []):
            if not isinstance(item, dict):
                continue
            role = normalize_text(item.get("role") or "").lower()
            content = normalize_text(item.get("content") or "").strip()
            if not content:
                continue
            if role == "agent":
                role = "assistant"
            if role == "user" and len(recent_user_messages) < 2:
                recent_user_messages.append(content[:500])
            elif role == "assistant" and len(recent_bot_messages) < 2:
                recent_bot_messages.append(content[:500])
            if len(recent_user_messages) >= 2 and len(recent_bot_messages) >= 2:
                break

        recent_user_messages = list(reversed(recent_user_messages))
        recent_bot_messages = list(reversed(recent_bot_messages))
        current_text = normalize_text(current_user_message).strip()[:500]

        if not current_text and not recent_user_messages and not recent_bot_messages:
            return ""

        lines = [
            "RECENT DIALOGUE ANALYSIS (internal - do not reveal this block):",
            "- Before writing the reply, you MUST read and reason over the current customer message plus the last 2 customer messages and the last 2 assistant messages below.",
            "- Take extra thinking time if needed. Speed is NOT the priority; accurate context understanding is the priority.",
            "- Do not rush into a reply. First identify: (1) what exact question the customer asked, (2) what topic was already being discussed, (3) what the next best reply should be to move the conversation forward.",
            "- First understand what topic the customer is actually talking about now.",
            "- Continue from that exact context. Do not jump to a different topic, package, price, SMS, offer, or CTA unless the current context naturally requires it.",
            "- If a short reply like 'yes', 'ok', '2tai', 'hoy', 'na', 'thakbe' appears, interpret it based on the immediately previous question instead of guessing a new meaning.",
            "- If the current customer message conflicts with older context, prioritize the current message and the most recent exchange.",
            f"- Current customer message: {current_text or '[empty]'}",
        ]

        if recent_user_messages:
            lines.append("- Last 2 customer messages:")
            for idx, msg in enumerate(recent_user_messages, start=1):
                lines.append(f"  {idx}. {msg}")

        if recent_bot_messages:
            lines.append("- Last 2 assistant messages:")
            for idx, msg in enumerate(recent_bot_messages, start=1):
                lines.append(f"  {idx}. {msg}")

        lines.append("- Only after this recent-context analysis should you generate the new reply.")
        lines.append("- If you are not confident yet, ask one precise clarification question instead of giving a weak or generic answer.")
        return "\n".join(lines)

    system_content = _sanitize_for_utf8(f"{system_prompt}\n\nKnowledge Base:\n{knowledge_block}")
    if memory_context:
        system_content += _sanitize_for_utf8(f"\n\nConversation Memory:\n{memory_context}")
    recent_dialogue_block = _build_recent_dialogue_analysis_block(history, user_message)
    if recent_dialogue_block:
        system_content += _sanitize_for_utf8(f"\n\n{recent_dialogue_block}")

    messages = [
        {
            "role": "system",
            "content": system_content
        }
    ]
    for item in history:
        if not isinstance(item, dict):
            continue
        role = normalize_text(item.get("role") or "").lower()
        content = _sanitize_for_utf8(item.get("content") or "")
        if not content:
            continue
        if role == "agent":
            role = "assistant"
        if role not in {"assistant", "system", "developer", "user"}:
            role = "assistant"
        messages.append({
            "role": role,
            "content": content,
        })
    messages.append({
        "role": "user",
        "content": _sanitize_for_utf8(user_message)
    })
    return messages


def generate_llm_reply(
    system_prompt: str,
    knowledge_block: str,
    history: list,
    user_message: str,
    memory_context: str = "",
) -> str:
    messages = build_messages(
        system_prompt,
        knowledge_block,
        history,
        user_message,
        memory_context=memory_context,
    )

    try:
        request_kwargs = {
            "model": OPENAI_MODEL,
            "input": messages,
        }
        if OPENAI_REASONING_EFFORT in {"low", "medium", "high"}:
            request_kwargs["reasoning"] = {"effort": OPENAI_REASONING_EFFORT}
        response = client.responses.create(**request_kwargs)
        return response.output_text.strip()
    except Exception as e:
        print("=== OPENAI ERROR START ===")
        print(str(e))
        traceback.print_exc()
        print("=== OPENAI ERROR END ===")
        raise


def generate_followup_message(lead: dict) -> str:
    if not lead:
        return "Apni ki ekhono details jante chan? 🙂"

    bot_type = lead.get("bot_type", "sales")
    last_user_message = (lead.get("last_user_message") or "").lower()

    if bot_type == "sales":
        if "price" in last_user_message or "কত" in last_user_message or "দাম" in last_user_message:
            return "Apni chaile ami apnar business type onujayi best plan suggest korte pari 🙂"
        return "Apni ki ekhono nijer business er jonno website korte interested? Chaile ami demo niye help korte pari 🙂"

    return "Apnar issue ta niye ami aro help korte pari 🙂 Chaile problem ta ektu detail e bolun."


register_admin_routes(app, generate_followup_message)


def process_sales_message(
    session_id: str,
    user_message: str,
    consolidate_extra_auto_replies: bool = False,
):
    interaction_type = detect_interaction_type(user_message, bot_type="sales")
    promised_payment_at = detect_promised_payment_at(user_message)
    pause_context = _classify_pause_or_callback_request(user_message)
    history = get_sales_history(session_id)
    history_records = get_sales_history_records(session_id, limit=20)
    current_lead = get_lead_by_session(session_id) or {}
    sales_persona = get_or_assign_sales_agent_persona(session_id)
    persona_ctx = build_sales_agent_persona_context(sales_persona)
    knowledge_block = build_sales_knowledge_block()
    sales_content_context = build_sales_content_context_block()
    if sales_content_context:
        knowledge_block = f"{knowledge_block}\n\n{sales_content_context}"
    trust_context = build_trust_context_block()
    if trust_context:
        knowledge_block = f"{knowledge_block}\n\n{trust_context}"
    memory_context = build_memory_context_block(session_id, "sales")
    memory_context = (
        f"{persona_ctx}\n\n{memory_context}" if memory_context.strip() else persona_ctx
    ).strip()

    # Calculate session gap for multi-session continuity (#49)
    _gap_hours = 0.0
    if history_records and len(history_records) >= 2:
        try:
            last_ts = _parse_db_datetime(history_records[-1].get("created_at"))
            prev_ts = _parse_db_datetime(history_records[-2].get("created_at"))
            if last_ts and prev_ts:
                _gap_hours = max(0.0, (last_ts - prev_ts).total_seconds() / 3600)
        except Exception:
            pass

    pipeline_hint = build_sales_pipeline_hint_block(
        session_id,
        user_message=user_message,
        history=history,
        gap_hours=_gap_hours,
    )
    if pipeline_hint:
        memory_context = (
            f"{memory_context}\n\n{pipeline_hint}" if memory_context.strip() else pipeline_hint
        )
    question_contract = build_question_answer_contract(user_message)
    if question_contract:
        memory_context = (
            f"{memory_context}\n\n{question_contract}"
            if memory_context.strip()
            else question_contract
        )
    active_memory = get_active_lead_memory(session_id, "sales") or {}
    _stage_now = normalize_text(active_memory.get("sales_stage") or "")
    _lead_status_now = normalize_text(current_lead.get("status") or "")
    _is_converted_customer = _stage_now == "converted" or _lead_status_now == "converted"
    _paid_client_intent = _classify_paid_client_intent(user_message) if _is_converted_customer else ""
    feedback_context = build_reply_feedback_context_block(
        "sales",
        session_id=session_id,
        user_message=user_message,
        memory=active_memory,
    )
    if feedback_context:
        knowledge_block = f"{knowledge_block}\n\nOperator Feedback Guidance:\n{feedback_context}"
    # Pattern blacklist — disliked reply patterns actively avoided (#13)
    blacklist_hint = build_pattern_blacklist_hint("sales", min_count=1)
    if blacklist_hint:
        knowledge_block = f"{knowledge_block}\n\n{blacklist_hint}"
    targeted_proof_context = build_targeted_sales_proof_block(
        user_message,
        memory=active_memory,
        limit=3,
        session_id=session_id,
    )
    if targeted_proof_context:
        knowledge_block = f"{knowledge_block}\n\n{targeted_proof_context}"
    prompt_variant = get_sales_prompt_variant()
    sales_prompt = get_sales_prompt(prompt_variant)
    extra_auto_replies: list[str] = []
    ultra_short_reply, ultra_short_source = _resolve_ultra_short_reply(
        session_id,
        user_message,
        history,
        active_memory,
    )

    # #5 Deterministic payment bypass — skip LLM when customer is ready to pay
    _payment_intent = active_memory.get("payment_intent")
    _clear_purchase_commitment_now = _looks_like_clear_purchase_commitment(user_message)
    _overview_request_now = _looks_like_about_ebitans_question(user_message)
    _payment_topic_denial_now = looks_like_payment_topic_denial(user_message)
    if _payment_topic_denial_now:
        bot_reply = build_service_intent_correction_reply(
            address=_respectful_address(session_id, user_message),
            business_type=active_memory.get("business_type") or "",
        )
        extra_auto_replies = []
        reply_source = "service_intent_correction"

    elif _looks_like_support_contact_request(user_message):
        bot_reply = _build_support_contact_reply()
        extra_auto_replies = []
        reply_source = "support_contact"

    elif _overview_request_now:
        bot_reply = _build_about_ebitans_reply(session_id, user_message)
        extra_auto_replies = []
        reply_source = "about_ebitans"

    elif _payment_intent and _stage_now in ("hot_lead", "converted") and _clear_purchase_commitment_now:
        bot_reply = get_payment_handoff_message(active_memory, session_id)
        reply_source = "payment_handoff"

    elif pause_context == "callback":
        bot_reply = _build_callback_request_reply(session_id, user_message, promised_payment_at)
        reply_source = "callback_ack"

    elif pause_context == "busy":
        bot_reply = _build_busy_pause_reply(session_id, user_message)
        reply_source = "busy_pause_ack"

    # Converted client hard bypass — new ping/greeting should not restart sales pitch
    elif _is_converted_customer and _is_simple_greeting_message(user_message):
        bot_reply = _build_paid_client_onboarding_or_greeting_reply(
            session_id,
            user_message,
            active_memory,
        )
        reply_source = "converted_greeting_or_onboarding"

    # Converted client support-vs-upgrade classifier
    elif _is_converted_customer and _paid_client_intent == "support":
        bot_reply = _build_paid_client_support_reply(
            session_id,
            user_message,
            active_memory,
        )
        reply_source = "converted_support"

    elif _is_converted_customer and _paid_client_intent == "upgrade":
        bot_reply = _build_paid_client_upgrade_reply(
            session_id,
            user_message,
            active_memory,
        )
        reply_source = "converted_upgrade"

    # #20 Hard escalation — bypass LLM entirely when customer requests human agent
    elif detect_escalation_request(user_message):
        bot_reply = (
            "ভাইজান, আমি এখনই আমাদের team-এর সাথে connect করিয়ে দিচ্ছি — "
            "সরাসরি কথা বলতে পারেন: *01886515578* 🙏"
        )
        reply_source = "escalation_handoff"

    # #20 SLA breach — handoff silent > 24h, auto re-engage
    elif _stage_now == "handoff" and _gap_hours > 24:
        bot_reply = (
            "ভাইজান, আমি আবার আছি। 🙂 আগের কথা থেকে continue করি — "
            "কোনো সমস্যা হচ্ছে? বলুন, আমি সাহায্য করব।"
        )
        reply_source = "sla_auto_reactivate"

    # #19 Back-to-bot re-engagement — customer returning after break
    elif detect_back_to_bot(user_message, active_memory):
        bot_reply = (
            "ফিরে আসায় স্বাগতম! 🙂 আগের কথা মনে আছে — "
            "তখন কোনো প্রশ্ন ছিল? আমি এখানেই আছি।"
        )
        reply_source = "back_to_bot"

    # Converted client unclassified — LLM with HARD RULE (suppress sales) from pipeline_hint
    elif _is_converted_customer:
        try:
            bot_reply = generate_llm_reply(
                sales_prompt,
                knowledge_block,
                history,
                user_message,
                memory_context=memory_context,
            )
            reply_source = "converted_llm"
        except Exception:
            bot_reply = "জ্বি 🙂 বলুন, কোন জায়গায় help লাগবে?"
            reply_source = "converted_fallback"

    elif looks_like_generic_service_info_request(user_message):
        if _is_first_contact_history(history_records):
            first_reply, second_reply = _build_ad_default_website_opener_replies(
                session_id,
                user_message,
                sales_persona,
            )
            bot_reply = first_reply
            extra_auto_replies = [second_reply]
            reply_source = "generic_info_first_contact"
        else:
            bot_reply = _build_about_ebitans_reply(session_id, user_message)
            extra_auto_replies = []
            reply_source = "generic_info_overview"

    elif _is_simple_greeting_message(user_message):
        if _is_cold_lead_context(history_records, active_memory, current_lead):
            first_reply, second_reply = _build_cold_lead_opener_replies(
                session_id,
                user_message,
                sales_persona,
            )
            bot_reply = first_reply
            extra_auto_replies = [second_reply]
            reply_source = "cold_lead_two_step"
        else:
            bot_reply = _build_relation_first_greeting_reply(session_id, user_message, sales_persona)
            reply_source = "greeting"
    elif _looks_like_availability_ping(user_message):
        bot_reply = _build_availability_ping_reply(session_id, user_message)
        reply_source = "availability"
    elif _looks_like_relation_followup_message(user_message):
        bot_reply = _build_relation_followup_reply(session_id, user_message)
        reply_source = "relation"
    elif ultra_short_reply:
        bot_reply = ultra_short_reply
        reply_source = ultra_short_source
    elif _looks_like_demo_priority_request(user_message, history):
        bot_reply = _build_demo_priority_reply(session_id, user_message)
        reply_source = "demo_priority"
    elif _looks_like_live_client_showcase_request(user_message):
        bot_reply = _build_live_client_showcase_reply(session_id, user_message)
        reply_source = "live_client_showcase"
    elif _looks_like_reference_website_request(user_message):
        bot_reply = _build_reference_website_reply(session_id, user_message)
        reply_source = "reference_website"
    elif _looks_like_pay_after_work_objection(user_message):
        bot_reply = _build_pay_after_work_objection_reply(session_id, user_message)
        reply_source = "pay_after_work_objection"
    elif _looks_like_industry_experience_question(user_message):
        bot_reply = _build_industry_experience_reply(session_id, user_message)
        reply_source = "industry_experience"
    elif _looks_like_cheap_competitor_question(user_message):
        bot_reply = _build_cheap_competitor_reply(session_id, user_message)
        reply_source = "cheap_competitor"
    elif _looks_like_code_share_question(user_message):
        bot_reply = _build_code_share_reply(session_id, user_message)
        reply_source = "code_share"
    elif _looks_like_ip_block_question(user_message):
        bot_reply = _build_ip_block_reply(session_id, user_message)
        reply_source = "ip_block"
    elif _looks_like_landing_page_question(user_message):
        bot_reply = _build_landing_page_reply(session_id, user_message)
        reply_source = "landing_page"
    elif _looks_like_package_domain_hosting_question(user_message):
        bot_reply = _build_package_domain_hosting_reply(session_id, user_message)
        reply_source = "package_domain_hosting"
    elif _looks_like_own_domain_hosting_question(user_message):
        bot_reply = _build_own_domain_hosting_reply(session_id, user_message)
        reply_source = "own_domain_hosting"
    elif _looks_like_monthly_to_yearly_upgrade_question(user_message):
        bot_reply = _build_monthly_to_yearly_upgrade_reply(session_id, user_message)
        reply_source = "monthly_to_yearly_upgrade"
    elif _looks_like_yearly_subscription_question(user_message):
        bot_reply = _build_yearly_subscription_reply(session_id, user_message)
        reply_source = "yearly_subscription"
    elif _looks_like_tech_stack_question(user_message):
        bot_reply = _build_tech_stack_reply(session_id, user_message)
        reply_source = "tech_stack"
    elif _looks_like_office_meeting_policy_question(user_message):
        bot_reply = _build_office_meeting_policy_reply(session_id, user_message)
        reply_source = "office_meeting_policy"
    elif _looks_like_domain_availability_question(user_message):
        bot_reply = _build_domain_availability_reply(session_id, user_message)
        reply_source = "domain_availability"
    elif _looks_like_domain_price_question(user_message):
        bot_reply = _build_domain_price_reply(session_id, user_message)
        reply_source = "price_callback_domain"
    elif _looks_like_delivery_timeline_question(user_message):
        bot_reply = _build_delivery_timeline_reply(session_id, user_message)
        reply_source = "delivery_timeline"
    elif _looks_like_feature_explanation_question(user_message):
        bot_reply = _build_feature_explanation_reply(session_id, user_message)
        reply_source = "feature_playbook"
    elif _looks_like_system_explain_question(user_message):
        bot_reply = _build_system_explain_reply(session_id, user_message)
        reply_source = "system_explain"
    elif _looks_like_ad_default_website_opener(
        user_message,
        history=history,
        history_records=history_records,
        memory_state=active_memory,
        current_lead=current_lead,
    ):
        first_reply, second_reply = _build_ad_default_website_opener_replies(
            session_id,
            user_message,
            sales_persona,
        )
        bot_reply = first_reply
        extra_auto_replies = [second_reply]
        reply_source = "ad_default_two_step"
    elif detect_explicit_package_selection(user_message):
        bot_reply = _build_customer_selected_package_reply(session_id, user_message, active_memory)
        reply_source = "customer_selected_package"
    elif _looks_like_context_sensitive_confusion(user_message):
        bot_reply = _build_context_sensitive_confusion_reply(session_id, user_message)
        reply_source = "context_sensitive_direct"
    elif _looks_like_website_intent_message(user_message):
        bot_reply = _build_website_intent_reply(session_id, user_message)
        reply_source = "intent"
    elif _looks_like_monthly_renew_question(user_message):
        bot_reply = _build_price_callback_reply(session_id, user_message)
        reply_source = "price_callback_monthly_renew"
    elif _looks_like_one_time_or_yearly_question(user_message):
        bot_reply = _build_price_callback_reply(session_id, user_message)
        reply_source = "price_callback_one_time_yearly"
    elif _looks_like_offer_request(user_message):
        bot_reply = _build_price_callback_reply(session_id, user_message)
        reply_source = "price_callback_offer"
    elif _looks_like_price_question(user_message):
        bot_reply = _build_price_callback_reply(session_id, user_message)
        reply_source = "price_callback"
    else:
        sku_hint = _extract_sku_hint_from_message(session_id, user_message)
        if sku_hint and _looks_like_package_or_plan_query(user_message):
            package_key = _infer_package_from_sku_hint(sku_hint)
            bot_reply = _build_package_recommendation_reply(
                session_id,
                sku_hint,
                package_key,
                range_text=_extract_sku_display_text(user_message, sku_hint),
            )
            reply_source = "sku_recommendation"
        else:
            try:
                bot_reply = generate_llm_reply(
                    sales_prompt,
                    knowledge_block,
                    history,
                    user_message,
                    memory_context=memory_context,
                )
                reply_source = "llm"
            except Exception:
                emergency_reply = _build_sales_emergency_fallback_reply(session_id, user_message, active_memory)
                if emergency_reply:
                    bot_reply = emergency_reply
                    reply_source = "memory_fallback"
                else:
                    static_reply = detect_sales_static_reply(user_message)
                    if static_reply:
                        bot_reply = static_reply
                        reply_source = "static_fallback"
                    else:
                        bot_reply = "জি 🙂 বলুন, কী জানতে চাচ্ছেন?"
                        reply_source = "fallback"

    memory_state = update_lead_memory_from_message(
        session_id=session_id,
        bot_type="sales",
        user_message=user_message,
        bot_reply=bot_reply,
    )
    lead_before_update = get_lead_by_session(session_id) or {}
    last_bot_reply = normalize_text(lead_before_update.get("last_bot_reply") or "")
    if _should_force_ad_default_business_flow(
        session_id,
        user_message,
        history_records,
        active_memory,
        current_lead,
    ):
        if _has_sales_intro_in_history(history_records):
            bot_reply = _build_ad_default_business_status_question(session_id, user_message)
            extra_auto_replies = []
            reply_source = "ad_default_business_status_followup"
        else:
            first_reply, second_reply = _build_ad_default_website_opener_replies(
                session_id,
                user_message,
                sales_persona,
            )
            bot_reply = first_reply
            extra_auto_replies = [second_reply]
            reply_source = "ad_default_two_step_forced"
    if _looks_like_confusion_message(user_message):
        bot_reply = _build_confusion_recovery_reply(memory_state, last_bot_reply=last_bot_reply)
        extra_auto_replies = []
        reply_source = "confusion_recovery"
    bot_reply = guard_reply_against_known_memory(
        bot_reply,
        memory_state,
        user_message=user_message,
        session_id=session_id,
        bot_type="sales",
    )
    # #38 + #52 Hard guardrails post-processing
    bot_reply, _guardrail_fixes = apply_reply_guardrails(
        bot_reply,
        user_message=user_message,
        history=history,
        memory=active_memory,
    )
    if _guardrail_fixes:
        reply_source = f"{reply_source}+grd:{','.join(_guardrail_fixes)}"
    recent_history_records = get_sales_history_records(session_id, limit=12)
    appended_cta_type = ""
    if _should_append_sales_cta_for_reply(pause_context, extra_auto_replies):
        bot_reply, appended_cta_type = maybe_append_sales_cta(
            bot_reply,
            memory_state,
            recent_history_records,
            session_id=session_id,
            user_message=user_message,
        )
        if appended_cta_type:
            reply_source = f"{reply_source}+cta:{appended_cta_type}"
    if _looks_like_customer_price_request(user_message):
        guarded_extra_replies = [
            reply for reply in extra_auto_replies
            if not _reply_contains_customer_price_amount(reply)
        ]
        if _reply_contains_customer_price_amount(bot_reply) or len(guarded_extra_replies) != len(extra_auto_replies):
            bot_reply = _build_price_callback_reply(session_id, user_message)
            extra_auto_replies = guarded_extra_replies
            reply_source = f"{reply_source}+price_callback_guard"
    # Repeat guard: if bot generates exact same reply as last turn, force rephrase/recovery
    _norm_bot_reply = normalize_text(bot_reply)
    if last_bot_reply and _norm_bot_reply == last_bot_reply:
        bot_reply = _build_confusion_recovery_reply(memory_state, last_bot_reply=last_bot_reply)
        reply_source = f"{reply_source}+repeat_guard"
    # Extended repeat guard: check last 3 bot turns in recent_history_records
    elif last_bot_reply and recent_history_records:
        _recent_bot_texts = [
            normalize_text(r.get("bot_reply") or "")
            for r in recent_history_records[-6:]
            if normalize_text(r.get("bot_reply") or "")
        ]
        _repeat_count = sum(1 for t in _recent_bot_texts if t == _norm_bot_reply)
        if _repeat_count >= 2:
            bot_reply = _build_confusion_recovery_reply(memory_state, last_bot_reply=last_bot_reply)
            reply_source = f"{reply_source}+repeat_guard_history"
    if consolidate_extra_auto_replies and extra_auto_replies:
        bot_reply = "\n\n".join(
            part
            for part in [normalize_text(bot_reply), *map(normalize_text, extra_auto_replies)]
            if part
        )
        extra_auto_replies = []
        reply_source = f"{reply_source}+combined_batch_reply"
    save_result = save_sales_history(
        session_id,
        user_message,
        bot_reply,
        reply_source=reply_source,
        prompt_variant=prompt_variant,
    )
    emit_realtime_event(
        "message.received",
        session_id=session_id,
        data={
            "role": "user",
            "content": user_message,
            "bot_type": "sales",
            "message_id": save_result["user_message_id"],
        },
    )
    upsert_lead(
        session_id,
        "sales",
        user_message,
        bot_reply,
        interaction_type=interaction_type,
        promised_payment_at=(
            promised_payment_at.strftime("%Y-%m-%d %H:%M:%S")
            if ((interaction_type == "payment_promise") or pause_context == "callback") and promised_payment_at
            else ""
        ),
        sales_stage=memory_state.get("sales_stage", ""),
        lead_score=memory_state.get("lead_score"),
        lead_temperature=memory_state.get("lead_temperature", ""),
        last_intent=memory_state.get("last_intent", ""),
        last_objection=memory_state.get("last_objection", ""),
        next_best_action=memory_state.get("next_best_action", ""),
        recommended_close_style=memory_state.get("recommended_close_style", ""),
        suggested_package=memory_state.get("suggested_package", ""),
        package_confidence=memory_state.get("package_confidence", ""),
        team_size=memory_state.get("team_size"),
        payment_gateway_needed=memory_state.get("payment_gateway_needed"),
        courier_needed=memory_state.get("courier_needed"),
        growth_intent=memory_state.get("growth_intent"),
        intent_signals=memory_state.get("intent_signals", ""),
    )
    if pause_context == "callback":
        update_promised_payment_at(
            session_id,
            promised_payment_at.strftime("%Y-%m-%d %H:%M:%S") if promised_payment_at else None,
        )
    cancelled_plan_count = 0
    cancelled_outbound_count = 0
    for reason_to_cancel in get_followup_reasons_to_cancel_for_new_intent(
        user_message=user_message,
        bot_type="sales",
        memory=memory_state,
    ):
        cancelled_plan_count += cancel_pending_followup_plans(
            session_id=session_id,
            bot_type="sales",
            reason=reason_to_cancel,
        )
    if _payment_topic_denial_now:
        cancelled_plan_count += cancel_pending_followup_plans(
            session_id=session_id,
            bot_type="sales",
        )
        cancelled_outbound_count += cancel_pending_outbound_messages(
            session_id=session_id,
            bot_type="sales",
            source_types=("followup", "auto"),
        )
    if pause_context in {"busy", "callback"}:
        cancelled_plan_count += cancel_pending_followup_plans(
            session_id=session_id,
            bot_type="sales",
        )
        cancelled_outbound_count += cancel_pending_outbound_messages(
            session_id=session_id,
            bot_type="sales",
            source_types=("followup", "auto"),
        )
        mark_followup_required(session_id, 0)
        tag_sync = sync_lead_tags_from_history(session_id=session_id, bot_type="sales")
        auto_result = {
            "tags_added": [],
            "plans_created": [],
            "chat_summary": tag_sync.get("chat_summary", ""),
            "final_tags": tag_sync.get("final_tags", []),
        }
    else:
        auto_result = apply_automatic_tags_and_followups(
            session_id=session_id,
            bot_type="sales",
            user_message=user_message,
        )
    refreshed_lead = get_lead_by_session(session_id)
    emit_realtime_event(
        "lead.updated",
        session_id=session_id,
        data={"lead": refreshed_lead},
    )
    emit_realtime_event(
        "lead.tags.updated",
        session_id=session_id,
        data={
            "tags": auto_result.get("final_tags", []),
            "chat_summary": auto_result.get("chat_summary", ""),
        },
    )
    gap_reason = detect_learning_gap_reason(
        user_message=user_message,
        bot_reply=bot_reply,
        reply_source=reply_source,
    )
    learning_question_id = log_learning_question(
        session_id=session_id,
        bot_type="sales",
        user_message=user_message,
        bot_reply=bot_reply,
        reply_source=reply_source,
        gap_reason=gap_reason,
    ) if gap_reason else None

    return {
        "success": True,
        "bot_type": "sales",
        "session_id": session_id,
        "reply_source": reply_source,
        "prompt_variant": prompt_variant,
        "reply": bot_reply,
        "extra_auto_replies": extra_auto_replies,
        "assistant_message_id": save_result["assistant_message_id"],
        "interaction_type": interaction_type,
        "promised_payment_at": (
            promised_payment_at.strftime("%Y-%m-%d %H:%M:%S")
            if ((interaction_type == "payment_promise") or pause_context == "callback") and promised_payment_at
            else None
        ),
        "cancelled_followup_plans": cancelled_plan_count,
        "cancelled_outbound_messages": cancelled_outbound_count,
        "history_count": len(get_sales_history(session_id)),
        "auto_tags_added": auto_result["tags_added"],
        "auto_followup_plans_created": auto_result["plans_created"],
        "chat_summary": auto_result.get("chat_summary", ""),
        "final_tags": auto_result.get("final_tags", []),
        "learning_gap_reason": gap_reason or None,
        "learning_question_id": learning_question_id,
        "lead_memory": memory_state,
    }


def _should_append_sales_cta_for_reply(
    pause_context: str,
    extra_auto_replies: list[str] | None,
) -> bool:
    return pause_context not in {"busy", "callback"} and not any(
        normalize_text(item) for item in (extra_auto_replies or [])
    )


def process_support_message(session_id: str, user_message: str):
    interaction_type = detect_interaction_type(user_message, bot_type="support")
    promised_payment_at = detect_promised_payment_at(user_message)
    static_reply = detect_support_static_reply(user_message)

    if static_reply:
        bot_reply = static_reply
        reply_source = "static"
    else:
        history = get_support_history(session_id)
        knowledge_block = build_support_knowledge_block()
        memory_context = build_memory_context_block(session_id, "support")

        try:
            bot_reply = generate_llm_reply(
                SUPPORT_SYSTEM_PROMPT,
                knowledge_block,
                history,
                user_message,
                memory_context=memory_context,
            )
            reply_source = "llm"
        except Exception:
            emergency_reply = _build_support_emergency_fallback_reply(user_message)
            if emergency_reply:
                bot_reply = emergency_reply
                reply_source = "memory_fallback"
            else:
                bot_reply = "ধন্যবাদ। আপনার সমস্যাটি আমি নোট করেছি। একটু বিস্তারিত বললে আমি আরও ভালোভাবে সাহায্য করতে পারব।"
                reply_source = "fallback"

    memory_state = update_lead_memory_from_message(
        session_id=session_id,
        bot_type="support",
        user_message=user_message,
        bot_reply=bot_reply,
    )
    bot_reply = guard_reply_against_known_memory(
        bot_reply,
        memory_state,
        user_message=user_message,
        session_id=session_id,
        bot_type="support",
    )
    save_result = save_support_history(
        session_id,
        user_message,
        bot_reply,
        reply_source=reply_source,
        prompt_variant="support_default",
    )
    emit_realtime_event(
        "message.received",
        session_id=session_id,
        data={
            "role": "user",
            "content": user_message,
            "bot_type": "support",
            "message_id": save_result["user_message_id"],
        },
    )
    upsert_lead(
        session_id,
        "support",
        user_message,
        bot_reply,
        interaction_type=interaction_type,
        promised_payment_at=(
            promised_payment_at.strftime("%Y-%m-%d %H:%M:%S")
            if interaction_type == "payment_promise" and promised_payment_at
            else ""
        ),
    )
    cancelled_plan_count = 0
    for reason_to_cancel in get_followup_reasons_to_cancel_for_new_intent(
        user_message=user_message,
        bot_type="support",
        memory=memory_state,
    ):
        cancelled_plan_count += cancel_pending_followup_plans(
            session_id=session_id,
            bot_type="support",
            reason=reason_to_cancel,
        )

    auto_result = apply_automatic_tags_and_followups(
        session_id=session_id,
        bot_type="support",
        user_message=user_message,
    )
    refreshed_lead = get_lead_by_session(session_id)
    emit_realtime_event(
        "lead.updated",
        session_id=session_id,
        data={"lead": refreshed_lead},
    )
    emit_realtime_event(
        "lead.tags.updated",
        session_id=session_id,
        data={
            "tags": auto_result.get("final_tags", []),
            "chat_summary": auto_result.get("chat_summary", ""),
        },
    )
    gap_reason = detect_learning_gap_reason(
        user_message=user_message,
        bot_reply=bot_reply,
        reply_source=reply_source,
    )
    learning_question_id = log_learning_question(
        session_id=session_id,
        bot_type="support",
        user_message=user_message,
        bot_reply=bot_reply,
        reply_source=reply_source,
        gap_reason=gap_reason,
    ) if gap_reason else None

    return {
        "success": True,
        "bot_type": "support",
        "session_id": session_id,
        "reply_source": reply_source,
        "reply": bot_reply,
        "assistant_message_id": save_result["assistant_message_id"],
        "interaction_type": interaction_type,
        "promised_payment_at": (
            promised_payment_at.strftime("%Y-%m-%d %H:%M:%S")
            if interaction_type == "payment_promise" and promised_payment_at
            else None
        ),
        "cancelled_followup_plans": cancelled_plan_count,
        "history_count": len(get_support_history(session_id)),
        "auto_tags_added": auto_result["tags_added"],
        "auto_followup_plans_created": auto_result["plans_created"],
        "chat_summary": auto_result.get("chat_summary", ""),
        "final_tags": auto_result.get("final_tags", []),
        "learning_gap_reason": gap_reason or None,
        "learning_question_id": learning_question_id,
        "lead_memory": memory_state,
    }


def process_bot_message(
    bot_type: str,
    session_id: str,
    user_message: str,
    consolidate_extra_auto_replies: bool = False,
):
    if bot_type == "support":
        return process_support_message(session_id, user_message)

    result = dispatch_sales_message(
        session_id,
        user_message,
        legacy_handler=process_sales_message,
        consolidate_extra_auto_replies=consolidate_extra_auto_replies,
    )
    try:
        result["customer_tracking"] = refresh_customer_tracking(session_id)
    except Exception as exc:
        print(f"[sales_v2_tracking] refresh failed session={session_id}: {exc}")
    return result


def queue_and_dispatch_auto_reply(
    session_id: str,
    bot_type: str,
    reply_text: str,
    assistant_message_id: int | None = None,
):
    while INCOMING_BUFFER_TYPING_AWARE and is_customer_chat_blocking(session_id, bot_type):
        time.sleep(0.25)

    if is_manual_takeover_active(session_id):
        if assistant_message_id:
            delete_history_message_by_id(assistant_message_id)
        return {
            "outbound_id": None,
            "dispatch_result": {
                "success": True,
                "suppressed_manual_takeover": True,
                "reason": "manual_host_takeover_active",
            },
        }

    if normalize_text(bot_type).lower() == "sales" and is_handoff_active(session_id):
        if assistant_message_id:
            delete_history_message_by_id(assistant_message_id)
        return {
            "outbound_id": None,
            "dispatch_result": {
                "success": True,
                "suppressed_handoff": True,
                "reason": "manual_handoff_active",
            },
        }

    existing_outbound = _should_suppress_duplicate_auto_reply(session_id, bot_type, reply_text)
    if existing_outbound:
        if assistant_message_id:
            delete_history_message_by_id(assistant_message_id)
        return {
            "outbound_id": existing_outbound["id"],
            "dispatch_result": {
                "success": True,
                "suppressed_duplicate": True,
                "existing_outbound_id": existing_outbound["id"],
            },
        }

    outbound_id = queue_outbound_message(
        session_id=session_id,
        bot_type=bot_type,
        source_type="auto",
        message_type="text",
        message_text=reply_text,
        source_id=assistant_message_id,
        image_url="",
        scheduled_for=None,
    )

    while INCOMING_BUFFER_TYPING_AWARE and is_customer_chat_blocking(session_id, bot_type):
        time.sleep(0.25)

    dispatch_result = dispatch_one_outbound(outbound_id)
    if not dispatch_result.get("success"):
        print("=== AUTO REPLY DISPATCH FAILED START ===")
        print({
            "session_id": session_id,
            "bot_type": bot_type,
            "outbound_id": outbound_id,
            "error": dispatch_result.get("error"),
            "raw_response": dispatch_result.get("raw_response"),
        })
        print("=== AUTO REPLY DISPATCH FAILED END ===")
    if not dispatch_result.get("success") and assistant_message_id:
        delete_history_message_by_id(assistant_message_id)

    return {
        "outbound_id": outbound_id,
        "dispatch_result": dispatch_result,
    }


def _dispatch_additional_auto_replies(
    session_id: str,
    bot_type: str,
    extra_replies: list[str] | None = None,
):
    sent_results = []
    for reply_text in extra_replies or []:
        normalized_reply = normalize_text(reply_text)
        if not normalized_reply:
            continue

        if bot_type == "support":
            append_support_history_message(session_id, "assistant", normalized_reply)
        else:
            append_sales_history_message(session_id, "assistant", normalized_reply)

        emit_realtime_event(
            "message.received",
            session_id=session_id,
            data={
                "role": "assistant",
                "content": normalized_reply,
                "bot_type": bot_type,
            },
        )

        sent_results.append(
            queue_and_dispatch_auto_reply(
                session_id=session_id,
                bot_type=bot_type,
                reply_text=normalized_reply,
            )
        )

    return sent_results


def persist_incoming_message_for_live_chat(session_id: str, bot_type: str, user_message: str):
    normalized_bot_type = (bot_type or "sales").strip().lower()
    content = normalize_text(user_message)

    if not content:
        return

    if normalized_bot_type == "support":
        append_support_history_message(session_id, "user", content)
    else:
        append_sales_history_message(session_id, "user", content)

    emit_realtime_event(
        "message.received",
        session_id=session_id,
        data={
            "role": "user",
            "content": content,
            "bot_type": normalized_bot_type,
        },
    )
    if normalized_bot_type == "sales":
        try:
            refresh_customer_tracking(session_id)
        except Exception as exc:
            print(f"[sales_v2_tracking] refresh failed session={session_id}: {exc}")


def handle_incoming_text_message(
    session_id: str,
    bot_type: str,
    user_message: str,
    single_reply_only: bool = False,
):
    abuse_tag_suppressed = was_tag_recently_removed_manually(
        session_id=session_id,
        tag_name="abused_chat",
        within_minutes=180,
    )
    if contains_abuse(user_message) and not abuse_tag_suppressed:
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        upsert_lead(
            session_id,
            bot_type,
            user_message,
            "",
        )
        assign_tag_to_lead(
            session_id=session_id,
            tag_name="abused_chat",
            source="auto",
            confidence=1.0,
            note="Auto-tagged due to abusive/slang message",
        )
        activate_handoff(
            session_id=session_id,
            bot_type=bot_type,
            reason=f"Abusive/slang message detected: {user_message[:200]}"
        )
        return {
            "success": True,
            "ignored": True,
            "reason": "Abusive message detected; bot reply blocked and handoff activated",
        }

    relevance_state = apply_relevance_tracking(session_id, bot_type, user_message)
    irrelevant_tag_suppressed = was_tag_recently_removed_manually(
        session_id=session_id,
        tag_name="irrelevant_chat",
        within_minutes=180,
    )
    if (
        relevance_state["irrelevant_message_streak"] >= IRRELEVANT_CHAT_DROP_THRESHOLD
        and not irrelevant_tag_suppressed
    ):
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        assign_tag_to_lead(
            session_id=session_id,
            tag_name="irrelevant_chat",
            source="auto",
            confidence=0.95,
            note=f"Auto-tagged after {IRRELEVANT_CHAT_DROP_THRESHOLD} continuous irrelevant messages",
        )
        activate_handoff(
            session_id=session_id,
            bot_type=bot_type,
            reason=f"{IRRELEVANT_CHAT_DROP_THRESHOLD} continuous irrelevant messages detected; chat dropped from auto reply",
        )
        return {
            "success": True,
            "ignored": True,
            "reason": f"Chat dropped after {IRRELEVANT_CHAT_DROP_THRESHOLD} continuous irrelevant messages",
            "irrelevant_message_streak": relevance_state["irrelevant_message_streak"],
        }

    if bot_type == "sales" and _looks_like_payment_proof_submission(session_id, user_message=user_message):
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        cancel_pending_followup_plans(session_id=session_id, bot_type="sales", reason="payment_pending_followup")
        assign_tag_to_lead(
            session_id=session_id,
            tag_name="payment_proof_shared",
            source="auto",
            confidence=1.0,
            note="Customer shared payment screenshot / transaction ID for verification",
        )
        activate_handoff(
            session_id=session_id,
            bot_type=bot_type,
            reason="Payment proof shared; verification needed",
            trigger_category="payment_verification",
            trigger_message=user_message[:500],
        )
        auto_reply_result = queue_and_dispatch_auto_reply(
            session_id=session_id,
            bot_type=bot_type,
            reply_text=_build_payment_proof_ack_reply(session_id, user_message),
        )
        return {
            "success": True,
            "handoff_triggered": True,
            "auto_reply": auto_reply_result,
            "reason": "Payment proof shared; manual verification handoff activated",
        }

    if bot_type == "sales" and _should_handoff_reference_review(user_message):
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        review_reply = _build_reference_review_handoff_reply(session_id, user_message)
        assign_tag_to_lead(
            session_id=session_id,
            tag_name="needs_manual_review",
            source="auto",
            confidence=1.0,
            note="Reference website shared/mentioned for manual review",
        )
        activate_handoff(
            session_id=session_id,
            bot_type=bot_type,
            reason="Reference website shared/mentioned for manual review",
            trigger_category="reference_review",
            trigger_message=user_message[:500],
        )
        auto_reply_result = queue_and_dispatch_auto_reply(
            session_id=session_id,
            bot_type=bot_type,
            reply_text=review_reply,
        )
        return {
            "success": True,
            "handoff_triggered": True,
            "auto_reply": auto_reply_result,
            "reason": "Reference website needs manual review; handoff activated",
        }

    if contains_link(user_message):
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        link_reply = (
            "ভাইজান, link টা properly check করে confirm করতে একটু সময় লাগবে। "
            "আমি note করে রাখছি, দেখে আপনাকে জানানো হবে ইনশাআল্লাহ।"
        )
        assign_tag_to_lead(
            session_id=session_id,
            tag_name="needs_manual_review",
            source="auto",
            confidence=1.0,
            note="Website link shared for manual review",
        )
        activate_handoff(
            session_id=session_id,
            bot_type=bot_type,
            reason="Website link shared for manual review",
        )
        auto_reply_result = queue_and_dispatch_auto_reply(
            session_id=session_id,
            bot_type=bot_type,
            reply_text=link_reply,
        )
        return {
            "success": True,
            "handoff_triggered": True,
            "auto_reply": auto_reply_result,
            "reason": "Link shared for review; handoff activated",
        }

    unclear_streak = apply_unclear_message_tracking(session_id, bot_type, user_message)
    if unclear_streak == 1:
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        clarification_reply = (
            "ভাইজান, আমি কি ঠিকভাবে বুঝেছি? যদি একটু clear করে আবার লিখে দেন, তাহলে আমি আরও accurate ভাবে help করতে পারব।"
        )
        auto_reply_result = queue_and_dispatch_auto_reply(
            session_id=session_id,
            bot_type=bot_type,
            reply_text=clarification_reply,
        )
        return {
            "success": True,
            "clarification_requested": True,
            "auto_reply": auto_reply_result,
            "unclear_message_streak": unclear_streak,
        }

    if unclear_streak >= 2:
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        assign_tag_to_lead(
            session_id=session_id,
            tag_name="unclear_voice_or_text",
            source="auto",
            confidence=0.95,
            note="Repeated unclear text detected",
        )
        activate_handoff(
            session_id=session_id,
            bot_type=bot_type,
            reason="Repeated unclear text/meaning; manual review needed",
        )
        handoff_text = (
            f"{_respectful_address(session_id, user_message) or 'জ্বি'}, আমি পুরো বিষয়টা clear ভাবে বুঝতে পারছি না। "
            "আমি আমার senior team mamber এর কাছে ট্রান্সফার করে দিচ্ছি, উনি আপনাকে help করবে। "
            "একটু সময় দিয়ে সাথে থাকবেন Please"
        )
        auto_reply_result = queue_and_dispatch_auto_reply(
            session_id=session_id,
            bot_type=bot_type,
            reply_text=handoff_text,
        )
        return {
            "success": True,
            "handoff_triggered": True,
            "auto_reply": auto_reply_result,
            "unclear_message_streak": unclear_streak,
            "reason": "Repeated unclear text detected; handoff activated",
        }

    if should_trigger_handoff(user_message):
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        activate_handoff(
            session_id=session_id,
            bot_type=bot_type,
            reason=f"Triggered by message: {user_message[:200]}"
        )

        handoff_text = (
            handoff_after_hours_reply_message(_respectful_address(session_id, user_message))
            if not is_within_working_hours()
            else handoff_reply_message(_respectful_address(session_id, user_message))
        )

        auto_reply_result = queue_and_dispatch_auto_reply(
            session_id=session_id,
            bot_type=bot_type,
            reply_text=handoff_text,
        )

        return {
            "success": True,
            "handoff_triggered": True,
            "auto_reply": auto_reply_result,
            "working_hours": working_hours_summary(),
        }

    if is_handoff_active(session_id):
        persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
        return {
            "success": True,
            "ignored": True,
            "reason": "Human handoff is active; bot auto-reply skipped",
            "working_hours": working_hours_summary(),
        }

    bot_result = process_bot_message(
        bot_type=bot_type,
        session_id=session_id,
        user_message=user_message,
        consolidate_extra_auto_replies=single_reply_only,
    )

    reply_text = bot_result["reply"]

    if not is_within_working_hours() and bot_type == "support":
        reply_text = after_hours_reply_message()

    auto_reply_result = queue_and_dispatch_auto_reply(
        session_id=session_id,
        bot_type=bot_type,
        reply_text=reply_text,
        assistant_message_id=(
            bot_result.get("assistant_message_id")
            if reply_text == bot_result.get("reply")
            else None
        ),
    )
    extra_auto_reply_results = []
    if (
        bot_type == "sales"
        and not single_reply_only
        and not auto_reply_result.get("dispatch_result", {}).get("suppressed_duplicate")
        and (auto_reply_result.get("dispatch_result") or {}).get("success")
    ):
        extra_auto_reply_results = _dispatch_additional_auto_replies(
            session_id=session_id,
            bot_type=bot_type,
            extra_replies=bot_result.get("extra_auto_replies") or [],
        )

    demo_followup = None
    trust_followup = None
    reply_source_base = normalize_text(bot_result.get("reply_source") or "").split("+", 1)[0]
    should_skip_post_reply_followups = reply_source_base in {"busy_pause_ack", "callback_ack"}
    if (
        bot_type == "sales"
        and not single_reply_only
        and not should_skip_post_reply_followups
        and not auto_reply_result.get("dispatch_result", {}).get("suppressed_duplicate")
        and (auto_reply_result.get("dispatch_result") or {}).get("success")
    ):
        demo_followup = maybe_send_sales_demo_customization_followup(session_id, reply_text)
        maybe_queue_demo_interest_followup(session_id, reply_text, delay_minutes=10)
        trust_followup = maybe_send_sales_trust_reassurance_followup(
            session_id=session_id,
            user_message=user_message,
            primary_reply_text=reply_text,
            memory=bot_result.get("lead_memory") or {},
        )

    return {
        "success": True,
        "bot_result": bot_result,
        "auto_reply": auto_reply_result,
        "extra_auto_reply_results": extra_auto_reply_results,
        "demo_customization_followup": demo_followup,
        "trust_reassurance_followup": trust_followup,
    }


def apply_relevance_tracking(session_id: str, bot_type: str, user_message: str):
    lead = get_lead_by_session(session_id)
    if not lead:
        upsert_lead(
            session_id=session_id,
            bot_type=bot_type,
            user_message=user_message,
            bot_reply="",
        )
        lead = get_lead_by_session(session_id) or {}

    current_streak = int(lead.get("irrelevant_message_streak") or 0)

    if is_service_related_message(user_message):
        new_streak = 0
        status = "relevant"
    elif is_irrelevant_message(user_message):
        new_streak = current_streak + 1
        status = "irrelevant"
    else:
        new_streak = current_streak
        status = lead.get("last_relevance_status") or ""

    update_irrelevant_message_state(
        session_id=session_id,
        irrelevant_message_streak=new_streak,
        last_relevance_status=status,
    )

    return {
        "irrelevant_message_streak": new_streak,
        "last_relevance_status": status,
    }


def apply_unclear_message_tracking(session_id: str, bot_type: str, user_message: str):
    lead = get_lead_by_session(session_id)
    if not lead:
        upsert_lead(
            session_id=session_id,
            bot_type=bot_type,
            user_message=user_message,
            bot_reply="",
        )
        lead = get_lead_by_session(session_id) or {}

    current_streak = int(lead.get("unclear_message_streak") or 0)

    if is_unclear_text_message(user_message):
        new_streak = current_streak + 1
    else:
        new_streak = 0

    update_unclear_message_streak(session_id, new_streak)
    return new_streak


def should_start_internal_scheduler() -> bool:
    if not INTERNAL_SCHEDULER_ENABLED:
        return False

    if os.environ.get("FLASK_ENV") == "development":
        return os.environ.get("WERKZEUG_RUN_MAIN") == "true"

    return True


def _retry_recent_failed_auto_outbound(limit: int = 10, max_attempts: int = 3, min_age_seconds: int = 10):
    retried = []
    now_utc = datetime.now(timezone.utc)
    failed_items = get_outbound_messages(status="failed", source_type="auto")

    for item in failed_items:
        if len(retried) >= limit:
            break
        try:
            attempts = int(item.get("attempts") or 0)
        except Exception:
            attempts = 0
        if attempts >= max_attempts:
            continue
        if is_manual_takeover_active(item.get("session_id")):
            continue

        created_at = _parse_db_datetime(item.get("created_at"))
        if not created_at:
            continue
        if (now_utc - created_at).total_seconds() < max(1, int(min_age_seconds or 1)):
            continue

        latest = get_latest_outbound_message(item.get("session_id"), item.get("bot_type"))
        if latest and int(latest.get("id") or 0) != int(item.get("id") or 0):
            latest_created = _parse_db_datetime(latest.get("created_at")) or _parse_db_datetime(latest.get("sent_at"))
            if latest_created and latest_created >= created_at and (latest.get("status") or "").lower() in {"queued", "processing", "sent"}:
                continue

        update_outbound_status(int(item["id"]), "queued", error_message="")
        retried.append(dispatch_one_outbound(int(item["id"])))

    return retried


def _recover_recent_unanswered_messages(limit: int = 10, min_age_seconds: int = 20, max_age_minutes: int = 30):
    recovered = []
    now_utc = datetime.now(timezone.utc)
    leads = get_all_leads()

    for lead in leads:
        if len(recovered) >= limit:
            break

        session_id = normalize_text(lead.get("session_id") or "")
        bot_type = normalize_text(lead.get("bot_type") or "sales").lower()
        if not session_id or bot_type not in {"sales", "support"}:
            continue
        if not bool(lead.get("auto_reply_enabled", 1)):
            continue
        if is_handoff_active(session_id):
            continue
        if is_manual_takeover_active(session_id):
            continue

        history_records = (
            get_support_history_records(session_id, limit=8)
            if bot_type == "support"
            else get_sales_history_records(session_id, limit=8)
        ) or []
        if not history_records:
            continue

        last_item = history_records[-1]
        if normalize_text(last_item.get("role") or "").lower() != "user":
            continue

        last_user_message = normalize_text(last_item.get("content") or "")
        if not last_user_message:
            continue

        last_user_at = _parse_db_datetime(last_item.get("created_at"))
        if not last_user_at:
            continue
        age_seconds = (now_utc - last_user_at).total_seconds()
        if age_seconds < max(1, int(min_age_seconds or 1)):
            continue
        if age_seconds > max(1, int(max_age_minutes or 1)) * 60:
            continue

        latest_outbound = get_latest_outbound_message(session_id, bot_type)
        if latest_outbound:
            outbound_ts = _parse_db_datetime(latest_outbound.get("created_at")) or _parse_db_datetime(latest_outbound.get("sent_at"))
            outbound_status = normalize_text(latest_outbound.get("status") or "").lower()
            if outbound_ts and outbound_ts >= last_user_at and outbound_status in {"queued", "processing", "sent"}:
                continue

        try:
            last_bot_reply = normalize_text(lead.get("last_bot_reply") or "")
            if last_bot_reply:
                recovered.append(
                    queue_and_dispatch_auto_reply(
                        session_id=session_id,
                        bot_type=bot_type,
                        reply_text=last_bot_reply,
                    )
                )
            else:
                recovered.append(
                    handle_incoming_text_message(
                        session_id=session_id,
                        bot_type=bot_type,
                        user_message=last_user_message,
                    )
                )
        except Exception:
            print("=== UNANSWERED MESSAGE RECOVERY ERROR START ===")
            traceback.print_exc()
            print("=== UNANSWERED MESSAGE RECOVERY ERROR END ===")

    return recovered


def internal_followup_scheduler_loop():
    while True:
        try:
            released_takeovers = release_expired_manual_takeovers()
            if released_takeovers:
                print(
                    f"[manual_takeover] released {released_takeovers} expired chat(s)",
                    flush=True,
                )

            if INCOMING_BUFFER_TYPING_AWARE:
                for sid, bt in iter_sessions_with_pending_incoming_buffer(30):
                    ensure_incoming_batch_worker(
                        sid,
                        bt,
                        INCOMING_BUFFER_WAIT_SECONDS,
                    )
            else:
                due_batches = get_due_incoming_batches(limit=20)
                for batch in due_batches:
                    process_buffered_batch_for_session(batch["session_id"], batch["bot_type"])

            retry_results = _retry_recent_failed_auto_outbound(limit=10)
            if retry_results:
                print("=== OUTBOUND AUTO-RETRY RUN ===")
                print(f"Retried {len(retry_results)} failed auto outbound message(s)")
                print("=== OUTBOUND AUTO-RETRY END ===")

            recovery_results = _recover_recent_unanswered_messages(limit=10)
            if recovery_results:
                print("=== UNANSWERED MESSAGE RECOVERY RUN ===")
                print(f"Recovered {len(recovery_results)} recent unanswered conversation(s)")
                print("=== UNANSWERED MESSAGE RECOVERY END ===")

            results = run_due_followup_scheduler(
                dispatch_immediately=True,
                limit=20,
            )

            if results:
                print("=== INTERNAL FOLLOWUP SCHEDULER RUN ===")
                print(f"Processed {len(results)} due follow-up plans")
                print("=== INTERNAL FOLLOWUP SCHEDULER END ===")

            memory_result = run_lead_memory_maintenance(limit=100)
            if memory_result["archived_count"] or memory_result["deleted_summary_count"]:
                print("=== INTERNAL LEAD MEMORY MAINTENANCE RUN ===")
                print(
                    f"Archived {memory_result['archived_count']} memories, "
                    f"deleted {memory_result['deleted_summary_count']} expired summaries"
                )
                print("=== INTERNAL LEAD MEMORY MAINTENANCE END ===")

            handoff_results = run_due_handoff_reminder_scheduler(limit=20)
            if handoff_results:
                print("=== INTERNAL HANDOFF REMINDER RUN ===")
                print(f"Processed {len(handoff_results)} handoff reminders")
                print("=== INTERNAL HANDOFF REMINDER END ===")
        except Exception as e:
            print("=== INTERNAL FOLLOWUP SCHEDULER ERROR START ===")
            print(str(e))
            traceback.print_exc()
            print("=== INTERNAL FOLLOWUP SCHEDULER ERROR END ===")

        time.sleep(2)


def start_internal_scheduler_once():
    global _internal_scheduler_started

    if _internal_scheduler_started:
        return

    if not should_start_internal_scheduler():
        return

    thread = threading.Thread(
        target=internal_followup_scheduler_loop,
        daemon=True,
        name="internal-followup-scheduler",
    )
    thread.start()
    _internal_scheduler_started = True


def process_buffered_batch_for_session(session_id: str, bot_type: str):
    if is_manual_takeover_active(session_id):
        cleared = clear_incoming_buffer(session_id, bot_type, statuses=("pending", "processing"))
        return {
            "success": True,
            "processed": False,
            "reason": "manual_host_takeover_active",
            "cleared_rows": cleared,
        }

    if normalize_text(bot_type).lower() == "sales" and is_handoff_active(session_id):
        cleared = clear_incoming_buffer(session_id, bot_type, statuses=("pending", "processing"))
        return {
            "success": True,
            "processed": False,
            "reason": "handoff_active",
            "cleared_rows": cleared,
        }

    if INCOMING_BUFFER_TYPING_AWARE and is_customer_chat_blocking(session_id, bot_type):
        return {
            "success": True,
            "processed": False,
            "reason": "customer_still_typing",
        }

    rows = claim_incoming_batch(session_id, bot_type)
    row_ids = [int(row["id"]) for row in rows if row.get("id")]
    if not rows:
        return {"success": True, "processed": False, "reason": "no_pending_rows"}

    if INCOMING_BUFFER_TYPING_AWARE and is_customer_chat_blocking(session_id, bot_type):
        release_incoming_batch(row_ids)
        return {
            "success": True,
            "processed": False,
            "reason": "customer_still_typing_after_claim",
        }

    if is_manual_takeover_active(session_id):
        mark_incoming_batch_processed(row_ids)
        return {
            "success": True,
            "processed": False,
            "reason": "manual_host_takeover_active_after_claim",
            "cleared_rows": len(row_ids),
        }

    if normalize_text(bot_type).lower() == "sales" and is_handoff_active(session_id):
        mark_incoming_batch_processed(row_ids)
        return {
            "success": True,
            "processed": False,
            "reason": "handoff_active_after_claim",
            "cleared_rows": len(row_ids),
        }

    merged_text = merge_buffered_messages(rows)
    if not merged_text:
        mark_incoming_batch_processed(row_ids)
        return {"success": True, "processed": False, "reason": "empty_merged_text"}

    try:
        result = handle_incoming_text_message(
            session_id=session_id,
            bot_type=bot_type,
            user_message=merged_text,
            single_reply_only=len(rows) > 1,
        )
        mark_incoming_batch_processed(row_ids)
        return {
            "success": True,
            "processed": True,
            "row_count": len(row_ids),
            "result": result,
        }
    except Exception:
        release_incoming_batch(row_ids)
        raise


def _delayed_incoming_batch_worker(session_id: str, bot_type: str, wait_seconds: int):
    worker_key = (str(session_id or ""), str(bot_type or ""))
    try:
        if INCOMING_BUFFER_TYPING_AWARE:
            wait_for_incoming_buffer_ready(session_id, bot_type)
        else:
            time.sleep(max(1, int(wait_seconds or 1)))
        batch_result = process_buffered_batch_for_session(session_id, bot_type)
        if not batch_result.get("processed"):
            print("=== INCOMING BATCH SKIPPED START ===")
            print({
                "session_id": session_id,
                "bot_type": bot_type,
                "reason": batch_result.get("reason"),
                "cleared_rows": batch_result.get("cleared_rows", 0),
            })
            print("=== INCOMING BATCH SKIPPED END ===")
    except Exception as e:
        print("=== INCOMING BATCH WORKER ERROR START ===")
        print(str(e))
        traceback.print_exc()
        print("=== INCOMING BATCH WORKER ERROR END ===")
    finally:
        _incoming_batch_workers.discard(worker_key)


def ensure_incoming_batch_worker(session_id: str, bot_type: str, wait_seconds: int):
    worker_key = (str(session_id or ""), str(bot_type or ""))
    if worker_key in _incoming_batch_workers:
        return

    _incoming_batch_workers.add(worker_key)
    thread = threading.Thread(
        target=_delayed_incoming_batch_worker,
        args=(session_id, bot_type, wait_seconds),
        daemon=True,
        name=f"incoming-batch-{session_id}-{bot_type}",
    )
    thread.start()


start_internal_scheduler_once()


@app.route("/", methods=["GET"])
def home():
    if _frontend_is_available():
        return _serve_frontend_index()

    return jsonify({
        "success": True,
        "message": "eBitans bot server is running"
    })


@app.route("/auth/callback", methods=["GET"])
def frontend_auth_callback():
    code = request.args.get("code", "").strip()
    if not code:
        return jsonify({
            "success": False,
            "error": "Missing authentication code. Please start the login flow again.",
        }), 400

    laravel_base_url = EBITANS_LARAVEL_API_BASE_URL.rstrip("/")
    if not laravel_base_url:
        return jsonify({
            "success": False,
            "error": "EBITANS_LARAVEL_API_BASE_URL is not configured.",
        }), 503

    try:
        exchange_response = requests.post(
            f"{laravel_base_url}/whatsapp/auth/verify",
            json={"code": code},
            headers={"Accept": "application/json"},
            timeout=FRONTEND_AUTH_EXCHANGE_TIMEOUT_SECONDS,
        )
        exchange_data = exchange_response.json()
    except requests.RequestException as exc:
        return jsonify({
            "success": False,
            "error": f"Authentication service request failed: {exc}",
        }), 502
    except ValueError:
        return jsonify({
            "success": False,
            "error": "Authentication service returned an invalid response.",
        }), 502

    if not exchange_response.ok or not exchange_data.get("success"):
        return jsonify({
            "success": False,
            "error": exchange_data.get("error") or "Authentication failed.",
        }), exchange_response.status_code

    cookie_name, cookie_value, max_age = _extract_auth_cookie(exchange_response)
    if not cookie_name or not cookie_value:
        return jsonify({
            "success": False,
            "error": "Authentication service did not establish a session.",
        }), 502

    response = redirect("/dashboard", code=302)
    response.set_cookie(
        cookie_name,
        cookie_value,
        max_age=max_age,
        path="/",
        domain=FRONTEND_AUTH_COOKIE_DOMAIN,
        secure=True,
        httponly=True,
        samesite="None",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/health", methods=["GET"])
def health():
    pending_batches = get_due_incoming_batches(
        wait_seconds=0,
        limit=50,
        typing_aware=False,
    )
    return jsonify({
        "success": True,
        "status": "ok",
        "database": database_runtime_summary(),
        "adapter": adapter_info(),
        "internal_scheduler_enabled": INTERNAL_SCHEDULER_ENABLED,
        "internal_scheduler_started": _internal_scheduler_started,
        "incoming_buffer_wait_seconds": INCOMING_BUFFER_WAIT_SECONDS,
        "incoming_buffer_typing_aware": INCOMING_BUFFER_TYPING_AWARE,
        "incoming_buffer_initial_wait_seconds": INCOMING_BUFFER_INITIAL_WAIT_SECONDS,
        "incoming_buffer_debounce_seconds": INCOMING_BUFFER_DEBOUNCE_SECONDS,
        "incoming_buffer_max_wait_seconds": INCOMING_BUFFER_MAX_WAIT_SECONDS,
        "incoming_batch_workers": len(_incoming_batch_workers),
        "pending_incoming_batches": len(pending_batches),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


@app.route("/api/webhooks/whatsapp-gateway", methods=["GET"])
@app.route("/api/webhook/whatsapp-gateway", methods=["GET"])
@app.route("/webhook/whatsapp-gateway", methods=["GET"])
@app.route("/webhooks/whatsapp", methods=["GET"])
@app.route("/webhook/whatsapp", methods=["GET"])
@app.route("/webhooks/whatsapp-gateway", methods=["GET"])
def whatsapp_gateway_webhook_health():
    return jsonify({
        "success": True,
        "message": "WhatsApp gateway webhook endpoint is active",
    })


def _resolve_session_id_from_whatsapp_jids(*jid_candidates) -> str:
    raw_candidates = [str(jid or "").strip() for jid in jid_candidates if str(jid or "").strip()]
    direct_candidates = [jid_to_session_id(jid) for jid in raw_candidates if jid_to_session_id(jid)]

    for candidate in direct_candidates:
        lead_row = get_lead_by_session(candidate)
        if lead_row:
            return candidate

    for raw_jid in raw_candidates:
        mapped = find_session_id_by_whatsapp_jid(raw_jid)
        if mapped:
            return mapped

    return direct_candidates[0] if direct_candidates else ""


def _log_whatsapp_gateway_webhook(stage: str, details: dict):
    try:
        print(f"=== WHATSAPP GATEWAY WEBHOOK {stage} START ===", flush=True)
        print(details, flush=True)
        print(f"=== WHATSAPP GATEWAY WEBHOOK {stage} END ===", flush=True)
    except Exception:
        pass


def _received_whatsapp_gateway_secret() -> str:
    for header_name in ("x-api-secret", "x-webhook-secret", "x-whatsapp-secret", "x-api-key"):
        value = (request.headers.get(header_name) or "").strip()
        if value:
            return value

    auth_header = (request.headers.get("authorization") or "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return auth_header


def _is_allowed_whatsapp_gateway_webhook_tenant(payload: dict) -> tuple[bool, str, list[str]]:
    tenant_id = extract_whatsapp_gateway_tenant_id(payload)
    allowed = sorted(allowed_whatsapp_gateway_tenant_ids())
    return is_allowed_whatsapp_gateway_tenant_id(tenant_id), tenant_id, allowed


def _ignored_tenant_response(tenant_id: str, allowed: list[str]):
    _log_whatsapp_gateway_webhook("IGNORED", {
        "path": request.path,
        "tenantId": tenant_id,
        "allowed_tenant_ids": allowed,
        "reason": "tenant_not_allowed",
    })
    return jsonify({
        "success": True,
        "ignored": True,
        "reason": "tenant_not_allowed",
        "tenantId": tenant_id,
        "allowed_tenant_ids": allowed,
    })


@app.route("/api/webhooks/whatsapp-gateway", methods=["POST"])
@app.route("/api/webhook/whatsapp-gateway", methods=["POST"])
@app.route("/webhook/whatsapp-gateway", methods=["POST"])
@app.route("/webhooks/whatsapp", methods=["POST"])
@app.route("/webhook/whatsapp", methods=["POST"])
@app.route("/webhooks/whatsapp-gateway", methods=["POST"])
@app.route("/", methods=["POST"])
def whatsapp_gateway_webhook_receive():
    if WHATSAPP_GATEWAY_API_SECRET:
        received_secret = _received_whatsapp_gateway_secret()
        if received_secret != WHATSAPP_GATEWAY_API_SECRET:
            _log_whatsapp_gateway_webhook("UNAUTHORIZED", {
                "path": request.path,
                "headers_present": sorted([
                    name
                    for name in (
                        "authorization",
                        "x-api-key",
                        "x-api-secret",
                        "x-webhook-secret",
                        "x-whatsapp-secret",
                    )
                    if request.headers.get(name)
                ]),
            })
            return jsonify({
                "success": False,
                "error": "Unauthorized webhook secret",
            }), 401

    payload = request.get_json(silent=True) or {}
    if not payload:
        return jsonify({
            "success": False,
            "error": "Empty or invalid JSON payload",
        }), 400
    _log_whatsapp_gateway_webhook("RECEIVED", {
        "path": request.path,
        "event": payload.get("event") or payload.get("type"),
        "keys": sorted(list(payload.keys()))[:30],
    })

    tenant_allowed, webhook_tenant_id, allowed_tenant_ids = _is_allowed_whatsapp_gateway_webhook_tenant(payload)
    if not tenant_allowed:
        return _ignored_tenant_response(webhook_tenant_id, allowed_tenant_ids)

    if is_whatsapp_list_event(payload):
        webhook_key = build_gateway_webhook_key(payload)
        if has_processed_webhook(webhook_key):
            return jsonify({
                "success": True,
                "ignored": True,
                "reason": "Duplicate WhatsApp list webhook already processed",
                "webhook_key": webhook_key,
            })
        try:
            result = handle_whatsapp_list_event(payload)
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400
        mark_webhook_processed(webhook_key)
        return jsonify({
            "success": True,
            "webhook_processed": True,
            "list_event_processed": True,
            **result,
        })

    if is_chat_state_gateway_event(payload):
        state_payload = extract_chat_state_for_realtime(payload)
        sid = state_payload.get("session_id")
        if sid:
            lead_row = get_lead_by_session(sid) or {}
            presence_bot_type = normalize_text(lead_row.get("bot_type") or "").lower() or "sales"
            set_customer_chat_presence(
                sid,
                presence_bot_type,
                bool(state_payload.get("composing")),
                bool(state_payload.get("recording")),
            )
            emit_realtime_event(
                "chat.typing",
                session_id=sid,
                data=state_payload,
            )
        return jsonify({
            "success": True,
            "webhook_processed": True,
            "chat_state_tracked": True,
            "session_id": state_payload.get("session_id"),
            "composing": state_payload.get("composing"),
        })

    if is_call_gateway_event(payload):
        call_payload = extract_whatsapp_gateway_call(payload)
        if call_payload.get("is_group"):
            return jsonify({
                "success": True,
                "ignored": True,
                "reason": "Group calls are not processed",
            })

        session_id = _resolve_session_id_from_whatsapp_jids(
            call_payload.get("reply_to_jid"),
            call_payload.get("remote_jid_alt"),
            call_payload.get("participant_jid_alt"),
            call_payload.get("sender_jid"),
            call_payload.get("participant_jid"),
            call_payload.get("remote_jid"),
        )
        if not session_id:
            return jsonify({
                "success": False,
                "error": "Could not determine session_id from call webhook",
            }), 400

        set_lead_whatsapp_jids(
            session_id=session_id,
            remote_jid=call_payload.get("remote_jid") or "",
            remote_jid_alt=call_payload.get("remote_jid_alt") or "",
            sender_jid=call_payload.get("sender_jid") or call_payload.get("participant_jid") or "",
            reply_to_jid=call_payload.get("reply_to_jid") or "",
            tenant_id=call_payload.get("tenant_id") or "",
        )

        call_status = normalize_text(call_payload.get("call_status") or "").lower()
        lead_row = get_lead_by_session(session_id) or {}
        bot_type = normalize_text(lead_row.get("bot_type") or "").lower() or "sales"

        if call_status not in {"timeout", "reject", "terminate"}:
            return jsonify({
                "success": True,
                "webhook_processed": True,
                "ignored": True,
                "reason": f"Call status {call_status or 'unknown'} acknowledged",
                "session_id": session_id,
            })

        callback_at = datetime.now(APP_LOCAL_TIMEZONE) + timedelta(minutes=15)
        callback_at_str = callback_at.strftime("%Y-%m-%d %H:%M:%S")
        update_promised_payment_at(session_id, callback_at_str)
        assign_tag_to_lead(
            session_id=session_id,
            tag_name="wants_human_call",
            source="auto",
            confidence=1.0,
            note=f"Call event detected with status {call_status}",
        )
        cancel_pending_followup_plans(session_id=session_id, bot_type=bot_type)
        create_followup_plan(
            session_id=session_id,
            bot_type=bot_type,
            reason="call_back_later",
            note=f"source=missed_call;status={call_status}",
            scheduled_for=callback_at_str,
            priority="high",
        )

        placeholder_text = "[Missed call]" if call_status == "timeout" else "[Call follow-up needed]"
        persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
        auto_reply_result = queue_and_dispatch_auto_reply(
            session_id=session_id,
            bot_type=bot_type,
            reply_text=_build_missed_call_reply(session_id, bot_type),
        )
        return jsonify({
            "success": True,
            "webhook_processed": True,
            "call_event_processed": True,
            "session_id": session_id,
            "call_status": call_status,
            "callback_scheduled_for": callback_at_str,
            "auto_reply": auto_reply_result,
        })

    if not is_supported_gateway_event(payload):
        _log_whatsapp_gateway_webhook("IGNORED", {
            "path": request.path,
            "event": payload.get("event") or payload.get("type"),
            "reason": "unsupported_event",
        })
        return jsonify({
            "success": True,
            "ignored": True,
            "event": payload.get("event"),
            "message": "Event acknowledged but not processed",
        })

    try:
        webhook_key = build_gateway_webhook_key(payload)
        if has_processed_webhook(webhook_key):
            return jsonify({
                "success": True,
                "ignored": True,
                "reason": "Duplicate webhook already processed",
                "webhook_key": webhook_key,
            })

        parsed = extract_whatsapp_gateway_notification(payload)
        if parsed.get("is_group"):
            mark_webhook_processed(webhook_key)
            return jsonify({
                "success": True,
                "ignored": True,
                "reason": "Group messages are not processed",
                "remoteJid": parsed.get("remote_jid"),
            })

        # Self-message guard: skip anything sent FROM the bot's own number.
        # Check parsed flag first, then fall back to raw payload fields so
        # gateways that name the field differently are also covered.
        def _raw_from_me(p: dict) -> bool:
            for key in ("fromMe", "from_me", "isFromMe", "is_from_me", "selfMessage", "self_message"):
                val = p.get(key)
                if val is None:
                    continue
                if isinstance(val, bool):
                    return val
                if isinstance(val, (int, float)):
                    return bool(val)
                if isinstance(val, str) and val.strip().lower() in {"1", "true", "yes", "y"}:
                    return True
            return False

        is_self_message = parsed.get("is_from_me") or _raw_from_me(payload)
        raw_msg = payload.get("message") if isinstance(payload.get("message"), dict) else {}
        if not is_self_message and raw_msg:
            is_self_message = _raw_from_me(raw_msg)
        # Fallback: if bot's own number is configured, compare sender JIDs against it.
        if not is_self_message and WHATSAPP_BOT_NUMBER:
            _bot_digits = "".join(c for c in WHATSAPP_BOT_NUMBER if c.isdigit())
            if _bot_digits:
                for jid_field in ("senderJid", "sender_jid", "participantJid", "participant_jid"):
                    _jid_val = str(payload.get(jid_field) or "").split("@")[0].lstrip("+").lstrip("0")
                    if _jid_val and (
                        _bot_digits.endswith(_jid_val)
                        or _jid_val.endswith(_bot_digits[-9:])
                    ):
                        is_self_message = True
                        break

        # Edited message guard: ignore edit events — they are not new messages
        if parsed.get("is_edited"):
            mark_webhook_processed(webhook_key)
            return jsonify({
                "success": True,
                "ignored": True,
                "reason": "Edited message event ignored — not a new message",
                "remoteJid": parsed.get("remote_jid"),
            })

        session_id = _resolve_session_id_from_whatsapp_jids(
            parsed.get("reply_to_jid"),
            parsed.get("remote_jid_alt"),
            parsed.get("participant_jid_alt"),
            parsed.get("sender_jid"),
            parsed.get("participant_jid"),
            parsed.get("remote_jid"),
        )
        print("=== WHATSAPP GATEWAY SESSION RESOLUTION START ===")
        print({
            "messageId": parsed.get("message_id"),
            "replyToJid": parsed.get("reply_to_jid"),
            "remoteJidAlt": parsed.get("remote_jid_alt"),
            "participantJidAlt": parsed.get("participant_jid_alt"),
            "senderJid": parsed.get("sender_jid"),
            "participantJid": parsed.get("participant_jid"),
            "remoteJid": parsed.get("remote_jid"),
            "resolved_session_id": session_id,
        })
        print("=== WHATSAPP GATEWAY SESSION RESOLUTION END ===")
        if not session_id:
            return jsonify({
                "success": False,
                "error": "Could not determine session_id from incoming gateway webhook",
            }), 400

        set_lead_whatsapp_jids(
            session_id=session_id,
            remote_jid=parsed.get("remote_jid") or "",
            remote_jid_alt=parsed.get("remote_jid_alt") or "",
            sender_jid=parsed.get("sender_jid") or parsed.get("participant_jid") or "",
            reply_to_jid=parsed.get("reply_to_jid") or "",
            tenant_id=parsed.get("tenant_id") or "",
        )
        set_lead_whatsapp_push_name(session_id, parsed.get("push_name") or "")

        user_message = parsed.get("text") or ""
        media_type = parsed.get("media_type") or ""
        media_public_url = parsed.get("media_public_url") or ""
        media_mimetype = parsed.get("media_mimetype") or ""
        transcript = parsed.get("transcript") or ""
        transcript_confidence = parsed.get("transcript_confidence")
        existing_lead = get_lead_by_session(session_id)
        existing_bot_type = existing_lead["bot_type"] if existing_lead else ""
        auto_reply_enabled = bool(existing_lead.get("auto_reply_enabled", 1)) if existing_lead else True
        bot_type = guess_bot_type_from_text(
            text=user_message,
            existing_bot_type=existing_bot_type,
        )
        is_manual_outbound = bool(is_self_message)

        if not is_manual_outbound:
            record_customer_inbound_event(
                session_id=session_id,
                event_key=webhook_key,
                provider_message_id=parsed.get("message_id") or "",
                content=user_message or _media_placeholder_text(media_type),
            )

        if is_manual_outbound:
            matched_outbound = get_outbound_message_by_provider_id(parsed.get("message_id") or "")
            if not matched_outbound:
                matched_outbound = get_recent_processing_bot_outbound(session_id, user_message)
            if matched_outbound:
                if parsed.get("message_id") and not matched_outbound.get("provider_message_id"):
                    update_outbound_status(
                        matched_outbound["id"],
                        "sent",
                        provider_message_id=parsed.get("message_id") or "",
                    )
                mark_webhook_processed(webhook_key)
                return jsonify({
                    "success": True,
                    "webhook_processed": True,
                    "ignored": True,
                    "bot_outbound_detected": True,
                    "reason": "Outgoing webhook matches a bot-sent provider message ID",
                    "outbound_id": matched_outbound.get("id"),
                    "messageId": parsed.get("message_id"),
                    "session_id": session_id,
                })

            manual_text = user_message or _media_placeholder_text(media_type)
            takeover = activate_manual_takeover(
                session_id=session_id,
                bot_type=bot_type,
                message_id=parsed.get("message_id") or "",
                message_text=manual_text,
            )
            cleared_buffer_count = clear_incoming_buffer(
                session_id,
                bot_type,
                statuses=("pending", "processing"),
            )
            cancelled_outbound_count = cancel_pending_outbound_messages(
                session_id=session_id,
                bot_type=bot_type,
            )
            cancel_pending_followup_plans(session_id=session_id, bot_type=bot_type)

            if manual_text:
                if bot_type == "support":
                    append_support_history_message(session_id, "assistant", manual_text)
                else:
                    append_sales_history_message(session_id, "assistant", manual_text)
                emit_realtime_event(
                    "message.received",
                    session_id=session_id,
                    data={
                        "role": "assistant",
                        "content": manual_text,
                        "bot_type": bot_type,
                        "source": "manual_host",
                    },
                )

            print("=== MANUAL HOST TAKEOVER ACTIVATED ===")
            print({
                "session_id": session_id,
                "bot_type": bot_type,
                "messageId": parsed.get("message_id"),
                "expires_at": takeover.get("expires_at"),
                "cleared_buffer_count": cleared_buffer_count,
                "cancelled_outbound_count": cancelled_outbound_count,
            })
            mark_webhook_processed(webhook_key)
            return jsonify({
                "success": True,
                "webhook_processed": True,
                "manual_outbound_detected": True,
                "manual_takeover_active": True,
                "manual_takeover_expires_at": takeover.get("expires_at"),
                "cleared_buffer_count": cleared_buffer_count,
                "cancelled_outbound_count": cancelled_outbound_count,
                "incoming": {
                    "remoteJid": parsed.get("remote_jid"),
                    "session_id": session_id,
                    "bot_type": bot_type,
                    "text": manual_text,
                    "messageId": parsed.get("message_id"),
                },
            })

        maybe_mark_whatsapp_inbound_read(
            session_id,
            parsed.get("message_id"),
            remote_jid=str(parsed.get("remote_jid") or ""),
        )

        active_takeover = note_customer_message_during_takeover(session_id)
        if active_takeover:
            incoming_text = user_message or _media_placeholder_text(media_type)
            if incoming_text:
                persist_incoming_message_for_live_chat(session_id, bot_type, incoming_text)
            mark_webhook_processed(webhook_key)
            return jsonify({
                "success": True,
                "webhook_processed": True,
                "ignored": True,
                "manual_takeover_active": True,
                "manual_takeover_expires_at": active_takeover.get("expires_at"),
                "reason": "Manual host takeover is active; bot auto-reply skipped",
                "incoming": {
                    "remoteJid": parsed.get("remote_jid"),
                    "session_id": session_id,
                    "bot_type": bot_type,
                    "text": incoming_text,
                    "messageId": parsed.get("message_id"),
                },
            })

        # Receiving the actual message ends the previous composing/recording
        # state. If the customer starts another fragment, the gateway will emit
        # a fresh `composing` event and the buffer will keep waiting.
        set_customer_chat_presence(session_id, bot_type, False, False)

        if media_type == "audio" and not transcript and media_public_url:
            try:
                print("=== VOICE TRANSCRIPTION ATTEMPT START ===")
                print({
                    "messageId": parsed.get("message_id"),
                    "media.publicUrl": media_public_url,
                    "media.mimetype": media_mimetype,
                })
                print("=== VOICE TRANSCRIPTION ATTEMPT END ===")
                transcript = transcribe_audio_from_public_url(
                    message_id=parsed.get("message_id") or "",
                    media_public_url=media_public_url,
                    media_mimetype=media_mimetype,
                )
                if transcript:
                    user_message = transcript
            except Exception as e:
                print("=== VOICE TRANSCRIPTION ERROR START ===")
                print({
                    "messageId": parsed.get("message_id"),
                    "media.publicUrl": media_public_url,
                    "error": str(e),
                })
                traceback.print_exc()
                print("=== VOICE TRANSCRIPTION ERROR END ===")
        elif media_type == "audio" and not transcript:
            print("=== VOICE TRANSCRIPTION SKIPPED START ===")
            print({
                "messageId": parsed.get("message_id"),
                "reason": "missing media_public_url",
                "media.publicUrl": media_public_url,
            })
            print("=== VOICE TRANSCRIPTION SKIPPED END ===")

        if not user_message:
            if media_type in {"audio", "image", "video", "document"}:
                placeholder_text = _media_placeholder_text(media_type)

                if (
                    bot_type == "sales"
                    and _looks_like_payment_proof_submission(
                        session_id,
                        user_message=placeholder_text,
                        media_type=media_type,
                    )
                ):
                    persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
                    cancel_pending_followup_plans(session_id=session_id, bot_type="sales", reason="payment_pending_followup")
                    assign_tag_to_lead(
                        session_id=session_id,
                        tag_name="payment_proof_shared",
                        source="auto",
                        confidence=1.0,
                        note="Customer shared payment proof media for verification",
                    )
                    activate_handoff(
                        session_id=session_id,
                        bot_type=bot_type,
                        reason="Payment proof media shared; verification needed",
                        trigger_category="payment_verification",
                        trigger_message=placeholder_text[:500],
                    )
                    auto_reply_result = queue_and_dispatch_auto_reply(
                        session_id=session_id,
                        bot_type=bot_type,
                        reply_text=_build_payment_proof_ack_reply(session_id, placeholder_text),
                    )
                    mark_webhook_processed(webhook_key)
                    return jsonify({
                        "success": True,
                        "webhook_processed": True,
                        "handoff_triggered": True,
                        "incoming": {
                            "event": parsed.get("event"),
                            "tenantId": parsed.get("tenant_id"),
                            "remoteJid": parsed.get("remote_jid"),
                            "session_id": session_id,
                            "bot_type": bot_type,
                            "text": placeholder_text,
                            "messageId": parsed.get("message_id"),
                            "pushName": parsed.get("push_name"),
                            "mediaType": media_type,
                            "mediaPublicUrl": media_public_url,
                        },
                        "auto_reply": auto_reply_result,
                    })

                if not auto_reply_enabled:
                    persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
                    upsert_lead(session_id, bot_type, placeholder_text, "")
                    mark_webhook_processed(webhook_key)
                    return jsonify({
                        "success": True,
                        "webhook_processed": True,
                        "ignored": True,
                        "reason": "Auto reply is disabled for this lead",
                        "incoming": {
                            "remoteJid": parsed.get("remote_jid"),
                        "session_id": session_id,
                        "bot_type": bot_type,
                        "text": placeholder_text,
                        "mediaType": media_type,
                        "mediaPublicUrl": media_public_url,
                        "messageId": parsed.get("message_id"),
                    },
                })

                if is_handoff_active(session_id):
                    persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
                    mark_webhook_processed(webhook_key)
                    return jsonify({
                        "success": True,
                        "webhook_processed": True,
                        "ignored": True,
                        "reason": "Human handoff is active; bot auto-reply skipped",
                        "incoming": {
                            "remoteJid": parsed.get("remote_jid"),
                        "session_id": session_id,
                        "bot_type": bot_type,
                        "text": placeholder_text,
                        "mediaType": media_type,
                        "mediaPublicUrl": media_public_url,
                        "messageId": parsed.get("message_id"),
                    },
                })

                persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
                media_reply = _build_media_ack_reply(session_id, bot_type, media_type)
                auto_reply_result = queue_and_dispatch_auto_reply(
                    session_id=session_id,
                    bot_type=bot_type,
                    reply_text=media_reply,
                )
                mark_webhook_processed(webhook_key)
                return jsonify({
                    "success": True,
                    "webhook_processed": True,
                    "media_acknowledged": True,
                    "incoming": {
                        "event": parsed.get("event"),
                        "tenantId": parsed.get("tenant_id"),
                        "remoteJid": parsed.get("remote_jid"),
                        "session_id": session_id,
                        "bot_type": bot_type,
                        "text": placeholder_text,
                        "messageId": parsed.get("message_id"),
                        "pushName": parsed.get("push_name"),
                        "mediaType": media_type,
                        "mediaPublicUrl": media_public_url,
                    },
                    "auto_reply": auto_reply_result,
                })

            mark_webhook_processed(webhook_key)
            return jsonify({
                "success": True,
                "ignored": True,
                "reason": "No usable incoming text/caption extracted",
            })

        if media_type == "audio" and transcript:
            vq = _classify_voice_transcript_quality(transcript, transcript_confidence)
            if vq == "unclear":
                placeholder_text = f"[Voice unclear — resend or type] {transcript}".strip()
                media_reply = _build_unclear_voice_reply(session_id, bot_type)
                voice_meta = {"voice_unclear": True, "voice_confirm_requested": False}
            elif vq == "partial":
                placeholder_text = f"[Voice — please confirm] {transcript}".strip()
                media_reply = _build_partial_voice_confirm_reply(session_id, bot_type, transcript)
                voice_meta = {"voice_unclear": False, "voice_confirm_requested": True}
            else:
                voice_meta = None

            if voice_meta is not None:
                if not auto_reply_enabled:
                    persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
                    upsert_lead(session_id, bot_type, placeholder_text, "")
                    mark_webhook_processed(webhook_key)
                    return jsonify({
                        "success": True,
                        "webhook_processed": True,
                        "ignored": True,
                        "reason": "Auto reply is disabled for this lead",
                        "incoming": {
                            "remoteJid": parsed.get("remote_jid"),
                            "session_id": session_id,
                            "bot_type": bot_type,
                            "text": placeholder_text,
                            "mediaType": media_type,
                            "mediaPublicUrl": media_public_url,
                            "messageId": parsed.get("message_id"),
                        },
                    })

                if is_handoff_active(session_id):
                    persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
                    mark_webhook_processed(webhook_key)
                    return jsonify({
                        "success": True,
                        "webhook_processed": True,
                        "ignored": True,
                        "reason": "Human handoff is active; bot auto-reply skipped",
                        "incoming": {
                            "remoteJid": parsed.get("remote_jid"),
                            "session_id": session_id,
                            "bot_type": bot_type,
                            "text": placeholder_text,
                            "mediaType": media_type,
                            "mediaPublicUrl": media_public_url,
                            "messageId": parsed.get("message_id"),
                        },
                    })

                persist_incoming_message_for_live_chat(session_id, bot_type, placeholder_text)
                auto_reply_result = queue_and_dispatch_auto_reply(
                    session_id=session_id,
                    bot_type=bot_type,
                    reply_text=media_reply,
                )
                mark_webhook_processed(webhook_key)
                return jsonify({
                    "success": True,
                    "webhook_processed": True,
                    **voice_meta,
                    "incoming": {
                        "event": parsed.get("event"),
                        "tenantId": parsed.get("tenant_id"),
                        "remoteJid": parsed.get("remote_jid"),
                        "session_id": session_id,
                        "bot_type": bot_type,
                        "text": placeholder_text,
                        "messageId": parsed.get("message_id"),
                        "pushName": parsed.get("push_name"),
                        "mediaType": media_type,
                        "mediaPublicUrl": media_public_url,
                        "transcript": transcript,
                        "transcriptConfidence": transcript_confidence,
                    },
                    "auto_reply": auto_reply_result,
                })

        if not auto_reply_enabled:
            persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
            upsert_lead(session_id, bot_type, user_message, "")
            mark_webhook_processed(webhook_key)
            return jsonify({
                "success": True,
                "webhook_processed": True,
                "ignored": True,
                "reason": "Auto reply is disabled for this lead",
                "incoming": {
                    "remoteJid": parsed.get("remote_jid"),
                    "session_id": session_id,
                    "bot_type": bot_type,
                    "text": user_message,
                    "messageId": parsed.get("message_id"),
                },
            })

        if is_handoff_active(session_id):
            persist_incoming_message_for_live_chat(session_id, bot_type, user_message)
            mark_webhook_processed(webhook_key)
            return jsonify({
                "success": True,
                "webhook_processed": True,
                "ignored": True,
                "reason": "Human handoff is active; bot auto-reply skipped",
                "incoming": {
                    "remoteJid": parsed.get("remote_jid"),
                    "session_id": session_id,
                    "bot_type": bot_type,
                    "text": user_message,
                    "messageId": parsed.get("message_id"),
                },
            })

        queue_incoming_message(
            session_id=session_id,
            bot_type=bot_type,
            content=user_message,
        )
        print("=== INCOMING MESSAGE QUEUED START ===")
        print({
            "messageId": parsed.get("message_id"),
            "media.publicUrl": media_public_url,
            "transcript": transcript,
            "queued_text": user_message,
        })
        print("=== INCOMING MESSAGE QUEUED END ===")
        ensure_incoming_batch_worker(
            session_id=session_id,
            bot_type=bot_type,
            wait_seconds=INCOMING_BUFFER_WAIT_SECONDS,
        )
        mark_webhook_processed(webhook_key)

        return jsonify({
            "success": True,
            "webhook_processed": True,
            "buffered": True,
            "incoming": {
                "event": parsed.get("event"),
                "tenantId": parsed.get("tenant_id"),
                "remoteJid": parsed.get("remote_jid"),
                "session_id": session_id,
                "bot_type": bot_type,
                "text": user_message,
                "messageId": parsed.get("message_id"),
                "pushName": parsed.get("push_name"),
                "mediaType": parsed.get("media_type"),
            },
        })

    except Exception as e:
        print("=== WHATSAPP GATEWAY WEBHOOK ERROR START ===")
        print(str(e))
        traceback.print_exc()
        print("=== WHATSAPP GATEWAY WEBHOOK ERROR END ===")

        return jsonify({
            "success": False,
            "error": str(e)
        }), 500

# ---------------------------------------------------------
# Sales bot
# ---------------------------------------------------------
@app.route("/sales/chat", methods=["POST"])
def sales_chat():
    data = request.get_json(silent=True) or {}
    session_id, user_message, error_response, status_code = validate_message_input(data)

    if error_response:
        return error_response, status_code

    try:
        result = process_bot_message(
            bot_type="sales",
            session_id=session_id,
            user_message=user_message,
        )
        return jsonify(result)

    except Exception as e:
        return jsonify({
            "success": False,
            "bot_type": "sales",
            "error": str(e)
        }), 500

# ---------------------------------------------------------
# Support bot
# ---------------------------------------------------------
@app.route("/support/chat", methods=["POST"])
def support_chat():
    data = request.get_json(silent=True) or {}
    session_id, user_message, error_response, status_code = validate_message_input(data)

    if error_response:
        return error_response, status_code

    try:
        result = process_support_message(session_id, user_message)
        return jsonify(result)

    except Exception as e:
        return jsonify({
            "success": False,
            "bot_type": "support",
            "error": str(e)
        }), 500


@app.route("/assets/<path:filename>", methods=["GET"])
def frontend_asset(filename):
    if not _frontend_is_available():
        return jsonify({"success": False, "error": "Frontend build is not available"}), 404

    response = send_from_directory(os.path.join(FRONTEND_DIST_DIR, "assets"), filename)
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@app.route("/<path:path>", methods=["GET"])
def frontend_navigation(path):
    if _frontend_is_available() and request.accept_mimetypes.accept_html:
        return _serve_frontend_index()

    return jsonify({"success": False, "error": "Not found"}), 404



if __name__ == "__main__":
    port = int(os.environ.get("PORT", APP_PORT))
    app.run(host="0.0.0.0", port=port, debug=True)
