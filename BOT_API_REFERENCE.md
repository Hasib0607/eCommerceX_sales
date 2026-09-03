# WhatsApp Bot API Reference

This file documents the current Python bot APIs only.

Base URL:
- Bot service base URL, for example `http://localhost:<port>`

Auth:
- Protected routes require header `X-Admin-Token: <token>`
- Public routes: `/`, `/sales/chat`, `/support/chat`, `/webhooks/whatsapp-gateway`

Common conventions:
- Success format:
```json
{
  "success": true
}
```
- Error format:
```json
{
  "success": false,
  "error": "Message here"
}
```
- Validation/business errors usually return `400`
- Not found usually returns `404`
- Unauthorized returns `401`
- Pagination:
  - Not implemented yet on bot list APIs
- Date format:
  - Current responses use string timestamps like `YYYY-MM-DD HH:MM:SS`
  - These are not timezone-tagged in the payload

## 1. Auth / Session

Current bot status:
- No bot-native login API
- No logout API
- No refresh token API
- No role/permission API
- No current-user API
- React auth callback is currently handled outside the bot layer

Protected-route auth:
- Token format:
  - Static admin token string
- Sent in:
  - `X-Admin-Token` header
- Expiry behavior:
  - No expiry behavior in bot code; token stays valid until server config changes
- Unauthorized response:
```json
{
  "success": false,
  "error": "Unauthorized"
}
```

## 2. Dashboard

### GET /operator/dashboard
- Method: `GET`
- Auth required: `Yes`
- Query params:
  - `compact`
    - `1`, `true`, `yes` returns summary-only payload without preview lists
- Request body: none
- Response JSON sample:
```json
{
  "success": true,
  "dashboard": {
    "summary": {
      "total_leads": 120,
      "new_leads": 25,
      "active_leads": 48,
      "cold_leads": 30,
      "converted_leads": 17,
      "queued_outbound": 8,
      "failed_outbound": 1,
      "sent_outbound": 92,
      "active_handoffs": 4,
      "open_learning_questions": 6,
      "due_followup_plans": 9,
      "unscheduled_followup_plans": 3
    },
    "recent_leads": [],
    "learning_questions_preview": [],
    "due_followup_plans_preview": [],
    "unscheduled_followup_plans_preview": [],
    "working_hours": {
      "timezone": "Asia/Dhaka",
      "local_time": "2026-03-30 12:30:00",
      "is_within_working_hours": true
    }
  }
}
```
- Compact response sample:
```json
{
  "success": true,
  "dashboard": {
    "summary": {
      "total_leads": 120,
      "new_leads": 25,
      "active_leads": 48,
      "cold_leads": 30,
      "converted_leads": 17,
      "queued_outbound": 8,
      "failed_outbound": 1,
      "sent_outbound": 92,
      "active_handoffs": 4,
      "open_learning_questions": 6,
      "due_followup_plans": 1,
      "unscheduled_followup_plans": 1
    },
    "working_hours": {
      "timezone": "Asia/Dhaka",
      "local_time": "2026-03-30 12:30:00",
      "is_within_working_hours": true
    }
  }
}
```
- Error JSON sample:
```json
{
  "success": false,
  "error": "Unauthorized"
}
```
- Pagination structure:
  - None
- Enum/status values:
  - Lead statuses inside summary: `new`, `active`, `cold`, `converted`

### GET /working-hours
- Method: `GET`
- Auth required: `Yes`
- Query params: none
- Request body: none
- Response JSON sample:
```json
{
  "success": true,
  "working_hours": {
    "timezone": "Asia/Dhaka",
    "local_time": "2026-03-30 12:30:00",
    "is_within_working_hours": true
  }
}
```
- Error JSON sample:
```json
{
  "success": false,
  "error": "Unauthorized"
}
```

Current gaps:
- No date-range dashboard filter
- No chart/trend API
- No paginated recent-leads preview

## 3. Lead Inbox / CRM

### GET /leads
- Method: `GET`
- Auth required: `Yes`
- Query params:
  - `page`
  - `limit` max `100`
  - `status`
  - `bot_type`
  - `tag`
  - `search`
  - `follow_up_required` as `0` or `1`
- Request body: none
- Response JSON sample:
```json
{
  "success": true,
  "leads": [
    {
      "id": 15,
      "session_id": "8801XXXXXXXXX",
      "bot_type": "sales",
      "status": "active",
      "first_seen": "2026-03-29 10:11:12",
      "last_seen": "2026-03-30 11:05:22",
      "last_user_message": "price koto",
      "last_bot_reply": "Apni chaile...",
      "follow_up_required": 1,
      "last_interaction_type": "pricing",
      "promised_payment_at": null,
      "chat_summary": "Interested in pricing",
      "auto_reply_enabled": 1,
      "irrelevant_message_streak": 0,
      "last_relevance_status": "relevant",
      "unclear_message_streak": 0,
      "tags": ["interested", "pricing"]
    }
  ],
  "pagination": {
    "page": 1,
    "limit": 25,
    "total": 120,
    "total_pages": 5,
    "has_next": true,
    "has_prev": false
  },
  "filters": {
    "status": "active",
    "bot_type": "sales",
    "tag": null,
    "search": "price",
    "follow_up_required": 1
  }
}
```
- Error JSON sample:
```json
{
  "success": false,
  "error": "Unauthorized"
}
```
- Pagination structure:
  - None
- Enum/status values:
  - Lead status: `new`, `active`, `cold`, `converted`

### GET /leads/<session_id>
- Method: `GET`
- Auth required: `Yes`
- Query params:
  - `compact`
    - `1`, `true`, `yes` returns only the lead fields needed for lightweight detail views
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "lead": {
    "session_id": "8801XXXXXXXXX",
    "bot_type": "sales",
    "status": "active",
    "tags": ["interested", "pricing"],
    "last_user_message": "price koto"
  },
  "handoff": {
    "session_id": "8801XXXXXXXXX",
    "assigned_to": null,
    "reason": "Manual review needed",
    "status": "active",
    "created_at": "2026-03-30 11:10:00"
  }
}
```
- Compact response sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "lead": {
    "id": 15,
    "session_id": "8801XXXXXXXXX",
    "bot_type": "sales",
    "status": "active",
    "first_seen": "2026-03-29 10:11:12",
    "last_seen": "2026-03-30 11:05:22",
    "last_user_message": "price koto",
    "last_bot_reply": "Apni chaile...",
    "follow_up_required": 1,
    "auto_reply_enabled": 1,
    "tags": ["interested", "pricing"]
  },
  "handoff": null
}
```

### POST /leads/<session_id>/status
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "status": "converted"
}
```
- Response JSON sample:
```json
{
  "success": true,
  "message": "Lead '8801XXXXXXXXX' status updated to 'converted'"
}
```
- Error JSON sample:
```json
{
  "success": false,
  "error": "Invalid status"
}
```
- Enum/status values:
  - Allowed: `new`, `active`, `cold`, `converted`

### GET /leads/<session_id>/followup-debug
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "lead": {
    "session_id": "8801XXXXXXXXX",
    "bot_type": "sales",
    "status": "active"
  },
  "tag_rows": [
    {
      "tag_name": "pricing",
      "source": "auto",
      "confidence": 0.92,
      "note": "Detected from history",
      "created_at": "2026-03-30 11:00:00",
      "updated_at": "2026-03-30 11:00:00"
    }
  ],
  "followup_debug": {
    "interaction_type": "pricing",
    "promised_payment_at": null,
    "chat_summary": "Interested in pricing",
    "auto_reply_enabled": 1,
    "irrelevant_message_streak": 0,
    "last_relevance_status": "relevant",
    "follow_up_required": 1,
    "scenario_followup_plan_count": 1,
    "scenario_followup_plans": [],
    "all_followup_plans": []
  }
}
```

### GET /handoff/<session_id>
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "handoff": {
    "session_id": "8801XXXXXXXXX",
    "assigned_to": null,
    "reason": "Manual review needed",
    "status": "active",
    "created_at": "2026-03-30 11:10:00"
  }
}
```

### POST /handoff/<session_id>/resolve
- Method: `POST`
- Auth required: `Yes`
- Request body: none
- Response JSON sample:
```json
{
  "success": true,
  "message": "Handoff resolved for session '8801XXXXXXXXX'"
}
```

### POST /handoff/<session_id>/assign-bot
- Method: `POST`
- Auth required: `Yes`
- Request body: none
- Response JSON sample:
```json
{
  "success": true,
  "message": "Bot auto reply re-assigned for session '8801XXXXXXXXX'",
  "lead": {
    "session_id": "8801XXXXXXXXX",
    "auto_reply_enabled": 1
  }
}
```

### POST /sessions/<session_id>/auto-reply
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "enabled": false
}
```
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "auto_reply_enabled": false
}
```

Current gaps:
- No assigned-agent filtering

## 4. Chat / Conversation

### GET /sales/history/<session_id>
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "history": [
    {
      "role": "user",
      "content": "price koto"
    },
    {
      "role": "assistant",
      "content": "Apni chaile ami..."
    }
  ]
}
```

### GET /support/history/<session_id>
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "history": [
    {
      "role": "user",
      "content": "amar issue hocche"
    }
  ]
}
```

### GET /leads/<session_id>/history
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "bot_type": "sales",
  "history": [
    {
      "role": "user",
      "content": "price koto"
    },
    {
      "role": "assistant",
      "content": "Apni chaile ami..."
    }
  ]
}
```

Current gaps:
- No message pagination
- No sender-type metadata beyond `role`
- No internal note API
- No manual-send-per-conversation API
- Media is handled in webhook flow, not exposed as conversation media objects yet

## 5. Lead Tags

### GET /tags
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "tags": [
    {
      "id": 1,
      "name": "pricing",
      "description": "Interested in price",
      "created_at": "2026-03-30 10:00:00"
    }
  ]
}
```

### POST /tags
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "name": "hot_lead",
  "description": "High intent"
}
```
- Response JSON sample:
```json
{
  "success": true,
  "tag": {
    "id": 2,
    "name": "hot_lead",
    "description": "High intent",
    "created_at": "2026-03-30 10:05:00"
  }
}
```

### GET /leads/<session_id>/tags
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "tags": ["pricing", "interested"],
  "tag_rows": [
    {
      "tag_name": "pricing",
      "source": "auto",
      "confidence": 0.93,
      "note": "Detected from history",
      "created_at": "2026-03-30 10:11:00",
      "updated_at": "2026-03-30 10:11:00"
    },
    {
      "tag_name": "interested",
      "source": "manual",
      "confidence": 1.0,
      "note": "Manual tag update",
      "created_at": "2026-03-30 10:12:00",
      "updated_at": "2026-03-30 10:12:00"
    }
  ],
  "chat_summary": "Interested in pricing"
}
```

### POST /leads/<session_id>/tags
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "tag_name": "interested",
  "note": "Manual tag update"
}
```
- Response JSON sample:
```json
{
  "success": true,
  "message": "Tag 'interested' assigned to lead '8801XXXXXXXXX'",
  "tags": ["interested", "pricing"],
  "tag_rows": []
}
```

### DELETE /leads/<session_id>/tags/<tag_name>
- Method: `DELETE`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "message": "Tag 'pricing' removed from lead '8801XXXXXXXXX'",
  "tags": ["interested"],
  "tag_rows": []
}
```

### POST /leads/<session_id>/tags/refresh
- Method: `POST`
- Auth required: `Yes`
- Request body: none
- Response JSON sample:
```json
{
  "success": true,
  "session_id": "8801XXXXXXXXX",
  "chat_summary": "Interested in pricing",
  "auto_tags": ["pricing"],
  "manual_tags": ["interested"],
  "suppressed_auto_tags": [],
  "final_tags": ["interested", "pricing"],
  "tag_rows": [],
  "lead": {
    "session_id": "8801XXXXXXXXX"
  }
}
```

### GET /tags/<tag_name>/leads
- Method: `GET`
- Auth required: `Yes`

Tag fields currently available:
- `name`
- `description`
- `created_at`
- lead tag relation fields:
  - `tag_name`
  - `source` = `manual` or `auto`
  - `confidence`
  - `note`
  - `created_at`
  - `updated_at`

Current gaps:
- No update master tag API
- No delete master tag API
- No direct tag feedback history endpoint
- No dedicated suppress/unsuppress endpoint

## 6. Follow-up Management

### GET /followup-plans/reasons
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "reasons": [
    "after_1_month",
    "after_1_week",
    "after_eid",
    "call_back_later",
    "demo_pending",
    "first_message_only",
    "interested_but_inactive",
    "janabo",
    "price_sensitive_followup",
    "scenario_followup",
    "stopped_replying",
    "support_unresolved",
    "tag_followup",
    "will_visit_office"
  ],
  "priorities": ["high", "low", "normal"]
}
```

### GET /followup-plans
- Method: `GET`
- Auth required: `Yes`
- Query params:
  - `status`
  - `session_id`
- Response JSON sample:
```json
{
  "success": true,
  "plans": [
    {
      "id": 12,
      "session_id": "8801XXXXXXXXX",
      "bot_type": "sales",
      "reason": "first_message_only",
      "note": "Initial follow-up",
      "scheduled_for": "2026-03-31 10:00:00",
      "priority": "normal",
      "status": "pending",
      "last_followup_sent_at": null,
      "created_at": "2026-03-30 10:30:00",
      "updated_at": "2026-03-30 10:30:00"
    }
  ]
}
```
- Enum/status values:
  - Status: `pending`, `processing`, `done`, `cancelled`
  - Priority: `low`, `normal`, `high`

### POST /followup-plans
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "session_id": "8801XXXXXXXXX",
  "reason": "first_message_only",
  "note": "Call later",
  "scheduled_for": "2026-03-31 10:00:00",
  "priority": "normal"
}
```
- Response JSON sample:
```json
{
  "success": true,
  "message": "Follow-up plan created successfully",
  "plan_id": 12
}
```

### GET /followup-plans/<id>
- Method: `GET`
- Auth required: `Yes`

### POST /followup-plans/<id>/status
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "status": "done"
}
```

### POST /followup-plans/<id>/mark-sent
- Method: `POST`
- Auth required: `Yes`

### DELETE /followup-plans/<id>
- Method: `DELETE`
- Auth required: `Yes`

### POST /followup-plans/auto-detect
- Method: `POST`
- Auth required: `Yes`

### POST /followup-plans/auto-detect-smart
- Method: `POST`
- Auth required: `Yes`

### POST /scheduler/followups/run
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "dispatch_immediately": true,
  "limit": 50
}
```
- Response JSON sample:
```json
{
  "success": true,
  "processed_count": 4,
  "success_count": 4,
  "results": []
}
```

Legacy follow-up queue APIs also exist:
- `GET /followups`
- `POST /followups/create`
- `POST /followups/<id>/sent`

Current gaps:
- No reschedule-specific endpoint; use create/delete/status flow
- No dedicated timeline endpoint
- No scenario-only or tag-only list endpoint; use client filtering on `/followup-plans`

## 7. Learning Center

### GET /learning/questions
- Method: `GET`
- Auth required: `Yes`
- Query params:
  - `status`
  - `bot_type`

### GET /learning/questions/<id>
- Method: `GET`
- Auth required: `Yes`

### POST /learning/questions/<id>/resolve
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "manual_answer": "এটা আমাদের sales team দেখে দেবে",
  "training_content": "প্রশ্ন: ... উত্তর: ...",
  "add_to_training": true
}
```

Current gap reasons come from learning logic, for example:
- `no_training_data`
- `wrong_reply`
- `unclear_message`
- exact values depend on learning manager output

## 8. Campaign / Promotions

### GET /campaigns/types
- Method: `GET`
- Auth required: `Yes`
- Response JSON sample:
```json
{
  "success": true,
  "campaign_types": ["image", "text"],
  "campaign_statuses": ["draft", "queued", "sent", "cancelled"]
}
```

### GET /campaigns
- Method: `GET`
- Auth required: `Yes`

### POST /campaigns
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "name": "Eid Promo",
  "bot_type": "sales",
  "target_tag": "interested",
  "campaign_type": "text",
  "message_text": "Special Eid offer",
  "image_url": ""
}
```

### POST /promotions/tag-send
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "name": "Tag Promotion",
  "bot_type": "sales",
  "target_tag": "interested",
  "campaign_type": "text",
  "message_text": "Offer message",
  "image_url": "",
  "dispatch_immediately": true
}
```

### GET /campaigns/<id>
- Method: `GET`
- Auth required: `Yes`

### POST /campaigns/<id>/status
- Method: `POST`
- Auth required: `Yes`

### POST /campaigns/<id>/queue
- Method: `POST`
- Auth required: `Yes`

### GET /campaigns/<id>/recipients
- Method: `GET`
- Auth required: `Yes`

### POST /campaign-recipients/<id>/sent
- Method: `POST`
- Auth required: `Yes`

Current gaps:
- No update-draft API
- No delete campaign API
- No audience preview endpoint
- No media upload endpoint; image uses `image_url`

## 9. Outbound / Manual Send

### GET /outbound/types
- Method: `GET`
- Auth required: `Yes`

### GET /outbound
- Method: `GET`
- Auth required: `Yes`
- Query params:
  - `status`
  - `source_type`
  - `session_id`

### POST /outbound
- Method: `POST`
- Auth required: `Yes`
- Request body sample:
```json
{
  "session_id": "8801XXXXXXXXX",
  "bot_type": "sales",
  "source_type": "manual",
  "message_type": "text",
  "message_text": "Manual message",
  "image_url": "",
  "scheduled_for": null
}
```

### GET /outbound/<id>
- Method: `GET`
- Auth required: `Yes`

### POST /outbound/<id>/status
- Method: `POST`
- Auth required: `Yes`

### DELETE /outbound/<id>
- Method: `DELETE`
- Auth required: `Yes`

### POST /dispatch/outbound/<id>
- Method: `POST`
- Auth required: `Yes`

### POST /dispatch/outbound/bulk
- Method: `POST`
- Auth required: `Yes`

Current outbound enums:
- Source types:
  - from `ALLOWED_SOURCE_TYPES`
- Message types:
  - from `ALLOWED_MESSAGE_TYPES`
- Statuses:
  - from `ALLOWED_OUTBOUND_STATUSES`

## 10. Realtime / Live Data

Current bot status:
- No WebSocket
- No SSE
- No Socket.IO
- No polling contract defined by bot

## 11. What React Screens Need

Current React screens:
- Auth callback
- Dashboard
- Leads list
- Lead details

Already covered by existing bot APIs:
- Dashboard:
  - `GET /operator/dashboard`
  - `GET /working-hours`
- Leads list:
  - `GET /leads`
- Tags:
  - `GET /tags`
  - `GET /leads/<session_id>/tags`
  - `POST /leads/<session_id>/tags`
  - `DELETE /leads/<session_id>/tags/<tag_name>`
  - `POST /leads/<session_id>/tags/refresh`
- Follow-up plans:
  - `GET /followup-plans?session_id=<session_id>`
  - `POST /followup-plans`
- Handoff:
  - `GET /handoff/<session_id>`
  - `POST /handoff/<session_id>/assign-bot`
  - `POST /handoff/<session_id>/resolve`

Recommended new bot APIs for cleaner React screens:
- None required for the current screens after the latest bot update

Recommended existing bot API the frontend should start using:
- `GET /followup-plans/reasons`
  - Reason:
    - React currently hardcodes follow-up reasons that do not match bot-allowed values

Recommended later improvements if lead volume grows:
- Add pagination/filter/search to `GET /leads`
- Add pagination to learning and outbound list APIs
- Add lightweight summary/detail endpoints instead of returning large full lists
