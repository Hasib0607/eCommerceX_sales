from typing import Callable

import requests
from flask import jsonify, request

from bot.auth import require_admin_token
from bot.utils import normalize_text
from bot.working_hours import working_hours_summary
from bot.operator_dashboard import get_operator_dashboard
from bot.learning_manager import (
    get_learning_questions,
    get_learning_question_by_id,
    resolve_learning_question,
)
from bot.sales.trainer import (
    add_sales_training_data,
    get_sales_training_data,
    delete_sales_training_data,
)
from bot.support.trainer import (
    add_support_training_data,
    get_support_training_data,
    delete_support_training_data,
)
from bot.scheduler_rules import run_due_followup_scheduler
from bot.whatsapp_sender import (
    adapter_info,
    dispatch_one_outbound,
    dispatch_bulk_queued_outbound,
)
from bot.whatsapp_gateway_sessions import (
    create_gateway_session,
    get_gateway_session_status,
    logout_gateway_session,
)
from bot.handoff_rules import get_handoff_state, resolve_handoff
from bot.review_queue_manager import (
    add_review_note,
    assign_review_to_human,
    get_review_queue,
    normalize_queue_type,
    resolve_review_item,
)
from bot.lead_manager import (
    get_lead_by_session,
    set_auto_reply_enabled,
    update_promised_payment_at,
    update_irrelevant_message_state,
    update_unclear_message_streak,
    get_all_leads,
    get_leads_page,
    mark_followup_required,
    update_lead_status,
)
from bot.lead_comments_manager import add_lead_comment, list_lead_comments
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
    get_followup_plans_page,
    get_followup_plan_by_id,
    update_followup_plan_status,
    delete_followup_plan,
    mark_followup_plan_sent,
    auto_create_followup_plan_if_missing,
)
from bot.tag_manager import (
    create_tag,
    get_all_tags,
    assign_tag_to_lead,
    remove_tag_from_lead,
    get_tags_for_lead,
    get_tags_map_for_leads,
    get_tag_rows_for_lead,
    get_leads_by_tag,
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
    get_outbound_message_by_id,
    update_outbound_status,
    delete_outbound_message,
    queue_followup_to_outbound,
    queue_campaign_recipient_to_outbound,
    bulk_queue_pending_followups_to_outbound,
    bulk_queue_campaign_recipients_to_outbound,
)
from bot.auto_rules import (
    auto_detect_smart_followup_candidates,
    sync_lead_tags_from_history,
)
from bot.memory import (
    get_sales_history,
    get_sales_history_records,
    reset_sales_history,
    get_support_history,
    get_support_history_records,
    reset_support_history,
)
from bot.app_settings import (
    SALES_REPLY_ENGINES,
    get_sales_prompt_variant,
    set_sales_prompt_variant,
    get_sales_reply_engine,
    set_sales_reply_engine,
    get_whatsapp_paid_list_names,
    set_whatsapp_paid_list_names,
    get_whatsapp_partial_paid_list_names,
    set_whatsapp_partial_paid_list_names,
    get_whatsapp_gateway_tenant_id,
    set_whatsapp_gateway_tenant_id,
    whatsapp_gateway_tenant_setting_key,
)
from bot.reply_feedback_manager import (
    build_reply_feedback_context_block,
    get_reply_feedback_learning_overview,
    get_reply_feedback_for_session,
    get_reply_feedback_summary,
    list_reply_feedback_items,
    save_reply_feedback,
    update_reply_feedback_approval,
)
from bot.sales.prompt import SALES_PROMPT_PREVIEW, SALES_PROMPT_VARIANTS
from bot.sales_v2.orchestrator import is_sales_v2_ready
from bot.sales_v2.customer_tracker import (
    backfill_customer_tracking,
    customer_tracking_status,
    get_customer_state,
    refresh_customer_tracking,
)
from bot.sales_v2.whatsapp_lists import sync_whatsapp_list_snapshot
from bot.lead_memory_manager import (
    get_active_lead_memory,
    get_all_active_lead_memories,
    get_latest_lead_summary,
    get_lead_memory_summaries,
    run_lead_memory_maintenance,
)
from bot.realtime_events import emit_realtime_event, get_realtime_events
from bot.analytics_manager import (
    get_campaign_performance,
    get_conversion_by_tag,
    get_followup_performance,
    get_followup_timing_insights,
    get_lead_source_behavior,
    get_reply_source_breakdown,
    get_sales_cta_performance,
    get_sales_objection_breakdown,
    get_sales_offer_analytics,
    get_sales_stage_funnel,
    get_tag_distribution,
    get_unresolved_learning_trends,
)
from bot.knowledge_manager import (
    ALLOWED_BOT_TYPES as KNOWLEDGE_ALLOWED_BOT_TYPES,
    ALLOWED_KINDS as KNOWLEDGE_ALLOWED_KINDS,
    ALLOWED_STATUSES as KNOWLEDGE_ALLOWED_STATUSES,
    create_knowledge_item,
    delete_knowledge_item,
    get_knowledge_item_by_id,
    get_knowledge_items,
    update_knowledge_item,
)
from bot.offer_manager import get_lead_offers
from bot.sales_content_library import (
    ALLOWED_CONTENT_TYPES as SALES_CONTENT_TYPES,
    ALLOWED_STATUSES as SALES_CONTENT_STATUSES,
    create_sales_content_item,
    delete_sales_content_item,
    get_sales_content_item,
    get_sales_content_items,
    update_sales_content_item,
)


def register_admin_routes(app, generate_followup_message: Callable[[dict], str]):
    @app.route("/working-hours", methods=["GET"])
    @require_admin_token
    def working_hours_info_route():
        return jsonify({
            "success": True,
            "working_hours": working_hours_summary()
        })

    @app.route("/operator/dashboard", methods=["GET"])
    @require_admin_token
    def operator_dashboard_route():
        compact_raw = normalize_text(request.args.get("compact") or "0")
        include_previews = compact_raw not in {"1", "true", "yes"}
        dashboard = get_operator_dashboard(
            limit_recent_leads=10,
            include_previews=include_previews,
        )
        dashboard["working_hours"] = working_hours_summary()

        return jsonify({
            "success": True,
            "dashboard": dashboard
        })

    @app.route("/realtime/events", methods=["GET"])
    @require_admin_token
    def realtime_events_route():
        def parse_int(value, default):
            try:
                return int(value)
            except Exception:
                return default

        payload = get_realtime_events(
            after_id=parse_int(request.args.get("after_id"), 0),
            limit=parse_int(request.args.get("limit"), 50),
        )

        return jsonify({
            "success": True,
            "events": payload["events"],
            "next_cursor": payload["next_cursor"],
        })

    @app.route("/learning/questions", methods=["GET"])
    @require_admin_token
    def learning_questions_list_route():
        status = normalize_text(request.args.get("status") or "")
        bot_type = normalize_text(request.args.get("bot_type") or "")

        items = get_learning_questions(
            status=status if status else None,
            bot_type=bot_type if bot_type else None,
        )

        return jsonify({
            "success": True,
            "count": len(items),
            "items": items,
        })

    @app.route("/analytics/lead-source-behavior", methods=["GET"])
    @require_admin_token
    def analytics_lead_source_behavior_route():
        return jsonify({
            "success": True,
            "analytics": get_lead_source_behavior(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/tag-distribution", methods=["GET"])
    @require_admin_token
    def analytics_tag_distribution_route():
        return jsonify({
            "success": True,
            "analytics": get_tag_distribution(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/conversion-by-tag", methods=["GET"])
    @require_admin_token
    def analytics_conversion_by_tag_route():
        return jsonify({
            "success": True,
            "analytics": get_conversion_by_tag(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/followup-performance", methods=["GET"])
    @require_admin_token
    def analytics_followup_performance_route():
        return jsonify({
            "success": True,
            "analytics": get_followup_performance(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/reply-source-breakdown", methods=["GET"])
    @require_admin_token
    def analytics_reply_source_breakdown_route():
        return jsonify({
            "success": True,
            "analytics": get_reply_source_breakdown(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/campaign-performance", methods=["GET"])
    @require_admin_token
    def analytics_campaign_performance_route():
        return jsonify({
            "success": True,
            "analytics": get_campaign_performance(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/unresolved-learning-trends", methods=["GET"])
    @require_admin_token
    def analytics_unresolved_learning_trends_route():
        return jsonify({
            "success": True,
            "analytics": get_unresolved_learning_trends(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/sales-stage-funnel", methods=["GET"])
    @require_admin_token
    def analytics_sales_stage_funnel_route():
        return jsonify({
            "success": True,
            "analytics": get_sales_stage_funnel(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/sales-objection-breakdown", methods=["GET"])
    @require_admin_token
    def analytics_sales_objection_breakdown_route():
        return jsonify({
            "success": True,
            "analytics": get_sales_objection_breakdown(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/sales-cta-performance", methods=["GET"])
    @require_admin_token
    def analytics_sales_cta_performance_route():
        return jsonify({
            "success": True,
            "analytics": get_sales_cta_performance(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/sales-offer-analytics", methods=["GET"])
    @require_admin_token
    def analytics_sales_offer_analytics_route():
        return jsonify({
            "success": True,
            "analytics": get_sales_offer_analytics(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/analytics/followup-timing-insights", methods=["GET"])
    @require_admin_token
    def analytics_followup_timing_insights_route():
        return jsonify({
            "success": True,
            "analytics": get_followup_timing_insights(
                date_from=request.args.get("date_from"),
                date_to=request.args.get("date_to"),
            ),
        })

    @app.route("/knowledge/items", methods=["GET"])
    @require_admin_token
    def knowledge_items_route():
        payload, status_code = get_knowledge_items(
            bot_type=request.args.get("bot_type"),
            kind=request.args.get("kind"),
            status=request.args.get("status"),
            search=request.args.get("search"),
            page=request.args.get("page", 1),
            limit=request.args.get("limit", 25),
        )
        return jsonify(payload), status_code

    @app.route("/knowledge/items", methods=["POST"])
    @require_admin_token
    def knowledge_items_create_route():
        data = request.get_json(silent=True) or {}
        payload, status_code = create_knowledge_item(
            bot_type=data.get("bot_type") or "",
            kind=data.get("kind") or "",
            status=data.get("status") or "active",
            title=data.get("title"),
            content=data.get("content") or "",
        )
        return jsonify(payload), status_code

    @app.route("/knowledge/items/<int:item_id>", methods=["GET"])
    @require_admin_token
    def knowledge_item_detail_route(item_id):
        payload, status_code = get_knowledge_item_by_id(item_id)
        return jsonify(payload), status_code

    @app.route("/knowledge/items/<int:item_id>", methods=["PATCH"])
    @require_admin_token
    def knowledge_item_update_route(item_id):
        data = request.get_json(silent=True) or {}
        payload, status_code = update_knowledge_item(
            item_id,
            title=data["title"] if "title" in data else None,
            content=data["content"] if "content" in data else None,
            status=data["status"] if "status" in data else None,
        )
        return jsonify(payload), status_code

    @app.route("/knowledge/items/<int:item_id>", methods=["DELETE"])
    @require_admin_token
    def knowledge_item_delete_route(item_id):
        payload, status_code = delete_knowledge_item(item_id)
        return jsonify(payload), status_code

    @app.route("/sales/content-types", methods=["GET"])
    @require_admin_token
    def sales_content_types_route():
        return jsonify({
            "success": True,
            "content_types": sorted(SALES_CONTENT_TYPES),
            "statuses": sorted(SALES_CONTENT_STATUSES),
        })

    @app.route("/sales/content-items", methods=["GET"])
    @require_admin_token
    def sales_content_items_route():
        items = get_sales_content_items(
            content_type=request.args.get("content_type") or "",
            feature_tag=request.args.get("feature_tag") or "",
            objection_type=request.args.get("objection_type") or "",
            status=request.args.get("status") or "active",
            limit=int(request.args.get("limit") or 100),
        )
        return jsonify({
            "success": True,
            "count": len(items),
            "items": items,
        })

    @app.route("/sales/content-items", methods=["POST"])
    @require_admin_token
    def sales_content_create_route():
        data = request.get_json(silent=True) or {}
        try:
            item_id = create_sales_content_item(data)
            return jsonify({
                "success": True,
                "id": item_id,
                "item": get_sales_content_item(item_id),
            })
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400

    @app.route("/sales/content-items/<int:item_id>", methods=["GET"])
    @require_admin_token
    def sales_content_detail_route(item_id):
        item = get_sales_content_item(item_id)
        if not item:
            return jsonify({"success": False, "error": "Content item not found"}), 404
        return jsonify({"success": True, "item": item})

    @app.route("/sales/content-items/<int:item_id>", methods=["PATCH"])
    @require_admin_token
    def sales_content_update_route(item_id):
        data = request.get_json(silent=True) or {}
        try:
            updated = update_sales_content_item(item_id, data)
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400
        if not updated:
            return jsonify({"success": False, "error": "No content item updated"}), 404
        return jsonify({"success": True, "item": get_sales_content_item(item_id)})

    @app.route("/sales/content-items/<int:item_id>", methods=["DELETE"])
    @require_admin_token
    def sales_content_delete_route(item_id):
        deleted = delete_sales_content_item(item_id)
        if not deleted:
            return jsonify({"success": False, "error": "Content item not found"}), 404
        return jsonify({"success": True})

    @app.route("/learning/questions/<int:question_id>", methods=["GET"])
    @require_admin_token
    def learning_question_detail_route(question_id):
        item = get_learning_question_by_id(question_id)

        if not item:
            return jsonify({
                "success": False,
                "error": "Learning question not found"
            }), 404

        return jsonify({
            "success": True,
            "item": item,
        })

    @app.route("/learning/questions/<int:question_id>/resolve", methods=["POST"])
    @require_admin_token
    def resolve_learning_question_route(question_id):
        item = get_learning_question_by_id(question_id)
        if not item:
            return jsonify({
                "success": False,
                "error": "Learning question not found"
            }), 404

        data = request.get_json(silent=True) or {}
        manual_answer = normalize_text(data.get("manual_answer") or "")
        training_content = normalize_text(data.get("training_content") or "")
        add_to_training = bool(data.get("add_to_training", True))

        if not manual_answer:
            return jsonify({
                "success": False,
                "error": "manual_answer is required"
            }), 400

        if not training_content:
            training_content = f"প্রশ্ন: {item['user_message']}\nউত্তর: {manual_answer}"

        try:
            updated = resolve_learning_question(
                question_id=question_id,
                manual_answer=manual_answer,
                training_content=training_content if add_to_training else "",
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        if not updated:
            return jsonify({
                "success": False,
                "error": "Learning question could not be resolved"
            }), 400

        if add_to_training:
            if item["bot_type"] == "sales":
                add_sales_training_data(training_content)
            else:
                add_support_training_data(training_content)

        outbound_id = None
        dispatch_result = None
        session_id = normalize_text(item.get("session_id") or "")
        bot_type = normalize_text(item.get("bot_type") or "sales")
        if session_id and manual_answer:
            try:
                outbound_id = queue_outbound_message(
                    session_id=session_id,
                    bot_type=bot_type,
                    source_type="manual",
                    message_type="text",
                    message_text=manual_answer,
                )
                dispatch_result = dispatch_one_outbound(outbound_id)
            except Exception as exc:
                dispatch_result = {"success": False, "error": str(exc)}

        return jsonify({
            "success": True,
            "message": f"Learning question {question_id} resolved successfully",
            "added_to_training": add_to_training,
            "outbound_id": outbound_id,
            "dispatch_result": dispatch_result,
        })

    @app.route("/scheduler/followups/run", methods=["POST"])
    @require_admin_token
    def scheduler_run_followups_route():
        data = request.get_json(silent=True) or {}

        dispatch_immediately = bool(data.get("dispatch_immediately", False))
        limit = data.get("limit", 50)

        try:
            limit = int(limit)
        except Exception:
            return jsonify({
                "success": False,
                "error": "limit must be an integer"
            }), 400

        if limit <= 0:
            return jsonify({
                "success": False,
                "error": "limit must be greater than 0"
            }), 400

        results = run_due_followup_scheduler(
            dispatch_immediately=dispatch_immediately,
            limit=limit,
        )

        success_count = 0
        for item in results:
            dispatch_result = item.get("dispatch_result")
            if dispatch_result is None or dispatch_result.get("success"):
                success_count += 1

            if item.get("plan_id"):
                plan = get_followup_plan_by_id(int(item["plan_id"]))
                emit_realtime_event(
                    "followup.updated",
                    session_id=item.get("session_id"),
                    data={"plan": plan},
                )

        return jsonify({
            "success": True,
            "processed_count": len(results),
            "success_count": success_count,
            "results": results
        })

    @app.route("/whatsapp-adapter/info", methods=["GET"])
    @require_admin_token
    def whatsapp_adapter_info_route():
        return jsonify({
            "success": True,
            "adapter": adapter_info()
        })

    @app.route("/api/whatsapp-gateway/tenant", methods=["GET"])
    @app.route("/whatsapp-gateway/tenant", methods=["GET"])
    @require_admin_token
    def whatsapp_gateway_tenant_get_route():
        return jsonify({
            "success": True,
            "tenant_id": get_whatsapp_gateway_tenant_id(),
            "setting_key": whatsapp_gateway_tenant_setting_key(),
        })

    @app.route("/api/whatsapp-gateway/tenant", methods=["POST"])
    @app.route("/whatsapp-gateway/tenant", methods=["POST"])
    @require_admin_token
    def whatsapp_gateway_tenant_set_route():
        data = request.get_json(silent=True) or {}
        tenant_id = normalize_text(
            data.get("tenant_id")
            or data.get("tenantId")
            or data.get("gateway_tenant_id")
            or ""
        )
        if not tenant_id:
            return jsonify({
                "success": False,
                "error": "tenant_id is required",
            }), 400
        try:
            saved = set_whatsapp_gateway_tenant_id(tenant_id)
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 400
        return jsonify({
            "success": True,
            "tenant_id": saved,
            "setting_key": whatsapp_gateway_tenant_setting_key(),
        })

    @app.route("/whatsapp-gateway/sessions/<tenant_id>/status", methods=["GET"])
    @require_admin_token
    def whatsapp_gateway_session_status_route(tenant_id):
        tenant_id = normalize_text(tenant_id)
        if not tenant_id:
            return jsonify({"success": False, "error": "tenant_id is required."}), 400
        try:
            payload = get_gateway_session_status(tenant_id)
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 503
        except requests.RequestException as exc:
            return jsonify({
                "success": False,
                "error": f"Gateway status request failed: {exc}",
            }), 502

        return jsonify({"success": True, "gateway": payload})

    @app.route("/whatsapp-gateway/sessions/<tenant_id>/reset", methods=["POST"])
    @require_admin_token
    def whatsapp_gateway_session_reset_route(tenant_id):
        tenant_id = normalize_text(tenant_id)
        if not tenant_id:
            return jsonify({"success": False, "error": "tenant_id is required."}), 400
        try:
            try:
                logout_gateway_session(tenant_id)
            except requests.RequestException:
                pass
            payload = create_gateway_session(tenant_id, force_new=True)
        except ValueError as exc:
            return jsonify({"success": False, "error": str(exc)}), 503
        except requests.RequestException as exc:
            return jsonify({
                "success": False,
                "error": f"Gateway reset request failed: {exc}",
            }), 502

        return jsonify({
            "success": True,
            "message": f"Gateway session reset started for tenant '{tenant_id}'.",
            "gateway": payload,
        })

    @app.route("/dispatch/outbound/<int:outbound_id>", methods=["POST"])
    @require_admin_token
    def dispatch_one_outbound_route(outbound_id):
        result = dispatch_one_outbound(outbound_id)
        status_code = 200 if result.get("success") else 400
        return jsonify(result), status_code

    @app.route("/dispatch/outbound/bulk", methods=["POST"])
    @require_admin_token
    def dispatch_bulk_outbound_route():
        data = request.get_json(silent=True) or {}
        limit_raw = data.get("limit", 20)

        try:
            limit = int(limit_raw)
        except Exception:
            return jsonify({
                "success": False,
                "error": "limit must be an integer"
            }), 400

        if limit <= 0:
            return jsonify({
                "success": False,
                "error": "limit must be greater than 0"
            }), 400

        results = dispatch_bulk_queued_outbound(limit=limit)

        success_count = sum(1 for item in results if item.get("success"))
        failed_count = len(results) - success_count

        return jsonify({
            "success": True,
            "processed_count": len(results),
            "success_count": success_count,
            "failed_count": failed_count,
            "results": results
        })

    @app.route("/handoff/<session_id>", methods=["GET"])
    @require_admin_token
    def handoff_status_route(session_id):
        row = get_handoff_state(session_id)

        if not row:
            return jsonify({
                "success": True,
                "session_id": session_id,
                "handoff": None
            })

        return jsonify({
            "success": True,
            "session_id": session_id,
            "handoff": row
        })

    @app.route("/handoff/<session_id>/resolve", methods=["POST"])
    @require_admin_token
    def resolve_handoff_route(session_id):
        updated = resolve_handoff(session_id)

        if not updated:
            return jsonify({
                "success": False,
                "error": "No active handoff row found for this session"
            }), 404

        handoff = get_handoff_state(session_id)
        emit_realtime_event(
            "handoff.updated",
            session_id=session_id,
            data={"handoff": handoff},
        )

        return jsonify({
            "success": True,
            "message": f"Handoff resolved for session '{session_id}'",
            "session_id": session_id,
            "handoff": handoff,
        })

    @app.route("/sessions/<session_id>/auto-reply", methods=["POST"])
    @require_admin_token
    def update_auto_reply_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        data = request.get_json(silent=True) or {}
        enabled = bool(data.get("enabled", True))

        updated = set_auto_reply_enabled(session_id, 1 if enabled else 0)
        if not updated:
            return jsonify({
                "success": False,
                "error": "Could not update auto reply state"
            }), 400

        refreshed = get_lead_by_session(session_id)
        emit_realtime_event(
            "lead.updated",
            session_id=session_id,
            data={
                "auto_reply_enabled": refreshed.get("auto_reply_enabled", 1),
                "lead": refreshed,
            },
        )

        return jsonify({
            "success": True,
            "session_id": session_id,
            "auto_reply_enabled": bool(refreshed.get("auto_reply_enabled", 1)),
            "lead": refreshed,
        })

    @app.route("/handoff/<session_id>/assign-bot", methods=["POST"])
    @require_admin_token
    def assign_bot_again_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        resolve_handoff(session_id)
        set_auto_reply_enabled(session_id, 1)
        update_irrelevant_message_state(
            session_id=session_id,
            irrelevant_message_streak=0,
            last_relevance_status="relevant",
        )
        update_unclear_message_streak(
            session_id=session_id,
            unclear_message_streak=0,
        )
        remove_tag_from_lead(session_id, "irrelevant_chat", source="manual")
        remove_tag_from_lead(session_id, "abused_chat", source="manual")

        refreshed = get_lead_by_session(session_id)
        handoff = get_handoff_state(session_id)
        emit_realtime_event(
            "lead.updated",
            session_id=session_id,
            data={"lead": refreshed},
        )
        emit_realtime_event(
            "handoff.updated",
            session_id=session_id,
            data={"handoff": handoff},
        )

        return jsonify({
            "success": True,
            "message": f"Bot auto reply re-assigned for session '{session_id}'",
            "session_id": session_id,
            "lead": refreshed,
            "handoff": handoff,
        })

    @app.route("/review/handoffs", methods=["GET"])
    @require_admin_token
    def review_handoffs_route():
        payload = get_review_queue(
            "handoff",
            page=request.args.get("page", 1),
            limit=request.args.get("limit", 25),
        )

        return jsonify({
            "success": True,
            "items": payload["items"],
            "pagination": payload["pagination"],
        })

    @app.route("/review/abusive", methods=["GET"])
    @require_admin_token
    def review_abusive_route():
        payload = get_review_queue(
            "abusive",
            page=request.args.get("page", 1),
            limit=request.args.get("limit", 25),
        )

        return jsonify({
            "success": True,
            "items": payload["items"],
            "pagination": payload["pagination"],
        })

    @app.route("/review/manual", methods=["GET"])
    @require_admin_token
    def review_manual_route():
        payload = get_review_queue(
            "manual",
            page=request.args.get("page", 1),
            limit=request.args.get("limit", 25),
        )

        return jsonify({
            "success": True,
            "items": payload["items"],
            "pagination": payload["pagination"],
        })

    @app.route("/review/unclear", methods=["GET"])
    @require_admin_token
    def review_unclear_route():
        payload = get_review_queue(
            "unclear",
            page=request.args.get("page", 1),
            limit=request.args.get("limit", 25),
        )

        return jsonify({
            "success": True,
            "items": payload["items"],
            "pagination": payload["pagination"],
        })

    @app.route("/review/dropped", methods=["GET"])
    @require_admin_token
    def review_dropped_route():
        payload = get_review_queue(
            "dropped",
            page=request.args.get("page", 1),
            limit=request.args.get("limit", 25),
        )

        return jsonify({
            "success": True,
            "items": payload["items"],
            "pagination": payload["pagination"],
        })

    @app.route("/review/<session_id>/assign-human", methods=["POST"])
    @require_admin_token
    def review_assign_human_route(session_id):
        data = request.get_json(silent=True) or {}
        assigned_to = normalize_text(data.get("assigned_to") or "")
        queue_type = normalize_queue_type(data.get("queue_type"))

        if not assigned_to:
            return jsonify({
                "success": False,
                "error": "assigned_to is required"
            }), 400

        try:
            payload = assign_review_to_human(
                session_id=session_id,
                assigned_to=assigned_to,
                queue_type=queue_type,
            )
        except LookupError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 404
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        emit_realtime_event(
            "lead.updated",
            session_id=session_id,
            data={"lead": payload["lead"]},
        )
        emit_realtime_event(
            "handoff.updated",
            session_id=session_id,
            data={"handoff": payload["handoff"]},
        )

        return jsonify({
            "success": True,
            "message": "Assigned to human successfully",
            **payload,
        })

    @app.route("/review/<session_id>/disable-bot", methods=["POST"])
    @require_admin_token
    def review_disable_bot_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        set_auto_reply_enabled(session_id, 0)
        refreshed = get_lead_by_session(session_id)
        emit_realtime_event(
            "lead.updated",
            session_id=session_id,
            data={"auto_reply_enabled": 0, "lead": refreshed},
        )

        return jsonify({
            "success": True,
            "message": "Bot disabled successfully",
            "session_id": session_id,
            "auto_reply_enabled": 0,
            "lead": refreshed,
        })

    @app.route("/review/<session_id>/enable-bot", methods=["POST"])
    @require_admin_token
    def review_enable_bot_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        set_auto_reply_enabled(session_id, 1)
        refreshed = get_lead_by_session(session_id)
        emit_realtime_event(
            "lead.updated",
            session_id=session_id,
            data={"auto_reply_enabled": 1, "lead": refreshed},
        )

        return jsonify({
            "success": True,
            "message": "Bot enabled successfully",
            "session_id": session_id,
            "auto_reply_enabled": 1,
            "lead": refreshed,
        })

    @app.route("/review/<session_id>/resolve", methods=["POST"])
    @require_admin_token
    def review_resolve_route(session_id):
        data = request.get_json(silent=True) or {}
        note = normalize_text(data.get("note") or "")
        queue_type = normalize_queue_type(data.get("queue_type"))

        try:
            payload = resolve_review_item(
                session_id=session_id,
                note=note,
                queue_type=queue_type,
            )
        except LookupError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 404

        emit_realtime_event(
            "handoff.updated",
            session_id=session_id,
            data={"handoff": payload["handoff"]},
        )

        return jsonify({
            "success": True,
            "message": "Review item resolved",
            **payload,
        })

    @app.route("/review/<session_id>/note", methods=["POST"])
    @require_admin_token
    def review_note_route(session_id):
        data = request.get_json(silent=True) or {}
        note = normalize_text(data.get("note") or "")
        queue_type = normalize_queue_type(data.get("queue_type"))

        if not note:
            return jsonify({
                "success": False,
                "error": "note is required"
            }), 400

        try:
            payload = add_review_note(
                session_id=session_id,
                note=note,
                queue_type=queue_type,
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        return jsonify({
            "success": True,
            "message": "Note added successfully",
            **payload,
        })

    @app.route("/leads", methods=["GET"])
    @require_admin_token
    def leads_list():
        def parse_int(value, default):
            try:
                return int(value)
            except Exception:
                return default

        follow_up_required_raw = normalize_text(request.args.get("follow_up_required") or "")
        follow_up_required = None
        if follow_up_required_raw in {"0", "1"}:
            follow_up_required = int(follow_up_required_raw)

        payload = get_leads_page(
            page=parse_int(request.args.get("page"), 1),
            limit=parse_int(request.args.get("limit"), 25),
            status=request.args.get("status") or "",
            bot_type=request.args.get("bot_type") or "",
            tag=request.args.get("tag") or "",
            search=request.args.get("search") or "",
            follow_up_required=follow_up_required,
            sales_stage=request.args.get("sales_stage") or "",
            lead_temperature=request.args.get("lead_temperature") or "",
            last_objection=request.args.get("last_objection") or "",
            sort_by=request.args.get("sort_by") or "",
        )

        session_ids = [item["session_id"] for item in payload["items"]]
        tags_map = get_tags_map_for_leads(session_ids)

        enriched = []
        for lead in payload["items"]:
            lead["tags"] = tags_map.get(lead["session_id"], [])
            lead["customer_tracking"] = get_customer_state(lead["session_id"])
            if lead.get("handoff_status") == "active":
                handoff = get_handoff_state(lead["session_id"])
                lead["handoff_priority"] = (handoff or {}).get("priority")
            else:
                lead["handoff_priority"] = ""
            enriched.append(lead)

        return jsonify({
            "success": True,
            "leads": enriched,
            "pagination": payload["pagination"],
            "filters": payload["filters"],
        })

    @app.route("/leads/<session_id>", methods=["GET"])
    @require_admin_token
    def lead_detail_route(session_id):
        lead = get_lead_by_session(session_id)

        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        compact_raw = normalize_text(request.args.get("compact") or "0")
        compact = compact_raw in {"1", "true", "yes"}

        lead["tags"] = get_tags_for_lead(session_id)
        lead["customer_tracking"] = get_customer_state(session_id)
        lead["offers"] = get_lead_offers(session_id, bot_type=lead.get("bot_type") or "sales", limit=25)
        lead["comments"] = list_lead_comments(session_id, limit=50)
        handoff = get_handoff_state(session_id)
        if handoff:
            lead["handoff_priority"] = handoff.get("priority") or ""
        else:
            lead["handoff_priority"] = ""

        if compact:
            lead = {
                "id": lead.get("id"),
                "session_id": lead.get("session_id"),
                "bot_type": lead.get("bot_type"),
                "status": lead.get("status"),
                "first_seen": lead.get("first_seen"),
                "last_seen": lead.get("last_seen"),
                "last_user_message": lead.get("last_user_message"),
                "last_bot_reply": lead.get("last_bot_reply"),
                "last_interaction_type": lead.get("last_interaction_type"),
                "promised_payment_at": lead.get("promised_payment_at"),
                "chat_summary": lead.get("chat_summary"),
                "follow_up_required": lead.get("follow_up_required"),
                "auto_reply_enabled": lead.get("auto_reply_enabled"),
                "sales_stage": lead.get("sales_stage"),
                "lead_score": lead.get("lead_score"),
                "lead_temperature": lead.get("lead_temperature"),
                "last_intent": lead.get("last_intent"),
                "last_objection": lead.get("last_objection"),
                "next_best_action": lead.get("next_best_action"),
                "recommended_close_style": lead.get("recommended_close_style"),
                "suggested_package": lead.get("suggested_package"),
                "package_confidence": lead.get("package_confidence"),
                "team_size": lead.get("team_size"),
                "payment_gateway_needed": lead.get("payment_gateway_needed"),
                "courier_needed": lead.get("courier_needed"),
                "growth_intent": lead.get("growth_intent"),
                "intent_signals": lead.get("intent_signals"),
                "tags": lead.get("tags", []),
                "customer_tracking": lead.get("customer_tracking", {}),
                "offers": lead.get("offers", []),
                "comments": lead.get("comments", []),
                "handoff_priority": lead.get("handoff_priority"),
            }

        return jsonify({
            "success": True,
            "session_id": session_id,
            "lead": lead,
            "handoff": handoff,
        })

    @app.route("/leads/<session_id>/comments", methods=["GET"])
    @require_admin_token
    def lead_comments_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        limit = max(min(int(request.args.get("limit") or 100), 300), 1)
        return jsonify({
            "success": True,
            "session_id": session_id,
            "comments": list_lead_comments(session_id, limit=limit),
        })

    @app.route("/leads/<session_id>/comments", methods=["POST"])
    @require_admin_token
    def add_lead_comment_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        data = request.get_json(silent=True) or {}
        comment = normalize_text(data.get("comment") or "")
        if not comment:
            return jsonify({
                "success": False,
                "error": "comment is required"
            }), 400

        try:
            created = add_lead_comment(
                session_id=session_id,
                comment=comment,
                created_by_uid=data.get("created_by_uid") or "",
                created_by_name=data.get("created_by_name") or "",
                created_by_role=data.get("created_by_role") or "",
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        emit_realtime_event(
            "lead.comment_added",
            session_id=session_id,
            data={"comment": created},
        )

        return jsonify({
            "success": True,
            "message": "Lead comment added successfully",
            "session_id": session_id,
            "comment": created,
            "comments": list_lead_comments(session_id, limit=100),
        })

    @app.route("/leads/<session_id>/offers", methods=["GET"])
    @require_admin_token
    def lead_offers_route(session_id):
        bot_type = normalize_text(request.args.get("bot_type") or "sales").lower() or "sales"
        limit = max(min(int(request.args.get("limit") or 50), 100), 1)
        return jsonify({
            "success": True,
            "session_id": session_id,
            "bot_type": bot_type,
            "offers": get_lead_offers(session_id, bot_type=bot_type, limit=limit),
        })

    @app.route("/leads/<session_id>/history", methods=["GET"])
    @require_admin_token
    def lead_history_route(session_id):
        lead = get_lead_by_session(session_id)

        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        bot_type = (lead.get("bot_type") or "sales").strip().lower()
        include_meta = normalize_text(request.args.get("include_meta") or "")
        limit = max(min(int(request.args.get("limit") or 20), 100), 1)
        before_id_raw = normalize_text(request.args.get("before_id") or "")
        before_id = int(before_id_raw) if before_id_raw.isdigit() else None
        history = (
            get_support_history_records(session_id, limit=limit + 1, before_id=before_id)
            if bot_type == "support" and include_meta in {"1", "true", "yes"}
            else get_support_history(session_id)
            if bot_type == "support"
            else get_sales_history_records(session_id, limit=limit + 1, before_id=before_id)
            if include_meta in {"1", "true", "yes"}
            else get_sales_history(session_id)
        )
        has_more = False
        oldest_message_id = None

        if include_meta in {"1", "true", "yes"}:
            has_more = len(history) > limit
            if has_more:
                history = history[1:]
            oldest_message_id = history[0]["id"] if history else None

        return jsonify({
            "success": True,
            "session_id": session_id,
            "bot_type": bot_type,
            "history": history,
            "feedback": get_reply_feedback_for_session(session_id, bot_type),
            "pagination": {
                "limit": limit,
                "before_id": before_id,
                "has_more": has_more,
                "oldest_message_id": oldest_message_id,
            },
        })

    @app.route("/leads/<session_id>/status", methods=["POST"])
    @require_admin_token
    def update_lead_status_route(session_id):
        data = request.get_json(silent=True) or {}
        status = normalize_text(data.get("status") or "")

        allowed_statuses = {"new", "active", "cold", "converted"}

        if status not in allowed_statuses:
            return jsonify({
                "success": False,
                "error": "Invalid status"
            }), 400

        updated = update_lead_status(session_id, status)

        if not updated:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        refreshed = get_lead_by_session(session_id)
        emit_realtime_event(
            "lead.updated",
            session_id=session_id,
            data={"lead": refreshed},
        )

        return jsonify({
            "success": True,
            "message": f"Lead '{session_id}' status updated to '{status}'"
        })

    @app.route("/leads/<session_id>/promised-payment", methods=["POST"])
    @require_admin_token
    def update_promised_payment_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        data = request.get_json(silent=True) or {}
        promised_payment_at = normalize_text(data.get("promised_payment_at") or "")

        updated = update_promised_payment_at(
            session_id,
            promised_payment_at or None,
        )

        if not updated:
            return jsonify({
                "success": False,
                "error": "Could not update promised payment time"
            }), 400

        refreshed = get_lead_by_session(session_id)
        emit_realtime_event(
            "lead.updated",
            session_id=session_id,
            data={
                "promised_payment_at": refreshed.get("promised_payment_at"),
                "lead": refreshed,
            },
        )

        return jsonify({
            "success": True,
            "session_id": session_id,
            "promised_payment_at": refreshed.get("promised_payment_at"),
            "lead": refreshed,
        })

    @app.route("/leads/<session_id>/followup-debug", methods=["GET"])
    @require_admin_token
    def lead_followup_debug_route(session_id):
        lead = get_lead_by_session(session_id)

        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        plans = get_followup_plans(session_id=session_id)
        scenario_plans = [
            plan for plan in plans
            if (plan.get("reason") or "").strip().lower() == "scenario_followup"
        ]

        return jsonify({
            "success": True,
            "session_id": session_id,
            "lead": lead,
            "tag_rows": get_tag_rows_for_lead(session_id),
            "lead_memory": get_active_lead_memory(session_id, lead["bot_type"]),
            "lead_memory_summary": get_latest_lead_summary(session_id, lead["bot_type"]),
            "followup_debug": {
                "interaction_type": lead.get("last_interaction_type"),
                "promised_payment_at": lead.get("promised_payment_at"),
                "chat_summary": lead.get("chat_summary"),
                "auto_reply_enabled": lead.get("auto_reply_enabled"),
                "irrelevant_message_streak": lead.get("irrelevant_message_streak"),
                "last_relevance_status": lead.get("last_relevance_status"),
                "follow_up_required": lead.get("follow_up_required"),
                "scenario_followup_plan_count": len(scenario_plans),
                "scenario_followup_plans": scenario_plans,
                "all_followup_plans": plans,
            }
        })

    @app.route("/lead-memory", methods=["GET"])
    @require_admin_token
    def lead_memory_list_route():
        bot_type = normalize_text(request.args.get("bot_type") or "")
        items = get_all_active_lead_memories(bot_type=bot_type or None)

        return jsonify({
            "success": True,
            "count": len(items),
            "items": items,
        })

    @app.route("/lead-memory/<session_id>", methods=["GET"])
    @require_admin_token
    def lead_memory_detail_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        bot_type = lead["bot_type"]
        return jsonify({
            "success": True,
            "session_id": session_id,
            "active_memory": get_active_lead_memory(session_id, bot_type),
            "latest_summary": get_latest_lead_summary(session_id, bot_type),
            "all_summaries": get_lead_memory_summaries(session_id=session_id, bot_type=bot_type),
        })

    @app.route("/lead-memory/maintenance/run", methods=["POST"])
    @require_admin_token
    def lead_memory_maintenance_route():
        data = request.get_json(silent=True) or {}
        limit_raw = data.get("limit", 200)

        try:
            limit = int(limit_raw)
        except Exception:
            return jsonify({
                "success": False,
                "error": "limit must be an integer"
            }), 400

        if limit <= 0:
            return jsonify({
                "success": False,
                "error": "limit must be greater than 0"
            }), 400

        result = run_lead_memory_maintenance(limit=limit)

        return jsonify({
            "success": True,
            **result,
        })

    @app.route("/tags", methods=["GET"])
    @require_admin_token
    def tags_list():
        return jsonify({
            "success": True,
            "tags": get_all_tags()
        })

    @app.route("/tags", methods=["POST"])
    @require_admin_token
    def create_tag_route():
        data = request.get_json(silent=True) or {}
        name = normalize_text(data.get("name") or "")
        description = normalize_text(data.get("description") or "")

        if not name:
            return jsonify({
                "success": False,
                "error": "Tag name is required"
            }), 400

        try:
            tag = create_tag(name, description)
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        return jsonify({
            "success": True,
            "tag": tag
        })

    @app.route("/leads/<session_id>/tags", methods=["GET"])
    @require_admin_token
    def lead_tags_list(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        return jsonify({
            "success": True,
            "session_id": session_id,
            "tags": get_tags_for_lead(session_id),
            "tag_rows": get_tag_rows_for_lead(session_id),
            "chat_summary": lead.get("chat_summary"),
        })

    @app.route("/leads/<session_id>/tags", methods=["POST"])
    @require_admin_token
    def assign_tag_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        data = request.get_json(silent=True) or {}
        tag_name = normalize_text(data.get("tag_name") or "")
        note = normalize_text(data.get("note") or "Manual tag update")

        if not tag_name:
            return jsonify({
                "success": False,
                "error": "tag_name is required"
            }), 400

        try:
            assign_tag_to_lead(
                session_id=session_id,
                tag_name=tag_name,
                source="manual",
                confidence=1.0,
                note=note,
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        tags = get_tags_for_lead(session_id)
        tag_rows = get_tag_rows_for_lead(session_id)
        emit_realtime_event(
            "lead.tags.updated",
            session_id=session_id,
            data={
                "tags": tags,
                "tag_rows": tag_rows,
                "chat_summary": lead.get("chat_summary"),
            },
        )

        return jsonify({
            "success": True,
            "message": f"Tag '{tag_name}' assigned to lead '{session_id}'",
            "tags": tags,
            "tag_rows": tag_rows,
        })

    @app.route("/leads/<session_id>/tags/<tag_name>", methods=["DELETE"])
    @require_admin_token
    def remove_tag_route(session_id, tag_name):
        removed = remove_tag_from_lead(session_id, tag_name, source="manual")

        if not removed:
            return jsonify({
                "success": False,
                "error": "Tag mapping not found"
            }), 404

        refreshed_lead = get_lead_by_session(session_id) or {}
        tags = get_tags_for_lead(session_id)
        tag_rows = get_tag_rows_for_lead(session_id)
        emit_realtime_event(
            "lead.tags.updated",
            session_id=session_id,
            data={
                "tags": tags,
                "tag_rows": tag_rows,
                "chat_summary": refreshed_lead.get("chat_summary"),
            },
        )

        return jsonify({
            "success": True,
            "message": f"Tag '{tag_name}' removed from lead '{session_id}'",
            "tags": tags,
            "tag_rows": tag_rows,
        })

    @app.route("/leads/<session_id>/tags/refresh", methods=["POST"])
    @require_admin_token
    def refresh_lead_tags_route(session_id):
        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        result = sync_lead_tags_from_history(
            session_id=session_id,
            bot_type=lead["bot_type"],
        )

        refreshed_lead = get_lead_by_session(session_id)
        emit_realtime_event(
            "lead.tags.updated",
            session_id=session_id,
            data={
                "tags": result["final_tags"],
                "tag_rows": result["tag_rows"],
                "chat_summary": result["chat_summary"],
            },
        )

        return jsonify({
            "success": True,
            "session_id": session_id,
            "chat_summary": result["chat_summary"],
            "auto_tags": result["auto_tags"],
            "manual_tags": result["manual_tags"],
            "suppressed_auto_tags": result.get("suppressed_auto_tags", []),
            "final_tags": result["final_tags"],
            "tag_rows": result["tag_rows"],
            "lead": refreshed_lead,
        })

    @app.route("/tags/<tag_name>/leads", methods=["GET"])
    @require_admin_token
    def leads_by_tag_route(tag_name):
        leads = get_leads_by_tag(tag_name)

        for lead in leads:
            lead["tags"] = get_tags_for_lead(lead["session_id"])

        return jsonify({
            "success": True,
            "tag_name": tag_name.lower(),
            "leads": leads
        })

    @app.route("/campaigns/types", methods=["GET"])
    @require_admin_token
    def campaign_types_route():
        return jsonify({
            "success": True,
            "campaign_types": sorted(list(ALLOWED_CAMPAIGN_TYPES)),
            "campaign_statuses": ["draft", "queued", "sent", "cancelled"]
        })

    @app.route("/campaigns", methods=["GET"])
    @require_admin_token
    def campaigns_list_route():
        return jsonify({
            "success": True,
            "campaigns": get_all_campaigns()
        })

    @app.route("/campaigns", methods=["POST"])
    @require_admin_token
    def create_campaign_route():
        data = request.get_json(silent=True) or {}

        name = normalize_text(data.get("name") or "")
        bot_type = normalize_text(data.get("bot_type") or "")
        target_tag = normalize_text(data.get("target_tag") or "")
        campaign_type = normalize_text(data.get("campaign_type") or "")
        message_text = normalize_text(data.get("message_text") or "")
        image_url = normalize_text(data.get("image_url") or "")

        try:
            campaign_id = create_campaign(
                name=name,
                bot_type=bot_type,
                target_tag=target_tag,
                campaign_type=campaign_type,
                message_text=message_text,
                image_url=image_url,
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        return jsonify({
            "success": True,
            "campaign_id": campaign_id,
            "message": "Campaign created successfully"
        })

    @app.route("/promotions/tag-send", methods=["POST"])
    @require_admin_token
    def send_tag_promotion_route():
        data = request.get_json(silent=True) or {}

        name = normalize_text(data.get("name") or "Tag Promotion")
        bot_type = normalize_text(data.get("bot_type") or "sales")
        target_tag = normalize_text(data.get("target_tag") or "")
        campaign_type = normalize_text(data.get("campaign_type") or "text")
        message_text = normalize_text(data.get("message_text") or "")
        image_url = normalize_text(data.get("image_url") or "")
        dispatch_immediately = bool(data.get("dispatch_immediately", True))

        try:
            campaign_id = create_campaign(
                name=name,
                bot_type=bot_type,
                target_tag=target_tag,
                campaign_type=campaign_type,
                message_text=message_text,
                image_url=image_url,
            )

            recipient_count = queue_campaign_recipients(campaign_id)
            outbound_created = bulk_queue_campaign_recipients_to_outbound(campaign_id)

            dispatch_results = []
            if dispatch_immediately:
                for outbound_id in outbound_created:
                    dispatch_results.append(dispatch_one_outbound(outbound_id))

            return jsonify({
                "success": True,
                "campaign_id": campaign_id,
                "recipient_count": recipient_count,
                "outbound_created_count": len(outbound_created),
                "dispatch_immediately": dispatch_immediately,
                "dispatch_results": dispatch_results,
            })
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

    @app.route("/campaigns/<int:campaign_id>", methods=["GET"])
    @require_admin_token
    def campaign_detail_route(campaign_id):
        campaign = get_campaign_by_id(campaign_id)

        if not campaign:
            return jsonify({
                "success": False,
                "error": "Campaign not found"
            }), 404

        return jsonify({
            "success": True,
            "campaign": campaign
        })

    @app.route("/campaigns/<int:campaign_id>/status", methods=["POST"])
    @require_admin_token
    def update_campaign_status_route(campaign_id):
        data = request.get_json(silent=True) or {}
        status = normalize_text(data.get("status") or "")

        try:
            updated = update_campaign_status(campaign_id, status)
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        if not updated:
            return jsonify({
                "success": False,
                "error": "Campaign not found"
            }), 404

        return jsonify({
            "success": True,
            "message": f"Campaign {campaign_id} status updated to '{status}'"
        })

    @app.route("/campaigns/<int:campaign_id>/queue", methods=["POST"])
    @require_admin_token
    def queue_campaign_route(campaign_id):
        try:
            count = queue_campaign_recipients(campaign_id)
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 404

        return jsonify({
            "success": True,
            "message": f"Campaign {campaign_id} queued successfully",
            "recipient_count": count
        })

    @app.route("/campaigns/<int:campaign_id>/recipients", methods=["GET"])
    @require_admin_token
    def campaign_recipients_route(campaign_id):
        campaign = get_campaign_by_id(campaign_id)
        if not campaign:
            return jsonify({
                "success": False,
                "error": "Campaign not found"
            }), 404

        return jsonify({
            "success": True,
            "campaign": campaign,
            "recipients": get_campaign_recipients(campaign_id)
        })

    @app.route("/campaign-recipients/<int:recipient_id>/sent", methods=["POST"])
    @require_admin_token
    def campaign_recipient_sent_route(recipient_id):
        updated = mark_campaign_recipient_sent(recipient_id)

        if not updated:
            return jsonify({
                "success": False,
                "error": "Campaign recipient not found"
            }), 404

        return jsonify({
            "success": True,
            "message": f"Campaign recipient {recipient_id} marked as sent"
        })

    @app.route("/outbound/types", methods=["GET"])
    @require_admin_token
    def outbound_types_route():
        return jsonify({
            "success": True,
            "source_types": sorted(list(ALLOWED_SOURCE_TYPES)),
            "message_types": sorted(list(ALLOWED_MESSAGE_TYPES)),
            "statuses": sorted(list(ALLOWED_OUTBOUND_STATUSES)),
        })

    @app.route("/outbound", methods=["GET"])
    @require_admin_token
    def outbound_list_route():
        status = normalize_text(request.args.get("status") or "")
        source_type = normalize_text(request.args.get("source_type") or "")
        session_id = normalize_text(request.args.get("session_id") or "")

        items = get_outbound_messages(
            status=status if status else None,
            source_type=source_type if source_type else None,
            session_id=session_id if session_id else None,
        )

        return jsonify({
            "success": True,
            "outbound_messages": items
        })

    @app.route("/outbound", methods=["POST"])
    @require_admin_token
    def queue_manual_outbound_route():
        data = request.get_json(silent=True) or {}

        session_id = normalize_text(data.get("session_id") or "")
        bot_type = normalize_text(data.get("bot_type") or "")
        source_type = normalize_text(data.get("source_type") or "manual")
        message_type = normalize_text(data.get("message_type") or "text")
        message_text = normalize_text(data.get("message_text") or "")
        image_url = normalize_text(data.get("image_url") or "")
        scheduled_for = normalize_text(data.get("scheduled_for") or "")
        gateway_tenant_id = normalize_text(
            data.get("gateway_tenant_id")
            or data.get("tenant_id")
            or data.get("tenantId")
            or ""
        )

        try:
            outbound_id = queue_outbound_message(
                session_id=session_id,
                bot_type=bot_type,
                source_type=source_type,
                message_type=message_type,
                message_text=message_text,
                image_url=image_url,
                scheduled_for=scheduled_for or None,
                gateway_tenant_id=gateway_tenant_id,
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        return jsonify({
            "success": True,
            "outbound_id": outbound_id,
            "message": "Outbound message queued successfully"
        })

    @app.route("/outbound/<int:outbound_id>", methods=["GET"])
    @require_admin_token
    def outbound_detail_route(outbound_id):
        item = get_outbound_message_by_id(outbound_id)

        if not item:
            return jsonify({
                "success": False,
                "error": "Outbound message not found"
            }), 404

        return jsonify({
            "success": True,
            "outbound_message": item
        })

    @app.route("/outbound/<int:outbound_id>/status", methods=["POST"])
    @require_admin_token
    def outbound_status_update_route(outbound_id):
        data = request.get_json(silent=True) or {}

        status = normalize_text(data.get("status") or "")
        provider_message_id = normalize_text(data.get("provider_message_id") or "")
        error_message = normalize_text(data.get("error_message") or "")

        try:
            updated = update_outbound_status(
                outbound_id=outbound_id,
                status=status,
                provider_message_id=provider_message_id,
                error_message=error_message,
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        if not updated:
            return jsonify({
                "success": False,
                "error": "Outbound message not found"
            }), 404

        return jsonify({
            "success": True,
            "message": f"Outbound message {outbound_id} updated to '{status}'"
        })

    @app.route("/outbound/<int:outbound_id>", methods=["DELETE"])
    @require_admin_token
    def delete_outbound_route(outbound_id):
        deleted = delete_outbound_message(outbound_id)

        if not deleted:
            return jsonify({
                "success": False,
                "error": "Outbound message not found"
            }), 404

        return jsonify({
            "success": True,
            "message": f"Outbound message {outbound_id} deleted successfully"
        })

    @app.route("/outbound/from-followup/<int:followup_id>", methods=["POST"])
    @require_admin_token
    def queue_followup_outbound_route(followup_id):
        try:
            outbound_id = queue_followup_to_outbound(followup_id)
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        return jsonify({
            "success": True,
            "outbound_id": outbound_id,
            "message": f"Follow-up {followup_id} queued into outbound dispatcher"
        })

    @app.route("/outbound/from-campaign-recipient/<int:recipient_id>", methods=["POST"])
    @require_admin_token
    def queue_campaign_recipient_outbound_route(recipient_id):
        try:
            outbound_id = queue_campaign_recipient_to_outbound(recipient_id)
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        return jsonify({
            "success": True,
            "outbound_id": outbound_id,
            "message": f"Campaign recipient {recipient_id} queued into outbound dispatcher"
        })

    @app.route("/outbound/bulk/from-followups", methods=["POST"])
    @require_admin_token
    def bulk_queue_followups_route():
        created = bulk_queue_pending_followups_to_outbound()

        return jsonify({
            "success": True,
            "created_count": len(created),
            "created": created
        })

    @app.route("/outbound/bulk/from-campaign/<int:campaign_id>", methods=["POST"])
    @require_admin_token
    def bulk_queue_campaign_route(campaign_id):
        created = bulk_queue_campaign_recipients_to_outbound(campaign_id)

        return jsonify({
            "success": True,
            "created_count": len(created),
            "created": created
        })

    @app.route("/followups", methods=["GET"])
    @require_admin_token
    def followups_list():
        return jsonify({
            "success": True,
            "followups": get_pending_followups()
        })

    @app.route("/followups/create", methods=["POST"])
    @require_admin_token
    def create_followup_route():
        data = request.get_json(silent=True) or {}
        session_id = normalize_text(data.get("session_id") or "")

        if not session_id:
            return jsonify({
                "success": False,
                "error": "session_id is required"
            }), 400

        lead = get_lead_by_session(session_id)

        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        follow_up_message = generate_followup_message(lead)

        create_followup(session_id, lead["bot_type"], follow_up_message)
        mark_followup_required(session_id, 1)

        return jsonify({
            "success": True,
            "message": "Follow-up created successfully",
            "follow_up_message": follow_up_message
        })

    @app.route("/followups/<int:followup_id>/sent", methods=["POST"])
    @require_admin_token
    def mark_followup_sent_route(followup_id):
        updated = mark_followup_sent(followup_id)

        if not updated:
            return jsonify({
                "success": False,
                "error": "Follow-up not found"
            }), 404

        return jsonify({
            "success": True,
            "message": f"Follow-up {followup_id} marked as sent"
        })

    @app.route("/followup-plans/reasons", methods=["GET"])
    @require_admin_token
    def followup_plan_reasons():
        return jsonify({
            "success": True,
            "reasons": sorted(list(ALLOWED_REASONS)),
            "priorities": sorted(list(ALLOWED_PRIORITIES))
        })

    @app.route("/followup-plans", methods=["GET"])
    @require_admin_token
    def followup_plans_list():
        def parse_int(value, default):
            try:
                return int(value)
            except Exception:
                return default

        status = normalize_text(request.args.get("status") or "")
        session_id = normalize_text(request.args.get("session_id") or "")

        payload = get_followup_plans_page(
            page=parse_int(request.args.get("page"), 1),
            limit=parse_int(request.args.get("limit"), 25),
            status=status if status else None,
            session_id=session_id if session_id else None,
        )

        return jsonify({
            "success": True,
            "plans": payload["plans"],
            "pagination": payload["pagination"],
            "filters": payload["filters"],
        })

    @app.route("/followup-plans", methods=["POST"])
    @require_admin_token
    def create_followup_plan_route():
        data = request.get_json(silent=True) or {}

        session_id = normalize_text(data.get("session_id") or "")
        reason = normalize_text(data.get("reason") or "")
        note = normalize_text(data.get("note") or "")
        scheduled_for = normalize_text(data.get("scheduled_for") or "")
        priority = normalize_text(data.get("priority") or "normal")

        if not session_id:
            return jsonify({
                "success": False,
                "error": "session_id is required"
            }), 400

        lead = get_lead_by_session(session_id)
        if not lead:
            return jsonify({
                "success": False,
                "error": "Lead not found"
            }), 404

        try:
            plan_id = create_followup_plan(
                session_id=session_id,
                bot_type=lead["bot_type"],
                reason=reason,
                note=note,
                scheduled_for=scheduled_for or None,
                priority=priority or "normal",
            )
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        mark_followup_required(session_id, 1)
        plan = get_followup_plan_by_id(plan_id)
        emit_realtime_event(
            "followup.updated",
            session_id=session_id,
            data={"plan": plan},
        )

        return jsonify({
            "success": True,
            "message": "Follow-up plan created successfully",
            "plan_id": plan_id
        })

    @app.route("/followup-plans/<int:plan_id>", methods=["GET"])
    @require_admin_token
    def followup_plan_detail(plan_id):
        plan = get_followup_plan_by_id(plan_id)

        if not plan:
            return jsonify({
                "success": False,
                "error": "Follow-up plan not found"
            }), 404

        return jsonify({
            "success": True,
            "plan": plan
        })

    @app.route("/followup-plans/<int:plan_id>/status", methods=["POST"])
    @require_admin_token
    def update_followup_plan_status_route(plan_id):
        data = request.get_json(silent=True) or {}
        status = normalize_text(data.get("status") or "")

        try:
            updated = update_followup_plan_status(plan_id, status)
        except ValueError as e:
            return jsonify({
                "success": False,
                "error": str(e)
            }), 400

        if not updated:
            return jsonify({
                "success": False,
                "error": "Follow-up plan not found"
            }), 404

        plan = get_followup_plan_by_id(plan_id)
        emit_realtime_event(
            "followup.updated",
            session_id=plan.get("session_id") if plan else None,
            data={"plan": plan},
        )

        return jsonify({
            "success": True,
            "message": f"Follow-up plan {plan_id} updated to '{status}'"
        })

    @app.route("/followup-plans/<int:plan_id>/mark-sent", methods=["POST"])
    @require_admin_token
    def mark_followup_plan_sent_route(plan_id):
        updated = mark_followup_plan_sent(plan_id)

        if not updated:
            return jsonify({
                "success": False,
                "error": "Follow-up plan not found"
            }), 404

        plan = get_followup_plan_by_id(plan_id)
        emit_realtime_event(
            "followup.updated",
            session_id=plan.get("session_id") if plan else None,
            data={"plan": plan},
        )

        return jsonify({
            "success": True,
            "message": f"Follow-up plan {plan_id} marked as sent"
        })

    @app.route("/followup-plans/<int:plan_id>", methods=["DELETE"])
    @require_admin_token
    def delete_followup_plan_route(plan_id):
        plan = get_followup_plan_by_id(plan_id)
        deleted = delete_followup_plan(plan_id)

        if not deleted:
            return jsonify({
                "success": False,
                "error": "Follow-up plan not found"
            }), 404

        emit_realtime_event(
            "followup.updated",
            session_id=plan.get("session_id") if plan else None,
            data={
                "plan": {
                    "id": plan_id,
                    "status": "deleted",
                    "session_id": plan.get("session_id") if plan else None,
                }
            },
        )

        return jsonify({
            "success": True,
            "message": f"Follow-up plan {plan_id} deleted successfully"
        })

    @app.route("/followup-plans/auto-detect", methods=["POST"])
    @require_admin_token
    def auto_detect_followup_candidates():
        leads = get_all_leads()
        created = []

        for lead in leads:
            session_id = lead["session_id"]
            bot_type = lead["bot_type"]
            status = lead["status"]

            if bot_type == "sales" and status == "converted":
                continue

            if status == "new":
                plan_id = auto_create_followup_plan_if_missing(
                    session_id=session_id,
                    bot_type=bot_type,
                    reason="first_message_only",
                    note="Auto-detected: first interaction only",
                    scheduled_for=None,
                    priority="normal",
                )
                if plan_id:
                    mark_followup_required(session_id, 1)
                    created.append({
                        "plan_id": plan_id,
                        "session_id": session_id,
                        "reason": "first_message_only",
                    })

        return jsonify({
            "success": True,
            "created_count": len(created),
            "created": created
        })

    @app.route("/followup-plans/auto-detect-smart", methods=["POST"])
    @require_admin_token
    def auto_detect_smart_followup_route():
        created = auto_detect_smart_followup_candidates()

        for item in created:
            mark_followup_required(item["session_id"], 1)

        return jsonify({
            "success": True,
            "created_count": len(created),
            "created": created
        })

    @app.route("/sales/train", methods=["POST"])
    @require_admin_token
    def sales_train():
        data = request.get_json(silent=True) or {}
        content = normalize_text(data.get("content") or "")

        if not content:
            return jsonify({
                "success": False,
                "error": "Training content is required"
            }), 400

        add_sales_training_data(content)

        return jsonify({
            "success": True,
            "message": "Sales knowledge updated successfully"
        })

    @app.route("/sales/training", methods=["GET"])
    @require_admin_token
    def sales_training_list():
        items = get_sales_training_data()

        return jsonify({
            "success": True,
            "count": len(items),
            "items": items
        })

    @app.route("/sales/training/<int:training_id>", methods=["DELETE"])
    @require_admin_token
    def sales_training_delete(training_id):
        deleted = delete_sales_training_data(training_id)

        if not deleted:
            return jsonify({
                "success": False,
                "error": "Sales training entry not found"
            }), 404

        return jsonify({
            "success": True,
            "message": f"Sales training entry {training_id} deleted successfully"
        })

    @app.route("/sales/history/<session_id>", methods=["GET"])
    @require_admin_token
    def sales_history(session_id):
        include_meta = normalize_text(request.args.get("include_meta") or "")
        history = (
            get_sales_history_records(session_id)
            if include_meta in {"1", "true", "yes"}
            else get_sales_history(session_id)
        )
        return jsonify({
            "success": True,
            "session_id": session_id,
            "history": history,
            "feedback": get_reply_feedback_for_session(session_id, "sales"),
        })

    @app.route("/sales/prompt-variant", methods=["GET"])
    @require_admin_token
    def sales_prompt_variant_get():
        active_variant = get_sales_prompt_variant()
        return jsonify({
            "success": True,
            "active_variant": active_variant,
            "variants": sorted(SALES_PROMPT_VARIANTS.keys()),
        })

    @app.route("/sales/prompt-variant", methods=["POST"])
    @require_admin_token
    def sales_prompt_variant_set():
        data = request.get_json(silent=True) or {}
        variant = normalize_text(data.get("variant") or "").lower()

        if variant not in SALES_PROMPT_VARIANTS:
            return jsonify({
                "success": False,
                "error": "Invalid variant",
                "allowed_variants": sorted(SALES_PROMPT_VARIANTS.keys()),
            }), 400

        saved_variant = set_sales_prompt_variant(variant)
        return jsonify({
            "success": True,
            "active_variant": saved_variant,
        })

    @app.route("/api/sales/reply-engine", methods=["GET"])
    @app.route("/sales/reply-engine", methods=["GET"])
    @require_admin_token
    def sales_reply_engine_get():
        return jsonify({
            "success": True,
            "active_engine": get_sales_reply_engine(),
            "engines": sorted(SALES_REPLY_ENGINES),
            "dispatcher_enabled": True,
            "v2_ready": is_sales_v2_ready(),
        })

    @app.route("/api/sales/reply-engine", methods=["POST"])
    @app.route("/sales/reply-engine", methods=["POST"])
    @require_admin_token
    def sales_reply_engine_set():
        data = request.get_json(silent=True) or {}
        engine = normalize_text(data.get("engine") or "").lower()

        if engine not in SALES_REPLY_ENGINES:
            return jsonify({
                "success": False,
                "error": "Invalid sales reply engine",
                "allowed_engines": sorted(SALES_REPLY_ENGINES),
            }), 400

        return jsonify({
            "success": True,
            "active_engine": set_sales_reply_engine(engine),
            "dispatcher_enabled": True,
            "v2_ready": is_sales_v2_ready(),
        })

    @app.route("/api/sales/v2/customer-tracking/status", methods=["GET"])
    @app.route("/sales/v2/customer-tracking/status", methods=["GET"])
    @require_admin_token
    def sales_v2_customer_tracking_status():
        return jsonify({
            "success": True,
            "status": customer_tracking_status(),
        })

    @app.route("/sales/v2/customer-tracking/<session_id>", methods=["GET"])
    @require_admin_token
    def sales_v2_customer_tracking_detail(session_id):
        return jsonify({
            "success": True,
            "session_id": session_id,
            "customer_tracking": get_customer_state(session_id),
        })

    @app.route("/sales/v2/customer-tracking/<session_id>/refresh", methods=["POST"])
    @require_admin_token
    def sales_v2_customer_tracking_refresh(session_id):
        return jsonify({
            "success": True,
            "session_id": session_id,
            "customer_tracking": refresh_customer_tracking(session_id),
        })

    @app.route("/sales/v2/customer-tracking/backfill", methods=["POST"])
    @require_admin_token
    def sales_v2_customer_tracking_backfill():
        data = request.get_json(silent=True) or {}
        limit = data.get("limit", 500)
        return jsonify({
            "success": True,
            "result": backfill_customer_tracking(limit=limit),
        })

    @app.route("/sales/v2/list-aliases", methods=["GET"])
    @require_admin_token
    def sales_v2_list_aliases_get():
        return jsonify({
            "success": True,
            "paid_list_names": get_whatsapp_paid_list_names(),
            "partial_paid_list_names": get_whatsapp_partial_paid_list_names(),
        })

    @app.route("/sales/v2/list-aliases", methods=["POST"])
    @require_admin_token
    def sales_v2_list_aliases_set():
        data = request.get_json(silent=True) or {}
        paid = data.get("paid_list_names")
        partial = data.get("partial_paid_list_names")
        if paid is not None:
            set_whatsapp_paid_list_names(paid)
        if partial is not None:
            set_whatsapp_partial_paid_list_names(partial)
        return jsonify({
            "success": True,
            "paid_list_names": get_whatsapp_paid_list_names(),
            "partial_paid_list_names": get_whatsapp_partial_paid_list_names(),
        })

    @app.route("/sales/v2/whatsapp-lists/sync", methods=["POST"])
    @require_admin_token
    def sales_v2_whatsapp_lists_sync():
        data = request.get_json(silent=True) or {}
        return jsonify({
            "success": True,
            "result": sync_whatsapp_list_snapshot(data),
        })

    @app.route("/sales/prompt-preview", methods=["GET"])
    @require_admin_token
    def sales_prompt_preview():
        variant = normalize_text(request.args.get("variant") or get_sales_prompt_variant()).lower()
        preview = SALES_PROMPT_PREVIEW.get(variant) or SALES_PROMPT_PREVIEW["default"]
        return jsonify({
            "success": True,
            "variant": variant if variant in SALES_PROMPT_PREVIEW else "default",
            "preview": preview,
        })

    @app.route("/messages/<int:message_id>/feedback", methods=["POST"])
    @require_admin_token
    def message_feedback_set(message_id):
        data = request.get_json(silent=True) or {}
        payload, status_code = save_reply_feedback(
            message_id=message_id,
            verdict=data.get("verdict") or "",
            note=data.get("note") or "",
            preferred_reply=data.get("preferred_reply") or "",
            wrong_intent_key=data.get("wrong_intent_key") or "",
            corrected_intent_key=data.get("corrected_intent_key") or "",
            wrong_topic_key=data.get("wrong_topic_key") or "",
            corrected_topic_key=data.get("corrected_topic_key") or "",
            feedback_use_mode=data.get("feedback_use_mode") or "",
        )
        return jsonify(payload), status_code

    @app.route("/feedback/replies/<session_id>", methods=["GET"])
    @require_admin_token
    def reply_feedback_session(session_id):
        bot_type = normalize_text(request.args.get("bot_type") or "")
        return jsonify({
            "success": True,
            "session_id": session_id,
            "bot_type": bot_type or None,
            "items": get_reply_feedback_for_session(session_id, bot_type),
        })

    @app.route("/feedback/replies", methods=["GET"])
    @require_admin_token
    def reply_feedback_list():
        bot_type = normalize_text(request.args.get("bot_type") or "")
        verdict = normalize_text(request.args.get("verdict") or "")
        intent_key = normalize_text(request.args.get("intent_key") or "")
        has_preferred_reply = normalize_text(request.args.get("has_preferred_reply") or "")
        approval_status = normalize_text(request.args.get("approval_status") or "")
        limit = request.args.get("limit") or "30"
        items = list_reply_feedback_items(
            bot_type=bot_type,
            verdict=verdict,
            intent_key=intent_key,
            has_preferred_reply=has_preferred_reply,
            approval_status=approval_status,
            limit=int(limit) if str(limit).isdigit() else 30,
        )
        return jsonify({
            "success": True,
            "count": len(items),
            "items": items,
        })

    @app.route("/feedback/replies/<int:feedback_id>/approval", methods=["POST"])
    @require_admin_token
    def reply_feedback_approval_update(feedback_id):
        data = request.get_json(silent=True) or {}
        payload, status_code = update_reply_feedback_approval(
            feedback_id=feedback_id,
            approval_status=data.get("approval_status") or "",
            approved_by=data.get("approved_by") or "",
            approval_note=data.get("approval_note") or "",
        )
        return jsonify(payload), status_code

    @app.route("/analytics/prompt-variant-feedback", methods=["GET"])
    @require_admin_token
    def prompt_variant_feedback_analytics():
        bot_type = normalize_text(request.args.get("bot_type") or "sales") or "sales"
        return jsonify({
            "success": True,
            "bot_type": bot_type,
            "analytics": get_reply_feedback_summary(bot_type),
        })

    @app.route("/analytics/reply-feedback-learning", methods=["GET"])
    @require_admin_token
    def reply_feedback_learning_analytics():
        bot_type = normalize_text(request.args.get("bot_type") or "sales") or "sales"
        return jsonify({
            "success": True,
            "bot_type": bot_type,
            "analytics": get_reply_feedback_learning_overview(bot_type),
        })

    @app.route("/sales/reset", methods=["POST"])
    @require_admin_token
    def sales_reset():
        data = request.get_json(silent=True) or {}
        session_id = normalize_text(data.get("session_id") or "")

        if not session_id:
            return jsonify({
                "success": False,
                "error": "session_id is required"
            }), 400

        reset_sales_history(session_id)

        return jsonify({
            "success": True,
            "message": f"Sales session '{session_id}' reset successfully"
        })

    @app.route("/support/train", methods=["POST"])
    @require_admin_token
    def support_train():
        data = request.get_json(silent=True) or {}
        content = normalize_text(data.get("content") or "")

        if not content:
            return jsonify({
                "success": False,
                "error": "Training content is required"
            }), 400

        add_support_training_data(content)

        return jsonify({
            "success": True,
            "message": "Support knowledge updated successfully"
        })

    @app.route("/support/training", methods=["GET"])
    @require_admin_token
    def support_training_list():
        items = get_support_training_data()

        return jsonify({
            "success": True,
            "count": len(items),
            "items": items
        })

    @app.route("/support/training/<int:training_id>", methods=["DELETE"])
    @require_admin_token
    def support_training_delete(training_id):
        deleted = delete_support_training_data(training_id)

        if not deleted:
            return jsonify({
                "success": False,
                "error": "Support training entry not found"
            }), 404

        return jsonify({
            "success": True,
            "message": f"Support training entry {training_id} deleted successfully"
        })

    @app.route("/support/history/<session_id>", methods=["GET"])
    @require_admin_token
    def support_history(session_id):
        include_meta = normalize_text(request.args.get("include_meta") or "")
        history = (
            get_support_history_records(session_id)
            if include_meta in {"1", "true", "yes"}
            else get_support_history(session_id)
        )
        return jsonify({
            "success": True,
            "session_id": session_id,
            "history": history,
            "feedback": get_reply_feedback_for_session(session_id, "support"),
        })

    @app.route("/support/reset", methods=["POST"])
    @require_admin_token
    def support_reset():
        data = request.get_json(silent=True) or {}
        session_id = normalize_text(data.get("session_id") or "")

        if not session_id:
            return jsonify({
                "success": False,
                "error": "session_id is required"
            }), 400

        reset_support_history(session_id)

        return jsonify({
            "success": True,
            "message": f"Support session '{session_id}' reset successfully"
        })
