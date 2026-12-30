# eCommerceX WhatsApp Sales Assistant

A WhatsApp sales assistant for **eCommerceX**. Customers message the business on WhatsApp; the service greets them, answers product and pricing questions, and keeps the conversation moving toward a sale. Staff can review leads, follow up, and fill gaps when the assistant does not know an answer.

The assistant replies in Bangla and presents itself as eCommerceX sales staff.

**Status:** In development / in progress. This repository is the in-progress eCommerceX_sales project: a WhatsApp sales assistant connecting Python services with a Laravel API.

## What it does for customers

- Greets the customer and introduces a named eCommerceX sales executive.
- Answers questions about the platform, features, and pricing in short replies, with links to the website, admin intro video, and pricing page.
- Describes the website service, including custom and theme-based stores and monthly, yearly, or one-time payment options.
- Shares demo or reference links when a customer asks to see examples.
- After a price question, sends a separate personalized yearly-plan offer.
- Schedules a follow-up two hours later if the customer asked about price and did not reply.
- If a question is unclear or unknown, tells the customer it will check and get back to them, and records the question for staff review.
- When staff resolve that question, the answer is sent back to the customer and reused if the same question comes in again.

Incoming WhatsApp messages arrive through a gateway webhook. The service can also accept sales chat requests over HTTP for testing.

## Laravel API

The Python sales service talks to a Laravel API that lives outside this repository. That connection is used for:

- Admin dashboard login. The bundled frontend checks the Laravel session, and this Flask app exchanges a login code with the Laravel API before setting the admin session cookie.
- Live subscription plans. Sales replies can load current packages from the Laravel plans endpoint, then fall back to the local package catalog if that request is unavailable.
- Live client showcase links. Sales prompts can read showcase URLs from the Laravel API, with optional local fallbacks for development.
- Sales reply-engine setting. When remote sync is enabled, the Python service can read the active reply engine from the Laravel API.

The Laravel application itself is not included here. The Flask app and SQLite database can still run locally. The authenticated admin dashboard depends on a Laravel session.

## Operator tools

The same Flask app serves a bundled admin dashboard. Authenticated staff can:

- Review leads, conversation history, tags, and follow-up plans
- Resolve unanswered questions in the Learning Center
- Pause automated replies and take over a conversation
- Run campaigns and inspect sales analytics

## Stack

| Layer | Technology |
| --- | --- |
| Language | Python |
| Web framework | Flask |
| Production server | Gunicorn |
| Database | SQLite by default; PostgreSQL supported |
| External API | Laravel API for admin auth, live plans, showcase links, and reply-engine sync |
| Messaging | WhatsApp gateway webhooks and outbound send APIs |
| Optional language-model APIs | OpenAI, used for intent analysis, some reply generation, and voice-note transcription when an API key is configured |
| Admin UI | Prebuilt static frontend served by Flask |
| Tests | Python `unittest` |

If an OpenAI API key is absent, the sales flow uses local analysis and prepared replies.

## Repository layout

```text
app.py                 Flask app, WhatsApp webhooks, and chat routes
bot/                   Sales logic, leads, follow-ups, Learning Center, and admin APIs
bot/sales_v2/          Current eCommerceX sales conversation flow
frontend_dist/         Built admin dashboard
data/                  Training content
tests/                 Automated tests
requirements.txt       Python dependencies
Procfile               Gunicorn start command
.env.example           Environment variable template
```

## Local setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env` with the values for your environment, then start the app:

```bash
python3 app.py
```

The process listens on the port set by `PORT` or the app port setting. For a production-style start, use the Gunicorn command in `Procfile`.

SQLite is the default database. PostgreSQL can be used by configuring the database connection described in `POSTGRES_MIGRATION.md`.

To connect this service to the Laravel API, set the Laravel base URL in `.env`. A token is optional and is sent only when configured. If the Laravel base URL is empty, sales replies use the local package catalog and any configured showcase fallbacks.

## Tests

```bash
python3 -m unittest discover -s tests
```
