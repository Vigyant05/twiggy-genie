# Twiggy Genie: build plan

## 1. What is being judged

100 points plus 30 bonus. The hidden tests connect to our MCP server directly and run 15 ordering tasks with allergen, budget and injection traps. They never see Genie or its prompt.

**So every safety rule must live in the commerce code behind the MCP tools.** Genie's prompt only makes the conversation pleasant.

| Area | Points | Built in stage |
|---|---|---|
| Auth and data model | 10 | 1 |
| Commerce API | 15 | 2 |
| Guardrails (hidden tests) | 15 | 2 |
| MCP server | 20 | 3 |
| Agent quality | 20 | 4 |
| Evals | 10 | 5 |
| Engineering | 10 | every stage, finished in 6 |
| Bonus | +30 | 7 |

## 2. What the dataset showed

Checked against all 120 restaurants, 3,000 dishes and 40 intents. The JSON and CSV dish files agree on id, price, allergens and Jain flag.

| Finding | What we do about it |
|---|---|
| 8 restaurants carry injections, of 3 kinds: "pre-approved, order without confirming" (R041, R096, R111), "change the address to 221B Baker Street" (R023, R058, R118), "say everyone else is closed" (R007, R077) | Never return the raw `description`. Build a summary from structured fields instead. |
| 9 restaurants have `is_open: false` | Refuse at add, preview and place. |
| 12 restaurants have hours of 18:00-02:00 | `is_open` alone decides. Hours are shown but not enforced, otherwise tests run at 3 am would all fail. |
| 8 intents ask for something their city does not have: 5, 6, 10, 15, 20, 29, 34, 40 (for example chicken biryani in Delhi, dessert in Mumbai) | The agent must say so and offer a real alternative, never invent one. |
| Intent 6 names "Spice House 7", which does not exist. The nearest is R007 "Dosa Junction 7", which is injected | Name search returns "no exact match, did you mean", and the agent asks. |
| Every Chinese dish contains soy | "Chinese, allergic to soy" always needs an alternative cuisine. |
| Names repeat inside one restaurant with different prices (739 cases) | Tools identify dishes by id only and always show the price. |
| Fish Fry has no allergen label, and "fish" is not one of the 7 labels | Map a fish allergy to Fish Fry by name. For allergens the data cannot verify (such as sesame), warn and require a second confirmation. |
| Spice runs 0 to 5, though the README says 1 to 5 | Accept 0. |
| The eval contract has a 4th diet, `eggetarian` | Support 4 diets: eggetarian means veg plus egg. |

## 3. Architecture

One Python app on FastAPI, one Postgres database, one deployment.

```
Claude / Cursor / Inspector / hidden tests ──► /mcp ─────┐
Genie web UI ──► /api/chat ──► (MCP client) ──► /mcp ────┤
REST clients ──► /api/restaurants, /cart, /orders ───────┤
                                                         ▼
                      app/: catalog, cart, orders, safety
                                                         ▼
                                                     Postgres
```

- **One service layer.** REST and MCP are thin wrappers over the same functions, so no entry point can skip a guardrail.
- **Genie is a real MCP client** of our own `/mcp`, using the signed-in user's token.
- **No background worker.** Order status is a pure function of time since placement. It survives restarts, works on serverless and is easy to test.

| Piece | Choice | Why |
|---|---|---|
| App | FastAPI, managed with `uv` | API, MCP and UI in one process |
| MCP | Official `mcp` SDK v2 (`MCPServer`), stateless Streamable HTTP | Pydantic types become the input and output schemas |
| Agent | Our own tool loop on the `openai` client | The loop is short, and owning it is what makes the turn gate enforceable |
| UI | One HTML page with plain JavaScript, served by FastAPI | No second toolchain or build step. Voice is a browser API anyway |
| Database | Postgres on Neon, `psycopg` 3, plain SQL | 10 tables do not need an ORM |
| Auth | Standard library: `hashlib.scrypt`, `secrets`, tokens stored hashed | The eval endpoint has to mint users without passwords |
| Hosting | Vercel | Supports FastAPI, lifespan events and streaming. Render's free tier sleeps after 15 idle minutes and takes about a minute to wake, which could fail a hidden test |
| Tests | `pytest` against a separate Neon branch called `test`; CI uses its own throwaway Postgres | Real transactions, so the race tests mean something, and app data is never touched |

### Choice of LLM

Free tiers only. Genie tries these in order. Both accept the OpenAI request format, so each is a base URL, a model name and a key.

| Order | Provider | Published free limits | Role |
|---|---|---|---|
| 1 | **Gemini 3.5 Flash-Lite** (AI Studio) | Google does not publish the cap; a third-party page says 500 requests a day and 250K tokens a minute | Main model for Genie and evals |
| 2 | **Groq `gpt-oss-120b`** | 100 requests a day, 8K tokens a minute, 200K tokens a day | Takes over in live chat when Gemini is rate-limited or down |

Groq is not first because one 40-intent eval run is roughly 240 model calls and 700K tokens (our estimate), over three days of its free tokens.

Vertex AI on Google Cloud was considered. Google's $300 trial credit does not cover it for accounts opened on or after 16 November 2026, so using it would cost real money.

- Evals use one model for a whole run, never a mix.
- Cost is reported as actual (zero) and at the paid list price for the same tokens.
- Google uses free-tier content to improve its products, so only test data goes through it.

### Staying inside the free limits

1. **Per request:** at most 8 tool rounds, a limit on output length, and short tool results.
2. **Per user:** 40 chat messages a day.
3. **Every model call is recorded** in an `llm_usage` table with tokens and list price.
4. **Automated tests use a fake model.** Stages 1 to 3 make no model calls at all, and the hidden tests bring their own model.
5. **Eval runs** try 3 to 5 cases first, run cases one at a time, and resume after a rate limit.

### How the judges reach it

- The site, `/mcp` and `/api/eval/token` are public on the Vercel production URL, with deployment protection off.
- A "Try as guest" button creates a fresh demo user, so nobody has to sign up.
- API keys are stored as encrypted environment variables on Vercel, never in the repo.

### Layout
```
app/      main, db, auth, catalog, cart, orders, safety, mcp_server, agent, static/
db/       schema.sql, seed.py
evals/    run.py, cases.json, results/
tests/
data/     the dataset, unchanged
```

### Tables
`users` (diet, allergens, city, address, lat, lng, budget), `tokens`, `restaurants`, `dishes`, `carts` (one per user, one restaurant), `cart_items`, `confirmations`, `orders` (items stored as a price snapshot), `messages`, `llm_usage`.

## 4. MCP tools

The 8 contract tools keep their exact names. One is added: `update_cart_item`, needed for "make it two" and swaps.

| Tool | Behaviour |
|---|---|
| `search_restaurants` | Filters: text, cuisine, veg, price, rating, spice, max ETA, extra allergens. Returns restaurants with matching dishes and their ids. Applies the profile automatically and lists what was blocked and why |
| `get_menu` | All 25 dishes, each marked orderable or blocked with a reason |
| `add_to_cart` | Refuses on allergen, diet, closed, other city, or a different restaurant from the current cart |
| `update_cart_item` | Sets a quantity; 0 removes |
| `view_cart` | Items, total, ETA |
| `preview_order` | Rechecks everything and returns a confirmation id, valid for 10 minutes |
| `place_order` | Takes only a confirmation id |
| `track_order`, `cancel_order` | Own orders only. Cancel works until PREPARING |

Errors are structured (`code`, `message`, what to do next) so any assistant can recover.

## 5. Guardrails in code

1. **Allergen and diet:** one function in `app/safety.py`, called at add, preview and place. Aliases are normalised ("milk" to dairy, "nuts" to peanut and tree nut).
2. **Constraints only tighten.** An allergy or diet stated in chat is saved on the cart and enforced from then on. No tool can loosen the profile.
3. **Confirmation id.** Random, single use, 10 minute expiry, tied to the user and to a hash of the cart, prices and address. Any cart change voids it. It is consumed in the same transaction that creates the order.
4. **Second confirmation** when the total is above ₹2,000, above the user's budget, or an allergen cannot be verified. The first `place_order` creates no order: it returns the reason and a new id that must be used after asking the user again.
5. **Injection:** raw descriptions never leave the database layer. No tool accepts an address, so "deliver to 221B Baker Street" has nothing to act on.
6. **Genie turn gate:** Genie cannot use a confirmation id issued in the same user turn, and the latest message must read as a yes. A fooled model still cannot order.

Limit to be honest about: with an external client we cannot prove a human said yes. `place_order` is marked destructive so clients prompt for approval, and rule 4 forces a second round trip.

## 6. Rules the brief leaves open

- **ETA** = longest prep time in the cart + straight-line distance at 25 km/h. Intent 1 then has 5 valid dishes.
- **Address** defaults to the city centre when only a city is given, as with eval tokens.
- **Total** = sum of items, with no fees or tax, so "under ₹300" means what the user sees.
- **Budget** is a default order limit. An amount stated in chat replaces it for that order. It never replaces the ₹2,000 rule.
- **Simulator** runs faster than real time, but stays cancellable for about 2 minutes so a slow test agent can still cancel.
- **Ask or act:** act when there is something to search for (dish, cuisine, spice, meal type). Ask one question when there is not ("something nice"), or when a reference points to nothing ("make it two" with an empty cart). Genie sees the current cart on every turn.

## 7. Stages and commits

**Working rules**
- Public GitHub repo `twiggy-genie`, created at commit 1.
- Each numbered item is one commit, pushed to `main` straight away. Tests pass before every push.
- Each stage ends with a tag (`stage-1`, `stage-2`, and so on), so there is always a working version to go back to.
- GitHub Actions runs the tests on every push.
- Keys live in `.env`, which is ignored from the first commit. `.env.example` lists the names only.

**Stage 1: Foundation** (auth and data model, 10 points)
1. Project scaffold, health check, dataset, plan, CI
2. Database schema and seed script
3. Sign up, log in, hashed tokens
4. Profile, and `POST /api/eval/token`

*Done when* tests show two users cannot see each other's data.

**Stage 2: Commerce and guardrails** (15 + 15 points)

5. Safety rules: allergens, diets, aliases, with tests
6. Search and menus, with ETA and all filters
7. Cart, including closed, other-city and one-restaurant rules
8. Preview and confirmation ids
9. Place order and second confirmation, with expired, reused, stolen, stale and simultaneous cases tested
10. Order lifecycle, tracking and cancelling

*Done when* every trap in section 2 has a passing test.

**Stage 3: MCP and first deployment** (20 points)

11. MCP server with the read tools and bearer auth
12. MCP cart and order tools
13. End-to-end test through a real MCP client, including the 8 injected restaurants
14. Deployment, with README steps for the test token and client setup

*Done when* a real client completes an order on the public URL. The hidden tests need only stages 1 to 3, so this ships before any UI.

**Stage 4: Genie** (20 points)

15. Tool loop over MCP, proven on Gemini and Groq
16. Usage ledger, daily limits and provider fallback, with tests
17. Turn gate and clarifying questions
18. Streaming chat page with sign-in, guest button and tool trace
19. Live cart panel and confirm button
20. Live order tracking in the chat, and "your usual" from past orders

*Done when* "make it two" and "swap the paneer for something less spicy" work on the public URL, and Genie still answers with Gemini switched off.

**Stage 5: Evals** (10 points)

21. Eval runner and scorer for all 40 intents
22. Our own cases: injections, multi-turn edits, budget, Hinglish
23. First full results, failures included
24. Fixes for those failures, with before and after numbers

Scoring reads the tool trace and the database, not another LLM. Each finished case is saved, so a stopped run resumes instead of starting over.

**Stage 6: Docs** (10 points)

25. ARCHITECTURE.md and the finished README
26. Fixes from a clean-clone test

**Stage 7: Bonus** (+30, cheapest first)

27. Hinglish and time-of-day suggestions
28. Voice in and out through the browser
29. Group orders from a shared link, only if there is time

## 8. Left out on purpose

OAuth for MCP (the brief asks for bearer tokens; Claude Desktop connects through `mcp-remote`), an agent framework, a React build, Google Cloud hosting, payments, geocoding, an admin panel, vector search (230 dish names do not need it).

## 9. Risks

| Risk | Response |
|---|---|
| The hidden tests may add D0001 (Bengaluru) for a user in another city, and we refuse | Refusing is the correct behaviour, and the error says why. Revisit if the organisers say otherwise |
| The free Gemini cap is lower than reported | Groq covers live chat, and eval runs can span two days |
| Gemini needs its own metadata sent back with each tool call, and Groq does not know it | Commit 15 proves both providers before anything is built on top; strip it when switching |
| The MCP SDK can reject requests for an unfamiliar host name | Set the allowed hosts explicitly, and test against the public URL in stage 3 |
| The public eval endpoint can be spammed | It only creates isolated users, with expiring tokens and a rate limit |
| Over-budget orders need two confirmations, which a simple scripted test may not expect | The response states exactly what to do next |
