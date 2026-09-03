# WhatsApp Sales Assistant (eCommerceX)

This is an **eCommerceX-only fork** of `WhatsApp_Sale_Assistance`.

Do **not** run this against the live eBitans WhatsApp bot. The original project stays at:

`/Volumes/Video_ext/Projects/WhatsApp_Sale_Assistance`

## What this fork does

- Greets the customer and introduces the sales agent as eCommerceX staff
- Answers about/features/pricing in 1–2 lines with website, admin intro video, and pricing links
- Sends a separate personalized offer after a price question
- Follows up after 2 hours if the customer asked price and did not reply
- Saves unknown questions to Learning Center (superadmin) instead of guessing
- When you resolve a missing question, that answer is queued back to the customer and reused next time

## Setup

Copy env values from your eCommerceX Laravel/admin stack (not the eBitans `.env`):

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Required eCommerceX settings:

- `EBITANS_LARAVEL_API_BASE_URL` → eCommerceX Laravel origin (example: `https://unknown.ecommercex.store`)
- `ECOMMERCEX_WEBSITE_URL` → `https://ecommercex.store`
- `ECOMMERCEX_PRICING_URL` → `https://ecommercex.store/pricing`
- `ECOMMERCEX_ADMIN_INTRO_VIDEO_URL` → dashboard intro video
- `WHATSAPP_GATEWAY_*` → a **separate** gateway tenant from eBitans

Point eCommerceX admin `WHATSAPP_BOT_API_URL` at this service, not the running eBitans bot.
