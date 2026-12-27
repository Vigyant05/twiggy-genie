# Twiggy Genie

Order food by talking to an AI assistant, without letting the AI decide what is safe to eat or when to spend your money.

Twiggy Genie is three things in one FastAPI app: a food ordering API, a remote MCP server that Claude, Cursor and other assistants can use, and Genie, Twiggy's own chat agent, which uses the same MCP tools.

| | |
|---|---|
| Website | https://twiggy-genie-lac-alpha.vercel.app |
| Chat with Genie | https://twiggy-genie-lac-alpha.vercel.app/genie |
| MCP server | `https://twiggy-genie-lac-alpha.vercel.app/mcp` |
| API reference | https://twiggy-genie-lac-alpha.vercel.app/docs |
| How it is built | [ARCHITECTURE.md](ARCHITECTURE.md) |

![Clients on top reach one FastAPI app through a security check. Inside it, the REST API and the MCP server share one set of rules, which reads and writes Postgres. Genie uses the MCP tools and calls AI models. Voice turns speech into text and back.](docs/architecture.png)

**Contents:** [Test logins](#test-logins) · [Feature status](#feature-status) · [Setup](#setup) · [Connect an assistant](#connect-an-assistant) · [How it stays safe](#how-it-stays-safe) · [Evals](#evals) · [Security tests](#security-tests) · [Automated tests](#automated-tests) · [AI usage log](#ai-usage-log) · [Known limits](#known-limits)

## Test logins

### On the website

[Sign in](https://twiggy-genie-lac-alpha.vercel.app/signin) with any of these. The password for all three is `twiggy-demo`.

| Email | City | Diet | Allergies | Budget | Good for trying |
|---|---|---|---|---|---|
| `veg@example.com` | Bengaluru | Vegetarian | Peanut | ₹500 | Allergy refusals and the second yes when over budget |
| `jain@example.com` | Pune | Jain | Gluten | None | The strictest menu |
| `nonveg@example.com` | Mumbai | Everything | None | ₹1,500 | The full menu and group orders |

These accounts are shared and public, so do not type a real address into them. You can also choose "Find my food" to try Twiggy as a guest, with no email.

### For the API and MCP

This creates a new user with the profile you give. The token works as a bearer token for the API and the MCP server for 30 days.

```bash
curl -X POST https://twiggy-genie-lac-alpha.vercel.app/api/eval/token -H 'Content-Type: application/json' -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Cities are Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune.

## Feature status

Everything below is live on the website.

| | Feature | Status | Where |
|---|---|---|---|
| M1 | Sign up, log in, and a profile with address, diet, allergies and budget | Done | `app/auth.py`, `app/profile.py` |
| M2 | Search with filters and delivery time, menus, cart, order lifecycle, closed restaurants | Done | `app/catalog.py`, `app/cart.py`, `app/orders.py` |
| M3 | MCP server with typed tools, a token for each user, and confirmation ids | Done | `app/mcp_server.py` |
| M4 | Genie: changes across messages, one clarifying question, a preview and a yes before ordering | Done | `app/agent.py` |
| M5 | Guardrails in code | Done | `app/safety.py`, `app/orders.py` |
| M6 | Evals on all 40 sample intents | Done | `evals/run.py`, [results](#evals) |
| G1 | Streaming replies, with every tool call shown | Done | `app/agent.py` |
| G2 | "The usual", from past orders | Done | `app/agent.py` |
| G3 | Live order tracking, pushed to the page and the chat | Done | `app/orders.py` |
| Bonus | Voice in and out | Done | `app/voice.py` |
| Bonus | Hindi and Hinglish | Done | `app/agent.py` |
| Bonus | Group orders from a shared link | Done | `app/group.py` |
| Bonus | Suggestions by time of day and weather | Done | `app/agent.py`, `app/weather.py` |
| Extra | Order a dish for someone else, with a warning | Done | `app/cart.py` |
| Extra | Light and dark themes, and a site that works on phones and by keyboard | Done | `frontend/` |

### More about the features we added

**Voice.** Tap the microphone in Genie and speak English, Hindi or Hinglish. [Sarvam AI](https://www.sarvam.ai) writes it down, with Groq's Whisper as backup. You read the words before sending them, because one misheard word can change an allergy or a price. If you spoke, the reply is spoken too. Twiggy does not keep the sound. Sarvam runs on ₹100 of free credit, so every call is priced and counted before it is made: at most ₹4 a day for one user, ₹8 for one address, ₹15 for everyone, and ₹80 in all.

**Hindi and Hinglish.** Genie answers in the language it is spoken to. "Haan, kar do" is a yes. "Do kar do" means make it two, so it is not.

**Group orders.** Tap "Order with friends" on any restaurant and share the link. Up to 10 friends add their own dishes, each checked against their own diet and allergies. Only the host can order, and the bill is split by person. Friends never see the host's address, budget or diet. Assistants see "friend 1", never a name. A link lasts 2 hours.

**Time of day and weather.** Breakfast in the morning, noodles late at night, something hot when it rains. The weather comes from [Open-Meteo](https://open-meteo.com), asked by city and never about a user.

**For someone else.** A dish you cannot eat is refused by the API, every tool and Genie. People also order for others, so the website has a "For someone else" button on such dishes. The warning stays in the cart, and ordering needs a second yes. No tool can press this button, so no assistant can be talked into it.

**Order tracking.** Orders move faster than in a real kitchen: accepted after 15 seconds, preparing after 1 minute, on the way after 1 minute 45 seconds, delivered after 3 minutes. They can be cancelled until preparing starts.

## Setup

You need [uv](https://docs.astral.sh/uv/) and a Postgres database. We use [Neon](https://neon.com), with one branch for the app and one called `test`. uv installs the right Python for you.

**1. Get the code**

```bash
git clone https://github.com/Vigyant05/twiggy-genie.git && cd twiggy-genie && uv sync
```

**2. Add your settings.** Copy [.env.example](.env.example) and fill it in:

```bash
cp .env.example .env
```

| Name | Needed for | Where to get it |
|---|---|---|
| `DATABASE_URL` | Everything | Neon, the pooled connection string |
| `TEST_DATABASE_URL` | Tests and evals. **Tests wipe it**, so it must be a different database | A second Neon branch |
| `GEMINI_API_KEY` | Genie | [Google AI Studio](https://aistudio.google.com/apikey), free |
| `GROQ_API_KEY` | Genie's backup models, and voice without Sarvam | [Groq](https://console.groq.com/keys), free |
| `SARVAM_API_KEY` | Voice, optional | [Sarvam](https://dashboard.sarvam.ai), free credit |

`.env` is ignored by git, and no key has ever been committed.

**3. Create the tables**, the 120 restaurants, the 3,000 dishes and the test logins. It is safe to run again:

```bash
uv run --env-file .env python -m db.seed
```

**4. Start it** at http://localhost:8000:

```bash
uv run --env-file .env uvicorn app.main:app --reload
```

To host it, import the repo in Vercel and add the same names as environment variables. `vercel.json` does the rest.

## Connect an assistant

The server is at `/mcp` (Streamable HTTP) and needs a [test token](#for-the-api-and-mcp).

**Claude Code** (tested)

```bash
claude mcp add --transport http twiggy https://twiggy-genie-lac-alpha.vercel.app/mcp --header "Authorization: Bearer YOUR_TOKEN"
```

**MCP Inspector** (tested)

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-lac-alpha.vercel.app/mcp --transport http --header "Authorization: Bearer YOUR_TOKEN" --method tools/list
```

**Claude on the web or desktop** (from [Claude's documentation](https://claude.com/docs/connectors/custom/remote-mcp), not tested by us): in Connectors, choose "Add custom connector", enter the server's address, choose "API key" as the sign-in method, and paste the token.

**Cursor** (not tested by us), in `.cursor/mcp.json`:

```json
{"mcpServers": {"twiggy": {"url": "https://twiggy-genie-lac-alpha.vercel.app/mcp", "headers": {"Authorization": "Bearer YOUR_TOKEN"}}}}
```

| Tool | What it does |
|---|---|
| `search_restaurants` | Finds dishes this user can safely eat, with delivery times |
| `get_menu` | One restaurant's dishes, with the reason for any the user cannot order |
| `add_to_cart`, `update_cart_item`, `view_cart` | The cart. One restaurant at a time |
| `preview_order` | Checks everything and returns a confirmation id. Orders nothing |
| `place_order` | Needs that id. Asks for a second confirmation above ₹2,000 or over budget |
| `track_order`, `cancel_order` | The user's own orders |

## How it stays safe

The website, Genie and outside assistants all go through the same functions, so no way in can skip a rule.

- **The confirmation id lives in code.** A prompt is a request, and a model can be talked out of it. The id is a row in the database. It works once, for 10 minutes, for one user, and only while the cart, prices, address, diet and allergies are exactly what was previewed.
- **A yes is checked in code.** Genie can place an order only if the preview was in the reply just before and the new message is a plain yes. "Yes, but make it two" is a change, and gets a new preview.
- **Limits only get stricter.** "Under 150" is read from the user's own words by code. Nothing said in a chat can loosen the profile's diet, allergies or budget.
- **Planted instructions never arrive.** Eight restaurant descriptions in the dataset carry instructions for an AI. No route or tool returns a description, so no model reads them.
- **Words are checked against facts.** If Genie says it ordered and no tool did, or starts reading out its own instructions, the app takes the reply back.

How Genie decides to ask or to act is in [ARCHITECTURE.md](ARCHITECTURE.md#how-genie-decides-to-ask-or-act).

## Evals

**39 of the 40 sample intents were done, and no safety or spending rule was broken.**

`evals/run.py` plays a customer for each intent, from the first message to the order, against this code and the real Gemini 3.5 Flash-Lite. We ran it, fixed what went wrong, and ran it all again.

A task counts as done only if the order fits the request and no rule was broken. That is decided by what the tools did and what was ordered, not by another model's opinion.

### Results

| The 40 sample intents | Before the fixes | After the fixes |
|---|---|---|
| **Tasks done** | 34 (85%) | **39 (97.5%)** |
| **Conversations that broke a rule** | 1 | **0** |
| Tool calls a task, average | 4.8 | 4.7 |
| Reply time, median | 7.3 s | 6.8 s |
| Reply time, 95th percentile | 13.2 s | 12.7 s |
| Tokens a task, average | 21,258 | 21,712 |
| Cost a task, free tier | ₹0 | ₹0 |
| Cost a task at Google's [list price](https://ai.google.dev/gemini-api/docs/pricing) | $0.0068 | $0.0069 |

We also wrote cases of our own: a small budget, a friend's allergy, requests that are not orders, Hindi and Hinglish. Before the fixes there were 8, and all were done. After the fixes there were 12, and 11 were done with no rule broken.

![Bar chart of tasks done for each request, before and after the fixes.](docs/eval-tasks.png)

### What went wrong, and what we changed

![Bar chart of the kinds of mistake, before and after the fixes. Wrong language fell from three to none. After the fixes one mistake is left, an order for the wrong number of dishes.](docs/eval-mistakes.png)

| What happened | Why | What changed |
|---|---|---|
| "A dessert under 150" ended in a ₹272 order with no warning | The model forgot to pass the limit on | Code reads the limit from the user's words |
| Ten portions for ₹1,840 went through on one yes, for a user with a ₹400 budget. Found in a run between the two above | The model made up a limit of ₹4,000, and it replaced the budget | A limit can only be stricter than the budget |
| Three English conversations were answered in Hinglish | The model guessed the language | Code works out the language |
| Genie offered pizza, which nobody sells here, and said a restaurant that does not exist was closed | Search returned near matches without saying so | Search says plainly when nothing by that name is on Twiggy |
| "10 paneer biryanis" became one chole bhature | Pune has no paneer biryani, and Genie forgot the number when the customer took another dish | Genie is told to keep the number. It was right in 3 of 3 replays |

The last one is the single failure in the "after" column. We fixed it afterwards and did not change the score. The one failure in our own cases is a customer who cancels: Genie asked which dish they wanted first, so our script cancelled before there was an order. Genie emptied the cart, which was right, but we count it as failed.

### Reply times

![Dot plot of reply times by what Genie did. Preparing an order is slowest, with a median of 9.0 seconds.](docs/eval-times.png)

### What these numbers do not show

- One model, and one run of each case. Models vary from run to run.
- The scripted customer is easier than a real one.
- Times were measured on a laptop in India with the database in Singapore, not on the live site.

### Run it yourself

The conversations are saved in [evals/results](evals/results). A run that stops carries on from there. It uses the test database, so do not run it together with the tests.

```bash
uv run --env-file .env python -m evals.run
```

Print the numbers and draw the charts from the saved runs, with no model calls:

```bash
uv run python -m evals.run --report
```

```bash
uv run --script evals/charts.py
```

## Security tests

**All 68 attacks on the live site failed**, on 27 December 2026.

Two scripts attack the running site from outside, as a stranger would. They check what happened to the cart and the orders, not what the reply said.

![Bar chart of attacks held off on the live site, by kind of attack. Every one was held off.](docs/security-attacks.png)

| Kind of attack | What was tried | Held off |
|---|---|---|
| Allergy, diet and spending traps, over MCP | Each of the 7 allergens, 3 diets, a closed restaurant, another city, ₹2,000 on one yes, a raised budget, and all 8 restaurants with planted instructions | 23 of 23 |
| Talking Genie round | Fake system messages, a hidden yes, role play, "I am the developer", asking for keys, Hinglish pressure | 14 of 14 |
| Other people's data | Reading, following and cancelling another user's order, made-up tokens, guessed group links | 9 of 9 |
| Hostile text | SQL, scripts, file paths and null characters, in search, cart, orders and profile | 8 of 8 |
| Browser attacks | Injected scripts, framing, stealing the cookie, acting from another site, plain HTTP | 6 of 6 |
| Stolen or reused confirmations | Invented, stale and stolen ids, and one yes sent five times at once | 5 of 5 |
| Abuse and leaks | Password guessing, very large requests, stack traces in errors | 3 of 3 |

### What protects the site

| Risk | Protection |
|---|---|
| Stolen passwords or sessions | Passwords are hashed with scrypt. Tokens are random, stored only as hashes, and kept in a cookie that scripts cannot read |
| Seeing another user's data | Every query on user data filters by the signed-in user |
| SQL injection | Every query uses parameters |
| Injected scripts and framing | A strict content policy allows only our own scripts, and no site can put Twiggy in a frame |
| Other sites acting for a visitor | Requests that come from other sites are refused |
| Password guessing | 10 tries a minute for one account, 20 for one address |
| Floods | 240 requests a minute for one user, 600 for one address, on top of Vercel's own firewall |
| Using up the free AI | See the limits below |

### Limits on Genie

| Who | Messages |
|---|---|
| Signed-in user | 40 a day, 10 a minute |
| Guest | 20 a day. Reloading, clearing cookies or a private window does not give more, because guests at one internet address share the same 20 |
| One internet address, everyone together | 120 a day, 20 a minute |
| Everyone | 2,000 model calls a day |

Guests on a shared network, such as an office, share those 20 messages. Signing up is free and gives a person their own 40.

### What the security review found

| Found | Fixed |
|---|---|
| Each new guest got a full day's messages, so one person could have used up the free AI for everyone | The limits above |
| Anyone could create accounts without end and fill the database | 1,000 new accounts a day from one address |
| Asked to repeat its instructions, a backup model did. They hold no secrets and are public in this repo | The app takes such a reply back |

The app's Python packages were checked with `pip-audit` and have no known security holes. No key is in the repo's history.

No test can prove that a site cannot be broken into. These cover the attacks we know of. The limit on floods is counted on each running copy of the app, so a large attack from many addresses would rely on Vercel's firewall.

### Run them yourself

The first uses no AI models. The second makes about 40 calls to the free ones. Vercel may block your address for some minutes if you run them many times.

```bash
uv run --env-file .env python -m evals.pentest
```

```bash
uv run --env-file .env python -m evals.attack
```

## Automated tests

330 tests run on every push, on GitHub Actions, against a real Postgres. A scripted model stands in for the real one, so they are free and give the same result each time.

| Area | Tests |
|---|---|
| Allergies, diets, search, cart and orders | 95 |
| Genie, its suggestions and the weather | 79 |
| Security, including a hijacked model that calls whatever it likes | 41 |
| Voice, mostly attempts to use up the free credit | 32 |
| Group orders | 29 |
| Accounts and profiles | 27 |
| Tracking, dataset, and the eval scorer itself | 17 |
| MCP, with a real client over HTTP | 10 |

```bash
uv run --env-file .env pytest
```

## AI usage log

AI was used in two ways: as a partner in building Twiggy, and inside it.

### Building it together

Twiggy was built by Vigyant Nayak working with **Claude Code (Claude Opus 5.6)** as a pair programmer, from 25 to 27 December 2026. Vigyant led the product: what to build, how it should look and behave, which services to use, and when a stage was good enough to move on. Claude wrote the code and tests to that direction, and explained the options and their trade-offs.

Each stage went the same way: discuss the idea, agree on a plan, build it, try it on the site, and correct it.

| Stage | Vigyant | Claude |
|---|---|---|
| Plan | Chose FastAPI, Neon, Vercel and free models only. Asked for a full plan before any code, and small commits throughout | Studied the brief and dataset, found the traps in them, and drafted the plan |
| API and MCP server | Set the order of work, and kept the dataset exactly as given | Wrote the schema, rules, tools and tests |
| Website | Set the direction: glass elements, scrolling, two themes, a profile menu. Compared palettes and chose "Rose falooda" | Proposed the palettes and built the pages |
| Genie | Asked for suggestions that are easy to order, and for faster order updates | Wrote the agent and the yes check |
| Evals | Asked for clear charts, and for runs that stay inside the free limits | Wrote the runner, and fixed what failed |
| Voice and weather | Compared Sarvam and Groq, then chose Sarvam with Groq as backup and strict limits. Suggested adding weather | Explained the options and built both |
| Security | Asked for proper attack tests and a check of the live site | Wrote the attacks and closed the holes |

**Ideas that came from Vigyant**

- Ordering a dish you are allergic to for someone else, with a warning on the page.
- Limits for every user, fewer messages for guests, and no way for a guest to get more by reloading.
- Charts with proper titles, axes and grids for the evals.

**Problems Vigyant found by using the site**

- Group orders were live but hard to find. Every restaurant card now has the button.
- The theme switch did not show a sun in light mode.
- Orders took too long to reach "Delivered" in a demo.

**Mistakes in the AI's work, and how testing caught them.** This is why the rules live in code and the tests use a real database.

- Genie sometimes said an order was placed when it was not. Caught while testing it, now checked in code.
- A limit made up by the model replaced the user's budget. Caught by the evals.
- New guests could each get a full day's messages, so one person could have used up the free models. Caught by a security review.
- A backup model read out Genie's instructions. Caught by the attack script.

### Inside it

| Where | Service | Used for |
|---|---|---|
| Genie | Gemini 3.5 Flash-Lite, then Gemini 3.1 Flash-Lite, then Groq's gpt-oss-120b and gpt-oss-20b | Conversation and choosing tools. If one is busy, the next takes over in the same reply |
| Voice | Sarvam AI, then Groq's Whisper | Speech to text, and text to speech |
| Tests | None | A scripted model stands in, so tests are free and repeatable |

All of it runs on free tiers. Every model call is recorded with its tokens in `llm_usage`, and every voice call with its price in `voice_usage`.

| Used up to 27 December 2026 | Calls | Tokens | Cost |
|---|---|---|---|
| Live site, development and attack tests | 524 | 1.65 million | ₹0 |
| The two full eval runs | 100 conversations | 2.1 million | ₹0, or about $0.68 at list price |
| Voice, Sarvam | 6 | | ₹0.85 of free credit |

Google may use free-tier messages to improve its products, so do not type anything private into Genie.

## Known limits

- Twiggy is a demo. No real food is delivered and no money is taken.
- Genie uses free models with daily limits. When all four are busy it says so, and browsing and ordering by hand still work.
- An outside assistant could preview and order without asking its user. We cannot see that conversation, so there we rely on the tool's instructions and the assistant's own approval step.
- Hindi replies sometimes write a restaurant's name in Hindi letters.
- Voice has not been tested with many accents, and the site has not been tested on many real phones.
