# Event rules and API facts (gathered 3 December 2026)

Everything here was read on the day from the hackathon platform and from the vendors' own docs. Credit and coupon codes are on the platform's Resources tab and are deliberately not copied here.

## Event

Source: https://iterate.inc/arctic-express-hackathon?tab=resources

- **Submission deadline: 18:00 Thursday 3 December.** Submit a 2-minute demo video (mandatory, on YouTube), a short description and the link to a **public** GitHub repo. The jury assesses the live presentation, not the video.
- Main track, Keenable × CREEM: "every builder and hacker has to build with both CREEM and Keenable at the same time." Top-40 qualification is based only on the main track.
- Main-track criteria, 20 points each: technical execution ("does it work, is the code solid?"), CREEM + Keenable integration ("are both tools central to the product?"), business logic ("would someone pay for it, does the pricing make sense?"), creativity, demo ("does it run?").
- Round 1 at 18:15: 6 rooms of 8 teams, 3 minutes per team, pitch and demo 1:30 (live or recorded), then Q&A 1:30. The top 2 of each room go to the final at 20:00: 12 teams, 2:30 on stage, called one by one.
- Boat challenge, "Anti-SaaS": judged only on technical novelty (50%) and explanation with a live demonstration (50%). Boat must be "part of how the project works", and every "faster, smaller or more" claim needs a baseline and a rerunnable script. Judged by Boat's CTO before 18:15, in its own room.
- Verda challenge: "at least one Verda service runs your solution, not only a side feature". Document the process from first idea to prototype and why each Verda product was chosen, then post a summary link in Verda's Discord channel. Top 3 share €10,000 in credits.
- Rules: build entirely during the event with no prior commits, credit open-source libraries, APIs and models, use sponsor APIs per their terms.
- Credits per builder: Keenable $300, Anthropic $100 (active 3 Dec 08:00 to 6 Dec 23:59), Verda €500 per redeemed code, Boat's $100 plan free for one month (cancel afterwards), CREEM $10,000 of fee-free volume.

## Keenable

Source: https://docs.keenable.ai (pages `products/monitors.md`, `guides/monitor-webhooks.md`, `guides/create-a-monitor.md`, `api-reference/search.md`, `api-reference/fetch-post.md`, `select.md`, `sdks/python.md`, `credits.md`, `rate-limits.md`).

- Base `https://api.keenable.ai`, header `X-API-Key`. Python: `pip install keenable`, `Keenable()` reads `KEENABLE_API_KEY`; `AsyncKeenable` has the same methods.
- Search: `POST /v1/search`. Only `query` is required. Other fields: `mode` (`pro` default, `realtime`), `max_results` (1–50), `snippet_max_length`, `published_after` / `published_before` (date or relative such as `7d`), `site`, `exclude_domains`, `moderation`, `objective`. Unknown fields return 400. Results carry `title`, `url`, `snippet`, `published_at`.
- Fetch: `POST /v1/fetch` with `urls` (up to 20), `content` (`prompt`, `max_chars`, `schema`) and `retrieval.max_age_hours` (nested, not top level; `0` forces a live read). One result per URL, with `content` or `error`.
- SELECT has no REST endpoint for keyed accounts. It is an MCP server at `https://select.keenable.ai/mcp`.
- Monitors: `POST /v1/monitors` with `search.query`, optional `schedule` (`{"type": "interval", "value": "1d"}` or cron), `webhook` (`url`, `events`, e.g. `monitor.result.found`) and `metadata`. A search monitor without a schedule runs only when triggered. Results by webhook or `GET /v1/monitors/{id}/results`. SDK: `client.monitors.create / results / trigger / pause / delete`.
- Monitor limits: free for now, 100 active per organisation, 120 Monitors API requests a minute, runs at least 10 minutes apart. A monitor is disabled after 10 failed runs in a row.
- Monitor webhooks follow Standard Webhooks: headers `webhook-id`, `webhook-timestamp`, `webhook-signature` (`v1,<base64>`), HMAC-SHA256 over `id.timestamp.rawbody` keyed by the base64 part of the `whsec_` secret. Reject timestamps more than 5 minutes off. The secret is returned only in the create response. Python helper: `verify_webhook(body, headers, secret)`. Answer 2xx within 15 seconds; deduplicate on the event `id`.
- Pricing: 100,000 free requests a month, then $4 per 1,000.

## Halo (White Circle)

Sources: https://github.com/whitecircle/halo, https://whitecircle.com/halo/docs.md, https://whitecircle.com/research/halo.md

- An open-source distributed training framework on the Hugging Face stack (Transformers, TRL, Accelerate): SFT, DPO, KTO, GRPO and async multi-turn RL with environments, reward models and embeddings, on dense models and many MoE families.
- Run as a container: `docker pull public.ecr.aws/whitecircle/halo:<tag>`, then `halo launch sft <config.yaml>`.
- Licence: Apache 2.0 with added terms. Offering Halo's training "to third parties as a service" is free up to US $20M of such revenue in 12 months. Models trained by anyone above $20M of annual revenue must carry a "Trained with Halo" credit. This product offers Halo training to its users, so the first term applies.
- Halo is a training framework, not an agent or a hosted API. The product uses it as the engine for post-training experiments.
