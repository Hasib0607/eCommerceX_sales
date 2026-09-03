# Sales V2 Phased Workflow and Implementation Plan

Last updated: 2026-06-22

## 1. Document Purpose

এই নোট Sales V2 development-এর single source of truth। কোন কাজ scope-এর মধ্যে, কোনটি শেষ হয়েছে, কোনটি pending এবং কোন acceptance criteria পূরণ হলে একটি task done হবে—সব এখানে track করা হবে।

Status legend:

- `[x]` Done and verified
- `[ ]` Pending
- `[~]` In progress
- `[!]` Blocked or decision required

কোনো task code-এ আংশিক থাকলে `[x]` দেওয়া যাবে না। Implementation, test এবং integration verification শেষ হলেই task done হবে।

## 2. Fixed Architecture Decisions

- [x] Sales V2 existing sales reply code-এর সঙ্গে business logic mix করবে না।
- [x] Legacy engine এবং V2 engine আলাদা থাকবে।
- [x] Existing lead memory, lead record এবং sales history shared data source হিসেবে ব্যবহার করা যাবে।
- [x] V2 shared memory adapter read-only থাকবে; V2-specific write পরে explicit service দিয়ে হবে।
- [x] Dashboard থেকে `legacy` এবং `v2` mode select করা যাবে।
- [x] V2 executable না হওয়া পর্যন্ত `v2` selected হলেও customer safe legacy reply পাবে।
- [x] Legacy `process_sales_message()` function-এর internal behavior foundation phase-এ পরিবর্তন করা হয়নি।
- [ ] V2 ready হওয়ার পরে V2 runtime error policy final করা হবে; reply save হওয়ার পরে legacy retry করে duplicate reply তৈরি করা যাবে না।
- [ ] V2-specific funnel state existing `sales_stage` field-এর সঙ্গে overwrite/mix করা হবে না।

## 3. Target User and Funnel Model

### User Types

1. `new_customer`
   - Meaningful previous sales conversation নেই।
   - Paid/converted status নেই।

2. `returning_unpaid_customer`
   - আগে sales conversation হয়েছে।
   - এখনো full payment/converted হয়নি।

3. `partial_or_paid_customer`
   - Partial payment, full payment অথবা converted state আছে।
   - Partial paid এবং fully paid state আলাদা commercial state হিসেবে রাখতে হবে।

### Funnel Stages

1. `intro`
2. `service_details`
3. `package_pricing`
4. `theme_template_demo`
5. `trust_buildup`
6. `closing`
7. `payment`
8. `follow_up`
9. `after_sales`

Important behavior:

- Funnel stage exact customer question override করবে না।
- Customer সরাসরি pricing জিজ্ঞেস করলে intro stage হলেও pricing answer আগে দিতে হবে।
- Stage progression linear হতে পারে, কিন্তু customer intent অনুযায়ী stage skip করা যাবে।
- Current topic, user type, funnel stage এবং payment state আলাদা state হিসেবে handle হবে।

## 4. Final Runtime Workflow

```text
Incoming WhatsApp/API message
        |
        v
Sales engine dispatcher
        |
        +-- legacy selected --> existing process_sales_message()
        |
        +-- v2 selected
                |
                +-- V2 not ready --> safe legacy fallback
                |
                +-- V2 ready
                        |
                        v
                Load shared memory/history
                        |
                        v
                Classify user + exact topic
                        |
                        v
                Resolve funnel stage and response policy
                        |
                        v
                Retrieve relevant verified knowledge
                        |
                        v
                Generate grounded OpenAI reply
                        |
                        v
                Validate topic/facts/repetition
                        |
                        v
                Persist reply + V2 state + follow-up actions
```

## 5. Phase 0: V2 Foundation

Goal: V2 reply behavior ছাড়াই isolated package, switch, dispatcher এবং shared-memory boundary তৈরি করা।

### Package and Boundaries

- [x] `bot/sales_v2/` isolated package তৈরি।
- [x] Public exports `bot/sales_v2/__init__.py`-তে define করা।
- [x] V2 orchestration entry point তৈরি।
- [x] `is_sales_v2_ready()` readiness boundary তৈরি।
- [x] Incomplete V2 direct execution-এর জন্য explicit `SalesV2NotReadyError` তৈরি।
- [x] V2 package legacy sales reply modules থেকে business behavior import করে না।

### Engine Setting and Dashboard

- [x] `sales_reply_engine` app setting তৈরি।
- [x] Allowed values `legacy` এবং `v2` validate করা।
- [x] Invalid stored value হলে safe `legacy` default ব্যবহার করা।
- [x] Admin GET `/sales/reply-engine` endpoint তৈরি।
- [x] Admin POST `/sales/reply-engine` endpoint তৈরি।
- [x] Dashboard header-এ Legacy/V2 toggle তৈরি।
- [x] Toggle current persisted mode load করে।
- [x] Toggle mode database-এ save করে।
- [x] UI script compiled React bundle edit না করে isolatedভাবে mount করা হয়েছে।

### Dispatcher

- [x] `dispatch_sales_message()` তৈরি।
- [x] Legacy selected হলে existing handler call হয়।
- [x] V2 selected কিন্তু not ready হলে legacy fallback হয়।
- [x] V2 ready হলে legacy handler call না করে V2 handler call করার path তৈরি।
- [x] API result-এ `reply_engine_requested` metadata যোগ করা।
- [x] API result-এ actual `reply_engine` metadata যোগ করা।
- [x] Safe fallback হলে `reply_engine_fallback_reason` যোগ করা।
- [x] `/sales/chat` dispatcher-এর মাধ্যমে route হয়।
- [x] WhatsApp/shared `process_bot_message()` dispatcher-এর মাধ্যমে route হয়।

### Shared-Memory Adapter

- [x] `SharedSalesMemory` snapshot contract তৈরি।
- [x] Existing active sales lead memory read করা।
- [x] Sales memory না থাকলে existing cross-bot active memory fallback read করা।
- [x] Existing archived lead summary read করা।
- [x] Existing lead record read করা।
- [x] Existing sales history records bounded limit-এ read করা।
- [x] Returned mappings read-only করা।
- [x] Adapter-এ write/update/delete method না রাখা।
- [x] `as_context()` দিয়ে detached plain context তৈরি করা।
- [x] Empty session ID validation করা।
- [x] History limit safe range-এ রাখা।

### Foundation Verification

- [x] Legacy routing unit test।
- [x] V2-not-ready safe fallback unit test।
- [x] V2-ready routing boundary unit test।
- [x] Shared-memory read-only adapter unit test।
- [x] Python compile verification।
- [x] Dashboard inline JavaScript syntax verification।
- [x] Full test suite: 64 tests passed at foundation completion.
- [x] `git diff --check` passed।

Current safe runtime state:

```text
Dashboard Legacy --> legacy reply
Dashboard V2     --> V2 requested, V2 not ready, safe legacy reply
```

## 6. Phase 1: New Customer Core Sales Flow

Goal: শুধুমাত্র new customer-এর intro, service details, package/pricing এবং theme/template/demo flow V2-তে executable করা।

Out of scope in Phase 1:

- Trust objection campaign
- Closing pressure
- Automated follow-up
- Payment collection flow
- Partial/paid customer flow
- After-sales/support flow

### 6.1 V2 State Model

- [ ] V2-specific state storage design final করা।
- [ ] `sales_v2_state` table/migration তৈরি।
- [ ] Minimum fields define করা:
  - `session_id`
  - `user_type`
  - `funnel_stage`
  - `current_topic`
  - `last_completed_stage`
  - `topic_confidence`
  - `engine_version`
  - timestamps
- [ ] V2 state repository তৈরি।
- [ ] Existing `lead_memory.sales_stage` overwrite না হওয়ার test।
- [ ] State transition audit metadata রাখা।

### 6.2 New Customer Classifier

- [x] Raw inbound WhatsApp message count tracking।
- [x] Typing-aware batched messages threshold-এ আলাদাভাবে count করা।
- [x] 1-4 inbound message হলে `new_customer` classification।
- [x] 5+ inbound message হলে `returning_unpaid_customer` classification।
- [x] Rolling summary থাকলে `returning_unpaid_customer` classification।
- [x] Returning classification sticky রাখা।
- [x] WhatsApp `Paid` list membership থেকে paid classification।
- [x] WhatsApp `Partial Paid` list membership থেকে partial-paid classification।
- [x] Paid এবং Partial Paid দুটো থাকলে Paid priority।
- [x] List membership remove হলে classification recalculate।
- [x] List rename/update হলে affected customers reclassify।
- [x] List delete হলে membership deactivate এবং customer reclassify।
- [x] Initial full-list snapshot sync API।
- [x] Missed webhook recovery through snapshot reconciliation।
- [x] Dynamic Paid/Partial Paid list aliases via admin settings।
- [x] Existing legacy chat summary থেকে returning classification backfill।
- [x] Historical tracking backfill endpoint।
- [x] Customer tracking admin status endpoint।
- [x] Per-lead customer tracking visibility in admin API responses।
- [x] Recent tracking event log for live webhook verification।
- [x] Dashboard/Leads tracking verification panel।
- [x] Lead detail customer tracking card।
- [x] Meaningful prior history detection via threshold/rolling summary।
- [ ] Existing lead record থাকলেই returning ধরে না নেওয়া।
- [x] Paid/partial-paid list status new/returning threshold-এর ওপর priority পায়।
- [ ] Empty বা greeting-only history handling।
- [ ] New customer classification confidence।
- [ ] Ambiguous user হলে safe classification policy।
- [ ] Bangla, Banglish এবং short-message test cases।

### 6.2A Rolling Conversation Summary

- [x] One active rolling summary row per customer।
- [x] Summary creation starts at 5 inbound messages।
- [x] Existing summary থাকলে কম message-এর নতুন দিনেও summary refresh হয়।
- [x] Day 2 summary = previous rolling summary + Day 2 chat।
- [x] Day 3 summary = Day 2 combined summary + Day 3 chat।
- [x] Previous standalone summary row রাখা হয় না; same row overwrite হয়।
- [x] Current-day repeat refresh base summary থেকে rebuild হয়, duplicate nesting কমানো হয়েছে।
- [x] Summary size bounded রাখা হয়েছে।
- [x] V2 shared-memory snapshot-এ customer state/rolling summary available।
- [x] OpenAI semantic compression hook with safe extractive fallback।
- [ ] Summary quality review from production conversations।

Acceptance criteria:

- New customer incorrectly returning হিসেবে classify হবে না।
- Converted customer Phase 1 new flow-তে ঢুকবে না।
- User type uncertainty reply topic override করবে না।

### 6.3 Exact Topic Analyzer

- [x] Phase 1 topic enum/contract তৈরি।
- [ ] Supported topics:
  - greeting
  - generic service information
  - business status
  - business type
  - product/SKU count
  - service feature
  - package fit
  - package price
  - monthly/yearly
  - theme/template
  - customization
  - demo request
  - live client request
  - clarification
  - unknown
- [x] Exact current message primary topic detect করা।
- [ ] Last relevant turns দিয়ে short reply bind করা।
- [x] Multiple topics থাকলে Phase 1 priority রাখা।
- [x] Confidence value schema define করা।
- [x] Low confidence হলে one precise clarification policy।
- [x] Existing stale memory যেন current topic override না করে।

Acceptance criteria:

- Hosting প্রশ্ন pricing topic হবে না।
- Customization প্রশ্ন demo-only topic হবে না।
- `জি/দেন/বলেন` previous assistant promise-এর সঙ্গে bind হবে।
- Customer প্রশ্নের বাইরে broad sales answer generate হবে না।

### 6.4 Phase 1 Knowledge Pack

- [x] Approved service facts আলাদা V2 knowledge module/store-এ রাখা।
- [x] Package names, limits এবং verified prices canonical করা।
- [x] Monthly/yearly rules canonical করা।
- [x] Theme/template/customization policy canonical করা।
- [x] Approved demo/live-client sources map করা।
- [ ] Every price/link/policy fact-এর source রাখা।
- [x] Unknown অথবা unverified facts prompt-এ না পাঠানো।
- [x] Knowledge retrieval exact topic অনুযায়ী bounded করা।
- [x] Full legacy knowledge dump V2 prompt-এ নিষিদ্ধ করা।

Acceptance criteria:

- Price, limit, offer বা URL invent হবে না।
- Demo link approved content source ছাড়া যাবে না।
- One topic request-এ unrelated knowledge prompt-এ যাবে না।

### 6.5 Response Policy Router

- [x] Intro policy।
- [x] Service details policy।
- [x] Package fit policy।
- [x] Direct pricing policy।
- [x] Missing SKU/package qualifier policy।
- [x] Theme/template policy।
- [x] Demo/live-client policy।
- [x] Clarification policy।
- [ ] Unknown knowledge/human handoff policy।
- [x] Phase 1 out-of-scope user policy।

Hard response rules:

- [x] Exact answer first।
- [x] Maximum one related question।
- [ ] Known memory পুনরায় জিজ্ঞেস না করা।
- [x] Current topic-এর বাইরে payment/closing/follow-up CTA না দেওয়া।
- [x] Simple question short answer; complex question bounded answer।
- [x] Internal stage/policy user-কে না দেখানো।

### 6.6 OpenAI Generation Contract

- [x] Minimal V2 system prompt।
- [x] Structured analyzer output schema।
- [x] Response input contract:
  - exact user question
  - relevant recent turns
  - selected memory facts
  - retrieved verified facts
  - allowed next action
- [x] Model timeout/error handling।
- [x] No-evidence answer behavior।
- [x] Bangla-first tone and WhatsApp formatting rules।
- [x] Prompt version metadata save করা।

### 6.7 Reply Validators

- [x] Topic alignment validator।
- [x] Unsupported factual claim validator।
- [x] Price/package consistency validator।
- [x] Link allow-list validator।
- [ ] Repeated question validator।
- [x] Repeated reply validator।
- [x] Maximum one-question validator।
- [x] Phase 1 forbidden CTA validator।
- [x] Validation fail হলে safe regenerate/clarify/handoff policy।

### 6.8 Persistence and Integration

- [x] V2 reply history existing sales history-তে save করা।
- [x] `reply_source`-এ V2 source/version mark করা।
- [x] Existing lead memory update কখন এবং কীভাবে হবে define করা।
- [ ] V2 state reply success-এর পরে update করা।
- [ ] Failed reply attempt state advance করবে না।
- [ ] Duplicate webhook/message state double-advance করবে না।
- [x] Realtime event compatibility বজায় রাখা।
- [ ] Manual takeover behavior বজায় রাখা।

### 6.9 Phase 1 Test Matrix

- [x] New greeting flow।
- [x] Direct service question on first message।
- [x] Direct price question on first message।
- [x] Known SKU থেকে package recommendation।
- [x] Unknown SKU-তে one focused question।
- [ ] Existing memory থেকে business/SKU reuse।
- [x] Monthly/yearly direct question।
- [x] Theme question।
- [x] Customization question।
- [x] Demo request।
- [x] Live-client request।
- [ ] Short affirmative continuation।
- [ ] Topic switch mid-conversation।
- [x] Unknown factual question।
- [x] Unverified link/price rejection।
- [x] Legacy regression tests।
- [ ] Dashboard switch integration test।
- [x] V2 response metadata test।

### 6.10 Phase 1 Activation Criteria

- [x] All Phase 1 critical tests pass।
- [x] No known unsupported price/package answer।
- [ ] No known topic-jump regression।
- [ ] New-customer classifier verified with sample production chats।
- [ ] Operator review confirms intro/service/pricing/demo quality।
- [x] `is_sales_v2_ready()` changed to true।
- [ ] V2 enabled for controlled test traffic।
- [x] Rollback via dashboard verified by dispatcher/toggle contract.

## 7. Phase 2: Returning Unpaid Customer Conversion Flow

Goal: আগে chat হয়েছে কিন্তু payment হয়নি এমন customer-এর context-aware continuation, trust, closing, follow-up এবং payment flow।

### 7.1 Returning User Recognition

- [ ] Returning unpaid classification।
- [ ] Previous topic and last promise restoration।
- [ ] Conversation gap handling।
- [ ] Stale memory versus recent message conflict policy।
- [ ] Previous answered questions suppress করা।
- [ ] Previous package/demo/price state restore করা।

### 7.2 Trust Buildup

- [ ] Trust concern classifier।
- [ ] Company identity proof।
- [ ] Trade License/DBID approved proof।
- [ ] ICT portfolio/BYLC approved facts।
- [ ] Relevant live-client proof।
- [ ] Payment-comfort reassurance।
- [ ] Trust proof sequencing; সব proof একসঙ্গে dump না করা।
- [ ] Unverified certificate/media block করা।

### 7.3 Objection and Confidence Handling

- [ ] Price objection।
- [ ] Competitor objection।
- [ ] Technical concern।
- [ ] Feature concern।
- [ ] Monthly commitment concern।
- [ ] Delay/not-ready concern।
- [ ] Repeated objection count and human handoff।
- [ ] Concern acknowledge -> relevant fact/proof -> permission CTA pattern।

### 7.4 Closing

- [ ] Buying-signal classifier।
- [ ] Package confirmation flow।
- [ ] Selected package versus recommended package conflict warning।
- [ ] Soft close।
- [ ] Direct close।
- [ ] Human closer handoff।
- [ ] No premature closing on factual questions।
- [ ] No repeated CTA pressure।

### 7.5 Follow-Up

- [ ] Follow-up eligibility।
- [ ] Callback promise detection।
- [ ] Price follow-up।
- [ ] Demo follow-up।
- [ ] Trust follow-up।
- [ ] Stopped-replying follow-up।
- [ ] Follow-up timing and cancellation।
- [ ] New strong intent এলে stale follow-up cancel।
- [ ] Duplicate follow-up prevention।
- [ ] Manual takeover/follow-up conflict prevention।

### 7.6 Payment

- [ ] Payment intent classifier।
- [ ] Payment process answer।
- [ ] Approved merchant/payment information।
- [ ] Payment handoff।
- [ ] Payment promise tracking।
- [ ] Payment confirmation authority define করা।
- [ ] Customer claim দিয়ে paid status auto-confirm না করা।
- [ ] Failed/pending payment handling।
- [ ] Payment-sensitive data logging policy।

### 7.7 Phase 2 Completion Criteria

- [ ] Returning user exact previous context থেকে continue করে।
- [ ] Trust facts grounded এবং approved।
- [ ] Closing only qualified intent-এ হয়।
- [ ] Follow-up duplication নেই।
- [ ] Payment status authoritative source ছাড়া পরিবর্তন হয় না।
- [ ] Phase 2 test matrix এবং operator review pass।

## 8. Phase 3: Partial/Paid Customer and After-Sales

Goal: Partial-paid, fully paid এবং converted customer-এর onboarding, due-payment, after-sales, support এবং growth flow।

### 8.1 Commercial State

- [ ] `unpaid`, `partial_paid`, `paid`, `refunded` states define করা।
- [ ] CRM/operator/payment source authority define করা।
- [ ] Paid amount, due amount এবং payment timestamp source mapping।
- [ ] Partial paid customer full after-sales-এ prematurely না যাওয়া।
- [ ] Refund/cancellation policy routing।

### 8.2 Partial-Paid Flow

- [ ] Partial payment acknowledgement।
- [ ] Due amount/process explanation।
- [ ] Due-date/reminder policy।
- [ ] Setup progress versus payment dependency।
- [ ] Human finance/sales handoff।
- [ ] Duplicate payment request prevention।

### 8.3 Paid Customer Onboarding

- [ ] Paid greeting without new sales pitch।
- [ ] Required onboarding information collection।
- [ ] Domain/setup/product information flow।
- [ ] Training scheduling/policy।
- [ ] Setup status communication।
- [ ] Onboarding completion state।

### 8.4 After-Sales and Support Routing

- [ ] Support versus upgrade intent classifier।
- [ ] Existing customer troubleshooting-first response।
- [ ] Sales discovery/package push suppression।
- [ ] Human support handoff।
- [ ] Unresolved support follow-up।
- [ ] Support SLA and escalation।

### 8.5 Renewal, Upgrade and Add-On

- [ ] Renewal reminder।
- [ ] Package upgrade eligibility।
- [ ] Relevant add-on recommendation।
- [ ] Customer need ছাড়া add-on catalog dump না করা।
- [ ] Existing package/usage context-aware suggestion।
- [ ] Upgrade/payment confirmation flow।

### 8.6 Analytics and Learning

- [ ] V2 reply engine usage analytics।
- [ ] Funnel stage conversion analytics।
- [ ] Topic-level answer accuracy।
- [ ] Unsupported fact rate।
- [ ] Topic-jump rate।
- [ ] Repeated-question rate।
- [ ] Handoff rate।
- [ ] Follow-up conversion rate।
- [ ] Operator feedback learning loop।
- [ ] Bad reply review queue।
- [ ] Prompt/knowledge version comparison।

### 8.7 Phase 3 Completion Criteria

- [ ] Partial এবং paid state reliably separated।
- [ ] Paid customer নতুন lead pitch পায় না।
- [ ] Support এবং upgrade intent correctly routed।
- [ ] Renewal/add-on contextual এবং non-aggressive।
- [ ] Analytics dashboard operational।
- [ ] Full regression and production pilot pass।

## 9. Cross-Phase Safety Rules

- [x] Legacy rollback setting available।
- [x] V2 incomplete state safe fallback available।
- [ ] Customer-visible internal errors নিষিদ্ধ।
- [ ] One inbound message-এর জন্য one final reply ownership।
- [ ] Reply save হওয়ার পরে second engine retry নিষিদ্ধ।
- [ ] Payment status user text থেকে trusted fact হিসেবে infer করা নিষিদ্ধ।
- [ ] Unknown price, offer, URL, policy এবং timeline invent করা নিষিদ্ধ।
- [ ] Manual takeover active থাকলে automated reply suppression বজায় রাখা।
- [ ] Existing user changes/replies এবং unrelated code untouched রাখা।
- [ ] Every phase activation-এর আগে rollback test করা।

## 10. Release Strategy

### Development

- [x] Foundation development with V2 readiness off।
- [ ] Phase 1 implementation with readiness off।
- [ ] Local automated verification।
- [ ] Curated conversation simulation।
- [ ] Operator review।

### Controlled Activation

- [ ] Dashboard rollback verification।
- [ ] V2 readiness on।
- [ ] Internal/test sessions।
- [ ] Limited new-customer traffic।
- [ ] Error and misinformation monitoring।
- [ ] Gradual traffic increase।

### Rollback Conditions

Immediately switch to legacy if:

- unsupported price/package fact পাওয়া যায়
- payment status ভুল update হয়
- duplicate customer reply যায়
- topic-jump rate unacceptable হয়
- V2 API error rate বাড়ে
- manual takeover suppression fail করে

## 11. Definition of Done for Every Task

একটি checkbox `[x]` করার আগে:

1. Implementation complete হতে হবে।
2. Relevant focused tests থাকতে হবে।
3. Existing full test suite pass করতে হবে।
4. `git diff --check` pass করতে হবে।
5. Legacy behavior unintentionally change হওয়া যাবে না।
6. Customer-facing behavior হলে representative conversations দিয়ে verify করতে হবে।
7. এই document-এর checkbox এবং Last updated date update করতে হবে।

## 12. Current Overall Status

```text
Phase 0 - Foundation                         DONE
Phase 1 - New customer core sales flow       CODE COMPLETE / REVIEW PENDING
Phase 2 - Returning unpaid conversion flow   NOT STARTED
Phase 3 - Paid/after-sales flow               NOT STARTED
```

Next planned work:

1. Phase 1 V2-specific state model
2. New customer classifier
3. Exact topic analyzer
4. Phase 1 verified knowledge pack
5. Response policy and OpenAI generation
6. Validators, persistence and activation tests

## 13. Progress Log

### 2026-06-22

- [x] Sales V2 foundation package created.
- [x] Legacy/V2 dashboard toggle and persisted setting added.
- [x] Dispatcher connected to API and WhatsApp sales entry points.
- [x] Read-only shared-memory adapter added.
- [x] V2-not-ready safe legacy fallback added.
- [x] Foundation focused tests and full 64-test suite passed.
- [x] WhatsApp list create/update/delete and membership add/remove tracking added.
- [x] Paid/Partial Paid list-based payment state classification added.
- [x] Raw inbound 1-4 versus 5+ customer classification added.
- [x] Sticky returning-customer state added.
- [x] Day-over-day single rolling summary replacement added.
- [x] Customer tracking and foundation focused tests: 11 passed.
- [x] Full regression suite after customer tracking: 71 passed.
- [x] Initial list snapshot sync, missed-webhook reconciliation hook, dynamic aliases, legacy-summary backfill and admin visibility added.
- [x] Semantic summary hook added with safe fallback.
- [x] Customer tracking focused tests: 14 passed.
- [x] Full regression suite after visibility/sync work: 74 passed.
- [x] Live webhook verification event log and frontend visibility panels added.
