Fresh Start Reference Note

Date:
- 2026-04-08

Purpose:
- The sales/support bot behavior had become messy due to accumulated prompt rules, knowledge layering, static reply logic, and memory extraction complexity.
- This note preserves the main file map before the clean reset so we can revisit old logic later if needed.

Key files from the previous setup:
- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/app.py`
  - Main webhook/chat flow
  - Sales/support reply generation
  - Duplicate reply suppression
  - Handoff flow and scheduler wiring

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/lead_memory_manager.py`
  - Structured memory extraction
  - Package inference
  - Memory context building
  - Summary/archive lifecycle

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/sales/knowledge.py`
  - Sales training knowledge
  - Pricing/package guidance
  - FAQ behavior notes

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/sales/static_replies.py`
  - Sales static reply rules
  - FAQ keyword matching
  - Greeting/gender heuristics

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/sales/prompt.py`
  - Sales system prompt
  - Tone/rules/package-fit instructions

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/support/knowledge.py`
  - Support troubleshooting guidance
  - Feature usage help

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/support/static_replies.py`
  - Support static replies

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/auto_rules.py`
  - Auto tags
  - Follow-up scenario logic

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/tag_followup_templates.py`
  - Tag-based follow-up texts

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/review_queue_manager.py`
  - Review queues
  - Handoff/manual/abusive/dropped queue logic

- `/Users/hasib/Desktop/admin/WhatsApp_Sale_Assistance/bot/handoff_rules.py`
  - Handoff state
  - Handoff reminder support

Recommended future recovery path:
- If we need old behavior later, use git history for the above files.
- Re-introduce logic selectively, not by copying everything back at once.

Fresh-start direction chosen now:
- Keep memory simple and user-fact-based
- Keep sales knowledge concise and accurate
- Keep static replies minimal and fallback-only
- Avoid layered rules that compete with each other
