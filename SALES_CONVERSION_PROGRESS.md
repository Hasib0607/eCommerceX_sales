# Sales Conversion Progress

This file tracks the lead-to-sale conversion work so we can continue step by step.

## Phase 1: Sales Stage + Lead Score

Status: completed

Completed:
- Added sales conversion intent detector module.
- Added lead scoring rules for price, product count, package, renewal, payment/start intent, demo, service info, objections, and repeated topic interest.
- Added sales stage resolution: `new`, `exploring`, `qualified`, `package_recommended`, `price_discussed`, `objection`, `hot_lead`, `handoff_needed`, `converted`, `lost`, `followup`.
- Added lead temperature: `cold`, `warm`, `hot`.
- Added next-best-action values for bot/admin guidance.
- Added database fields in `lead_memory` and `leads` for sales stage, lead score, temperature, intent, objection, next best action, and intent signals.
- Added these fields to active lead memory context so the bot can use them while replying.
- Synced conversion fields into the main `leads` row for admin/API visibility.
- Verified local DB auto-column migration, memory update, lead row sync, warm lead scoring, and hot lead scoring.

Remaining:
- Tune scoring weights from real chat logs.
- Add admin UI badges/filters for stage, score, hot lead, and next action.

## Phase 2: Strong Message Intent Detector

Status: completed

Completed:
- Detects price, product count, package, monthly/yearly renewal, payment, start intent, demo, service info, human contact, and common objections.
- Expanded Bangla/Banglish variants for price, product count/ranges, package, renewal, payment, start intent, demo, service info, and human contact.
- Added trust-proof/live-client intent detection for messages asking for real client websites or proof.
- Added objection categories: `price`, `trust`, `delay`, `technical`, `competitor`, `feature`, `monthly_commitment`.
- Added next-best-action for trust proof: `share_live_client_proof`.
- Added scoring weight for trust-proof/demo-like buyer validation signals.
- Reduced false positives like `package 2tar` being treated as product count.
- Fixed Roman Bangla range parsing like `40 theke 60` so memory uses upper bound `60` and recommends the safer package.
- Verified sample messages for price, package, renewal, payment, start intent, live-client proof, call request, delay, technical, competitor, and monthly commitment objections.

Remaining:
- Tune false positives from real production chats.
- Add more variants after reviewing missed real messages.

## Phase 3: CTA Engine

Status: completed

Goal:
- Use stage + score + intent to choose soft close, demo CTA, yearly offer CTA, payment CTA, or human handoff CTA.

Completed:
- Added stage/score-based CTA selector for package recommendation, price discussion, hot lead, objection, demo/live-client proof, and human handoff moments.
- Added permission-based CTA variants so the bot asks before pushing demo, offer, payment, setup step, or human connection.
- Added repeated CTA prevention using recent assistant messages and semantic CTA markers.
- Added guard so CTA is only appended when the reply does not already contain a question/permission ask.
- Hooked CTA append into the sales reply pipeline after memory guard and before saving/sending the reply.
- Added personalized yearly offer CTA wording without exposing discount ranges.

Remaining:
- Tune CTA frequency from real WhatsApp chats.
- Add more objection-specific CTA variants in Phase 4.

## Phase 4: Objection Handling Variants

Status: completed

Goal:
- Add rotating variants for price, trust, delay, technical, competitor/cheap website, monthly renewal, and yearly offer objections.

Completed:
- Added package-wise yearly offer ranges with fixed-percent selection instead of exposing ranges.
- Added lead offer tracking table/API so offered discount percentage is visible per lead.
- Added 2-day, 4-day, and 1-week price follow-up offer steps with decreasing urgency/percentage.
- Added dynamic sales content library foundation for admin demos, feature videos, success stories, and proof links.
- Added prompt/knowledge rules for objection → feature → relevant proof/video → permission CTA.
- Added static trust reassurance facts for trust-sensitive conversations: about page, Trade License/DBID references, ICT ministry portfolio company note, and BYLC investor note.
- Added targeted proof-context builder so current objection/topic can pull more relevant proof/video items into the live sales prompt.
- Added automatic trust reassurance follow-up after trust objection / trust proof / payment-comfort hesitation moments.
- Added trust-sensitive follow-up sequence support (`trust_issue`) with dynamic reassurance messages and proof references.

Remaining:
- Add more rotating live-reply variants for competitor/cheap website and monthly commitment from real chat logs.
- Configure public certificate image URLs if WhatsApp should send Trade License / DBID as actual images instead of only text links.

## Phase 5: Memory-Aware Follow-Up Automation

Status: completed

Goal:
- Follow up based on stage, score, package, objection, and last customer interest.

Completed:
- Added smart day-based follow-up timing rotation so the same lead can receive follow-ups on different days at different time slots.
- Added follow-up timing preference logic based on recent user reply hours plus prior scheduled follow-up windows.
- Kept short same-day follow-ups relative, while longer 1-day / 2-day / 4-day / 1-week follow-ups now use smarter scheduled times.
- Added memory-aware follow-up fallback text for `janabo`, `call_back_later`, `stopped_replying`, `interested_but_inactive`, `price_sensitive_followup`, `demo_pending`, `after_1_week`, `after_1_month`, `after_eid`, and `support_unresolved`.
- Memory-aware follow-ups now adapt to `sales_stage`, `last_intent`, `last_objection`, and `suggested_package` when available.
- Added strong-intent cleanup so new high-signal customer messages can cancel weaker/outdated pending follow-up paths before new plans are created.
- Added dynamic follow-up appendix injection so demo / price / re-engagement follow-ups can include relevant proof, admin demo, feature video, or live-client reference content when available.
- Expanded strong-intent cleanup rules with richer real-chat patterns for payment, negotiation, proof/demo, office visit, and human-contact requests.
- Improved admin visibility of next scheduled follow-up timing and reason inside lead list and lead details.

## Phase 10: Human Handoff Intelligence

Status: completed

Goal:
- When a lead moves to human closer, provide the operator with enough context to close fast without re-reading the whole chat.

Completed:
- Enriched `handoff_sessions` usage with trigger category, trigger message, triggered stage, lead score at handoff, suggested package, last objection, and next best action.
- Added automatic closer intelligence generation: recommended closer action, closer brief, suggested manual reply, SLA deadline, and handoff priority.
- Upgraded handoff payloads so admin routes now return richer active/resolved handoff state instead of only a binary flag.
- Updated manual review assignment flow to persist assigned operator and current lead context into the handoff record.
- Surfaced handoff priority in lead list.
- Updated lead details UI to show handoff priority, trigger details, closer brief, suggested manual reply, SLA deadline, and SLA status.

## Phase 11: Recommendation & Closing Optimization

Status: completed

Goal:
- Make package recommendation and closing style more precise so the bot can move leads toward conversion with less repetition.

Completed:
- Activated structured lead-intelligence fields already present in schema: `team_size`, `payment_gateway_needed`, `courier_needed`, `growth_intent`, `suggested_package`, `package_confidence`, and `recommended_close_style`.
- Added extraction and memory persistence for team size, payment-gateway need, courier need, and growth intent.
- Upgraded recommendation logic to consider team size and growth intent in addition to product count.
- Added package-confidence calculation so admin can see how strongly the recommendation is grounded in known facts.
- Added close-style selection (`soft_close`, `trial_close`, `direct_close`, `offer_close`, `handoff_close`) from stage, intent, objection, and readiness.
- Improved package recommendation reasoning so the reply can explain fit with clearer context instead of only repeating raw product limits.
- Surfaced suggested package, package confidence, recommended close style, and operational needs in lead details.
- Added package and close-style visibility to the lead inbox intelligence block.

## Phase 6: Admin UI Lead Intelligence

Status: completed

Goal:
- Show `sales_stage`, `lead_score`, `lead_temperature`, `last_intent`, `last_objection`, and `next_best_action` in lead list/details.
- Added backend lead list filtering for `sales_stage`, `lead_temperature`, and `last_objection`.
- Added backend lead list sorting for `lead_score`, `next_followup_at`, `promised_payment_at`, and `last_seen`.
- Updated lead inbox UI with sales intelligence badges for temperature, stage, score, next action, and objection.
- Updated lead details UI with explicit sales intelligence rows for stage, temperature, score, next best action, last intent, last objection, and intent signals.

## Phase 7: Conversion Analytics

Status: completed

Goal:
- Measure where sales are progressing, stalling, and converting.

Completed:
- Added sales-stage funnel analytics.
- Added objection breakdown analytics from live lead memory.
- Added CTA / next-best-action analytics.
- Added offer analytics by package and context.
- Added follow-up timing insight buckets by hour.
- Exposed new analytics endpoints in Python admin API.
- Added Laravel wrapper methods and routes for the new analytics endpoints.
- Updated the React analytics page to show the new sales-specific metrics.

## Phase 8: Proof / Demo Matching Engine

Status: completed

Goal:
- Match customer concern to the most relevant proof, demo, or live client reference without repeating the same asset.

Completed:
- Upgraded dynamic sales content matching to use weighted scoring instead of simple exact fallback order.
- Added business-type-aware and package-aware proof matching.
- Added repeat-avoidance using recently shared URLs from sales history.
- Improved multi-tag matching for `feature_tag`, `objection_type`, `business_type`, and `package_key`.
- Upgraded live-client reply selection to prefer more relevant references before generic showcase fallback.
- Updated trust/proof context generation to use session-aware repeat-safe selection.
- Updated follow-up dynamic proof appendix selection to use the stronger matching engine.

## Phase 9: Feedback Learning Loop

Status: completed

Goal:
- Turn operator like/dislike feedback into reusable learning signals so the bot can prefer better reply styles in similar situations.

Completed:
- Expanded `reply_feedback` storage with learning metadata: previous user excerpt, primary intent, objection type, sales stage, lead score, and next best action.
- Made feedback save flow context-aware by deriving sales intent from the user message that led to the assistant reply.
- Upgraded operator feedback prompt injection so the sales bot now prefers liked examples and avoids disliked patterns for similar intent / objection / stage situations.
- Added recent reply-feedback review endpoint with filters for verdict, intent, and corrected replies.
- Added reply-feedback learning analytics endpoint with totals, top intents, top objections, corrected-reply count, and prompt-variant summary.
- Added Laravel wrapper methods and API routes for the new reply-feedback learning endpoints.
- Updated the Learning Center UI to show reply-feedback KPIs, top learned intents/objections, prompt-variant reaction, and a recent corrected-reply review list.

Remaining:
- Use repeated corrected replies to auto-boost specific phrasing families more aggressively.
- Add feedback-quality weighting so multiple matching corrections matter more than one-off edits.
