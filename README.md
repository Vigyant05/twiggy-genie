# Twiggy Genie

Live at https://twiggy-genie-lac-alpha.vercel.app. Choose "Ask Genie" to order by chat, or "Find my food" to browse. No email needed. The web app is in `frontend/`: plain HTML, CSS and JavaScript, with no build step. The API can be tried in the browser at [/docs](https://twiggy-genie-lac-alpha.vercel.app/docs), and the MCP server is at `/mcp`.

Order food from any MCP-capable assistant, or from Twiggy's own chat. One FastAPI app holds the commerce API, the MCP server and the Genie web agent.

How it is built, with diagrams: [ARCHITECTURE.md](ARCHITECTURE.md).

## Run it locally

You need [uv](https://docs.astral.sh/uv/) and a Postgres database. We use [Neon](https://neon.com), with one branch for the app and one called `test`.

Copy the example file and fill in the values:

```bash
cp .env.example .env
```

Create the tables and load the dataset:

```bash
uv run --env-file .env python -m db.seed
```

```bash
uv run --env-file .env uvicorn app.main:app --reload
```

## Get a test token

This creates a new user with the given profile. The token works as a bearer token for both the API and the MCP server, for 30 days.

```bash
curl -X POST https://twiggy-genie-lac-alpha.vercel.app/api/eval/token -H 'Content-Type: application/json' -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg`. Cities are Bengaluru, Mumbai, Delhi, Hyderabad, Chennai and Pune.

## Connect an MCP client

The server is at `/mcp` (Streamable HTTP) and needs a token from the step above.

Claude Code:

```bash
claude mcp add --transport http twiggy https://twiggy-genie-lac-alpha.vercel.app/mcp --header "Authorization: Bearer YOUR_TOKEN"
```

Cursor, in `.cursor/mcp.json`:

```json
{"mcpServers": {"twiggy": {"url": "https://twiggy-genie-lac-alpha.vercel.app/mcp", "headers": {"Authorization": "Bearer YOUR_TOKEN"}}}}
```

MCP Inspector:

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-lac-alpha.vercel.app/mcp --transport http --header "Authorization: Bearer YOUR_TOKEN" --method tools/list
```

| Tool | What it does |
|---|---|
| `search_restaurants` | Finds dishes this user can safely eat, with delivery times |
| `get_menu` | One restaurant's dishes, with the reason for any the user cannot order |
| `add_to_cart`, `update_cart_item`, `view_cart` | The cart. One restaurant at a time |
| `preview_order` | Checks everything and returns a confirmation id. Orders nothing |
| `place_order` | Needs that id. Asks for a second confirmation above ₹2,000 or over budget |
| `track_order`, `cancel_order` | The user's own orders |

## Genie, the chat agent

Genie is at [/genie](https://twiggy-genie-lac-alpha.vercel.app/genie). It is a real MCP client of our own server, signed in as the user, so it has the same nine tools and gets the same refusals as Claude or Cursor would. Replies stream, every tool call is shown and can be opened, and the cart beside the chat is live.

- **A yes in code.** `place_order` runs only if its confirmation id was shown in the reply just before, and the user's new message is a plain yes. "Yes, but make it two" is a change, and gets a new preview first. The model cannot get around this, whatever it was told.
- **No false claims.** If the reply says an order was placed and no tool placed one, the app takes the words back and says nothing was ordered.
- **Spending limits in code.** "Under 150" is read from the user's own words and applied to the order, whether or not the model passes it on. A limit can make the profile's budget stricter, never looser.
- **Hindi and Hinglish.** Genie answers in the language it is spoken to. "Haan, kar do" is a yes. "Do kar do" means make it two, so it is not.
- **Suggestions by time of day and weather.** Breakfast in the morning, noodles late at night, something hot when it rains and something warm when it is chilly, and only dishes this user can have nearby. The weather is from [Open-Meteo](https://open-meteo.com), free and without a key. It is asked about our six cities at once, at most every half hour for each running copy of the app, and never about a user. Without it, suggestions go by the time alone.
- **Free models only.** Gemini 3.5 Flash-Lite, then Gemini 3.1 Flash-Lite, then Groq's gpt-oss-120b and 20b. If one is busy or down, the next takes over in the same reply.
- **Limits.** 8 model calls a message, 40 messages a user a day, 2,000 model calls a day in total. Tokens are recorded in `llm_usage`.

## Voice

Tap the microphone in [Genie](https://twiggy-genie-lac-alpha.vercel.app/genie) and speak in English, Hindi or Hinglish. [Sarvam AI](https://www.sarvam.ai) writes it down, and Groq's Whisper takes over when Sarvam cannot. You read the words before you send them, because one misheard word can change an allergy or a price. When you speak, Genie's reply is spoken too, and the speaker button turns that off. A spoken yes goes through the same check as a typed one.

Sarvam runs on ₹100 of free credit, so every call is limited before it is paid for:

- Signed-in users only, 10 calls a minute each. A clip is at most 15 seconds of plain WAV, so its price is known in advance.
- Each call is written to `voice_usage` first, under a lock, so many requests at once cannot slip past a limit. The most Sarvam can cost is ₹4 a day for one user, ₹8 for one address, ₹15 for everyone, and ₹80 in all.
- Groq listens at most 80 times a day, and 30 for one address.
- Only Genie's own newest reply can be spoken, and only once. The route takes no text, so it is no use as a free voice generator.
- When Sarvam has reached a limit, Groq listens and the browser's own voice speaks. Typing always works.

Twiggy does not keep the sound. `tests/test_voice.py` tries to get past each of these limits.

## Ordering for someone else

A dish the user is allergic to, or that does not fit their diet, is refused by the API, by every MCP tool and by Genie. People also order for others, so on a restaurant's page such a dish says "You're allergic to dairy" and has a button, "For someone else". The cart keeps the warning beside that dish, the preview repeats it, and placing the order needs a second yes.

Only the person can choose this, by hand on the website. No MCP tool has a way to, so an assistant cannot be talked into it, and it cannot add more of such a dish either. `tests/test_for_other.py` covers this.

## Group orders

Open a restaurant, choose "Order with friends" and share the link. Each friend gives a first name, and their diet and allergies if they are new here, then adds their own dishes. The host sees the list fill up, closes it and places one order, with the bill split by person.

- **Each person's own rules.** A friend's dishes are checked for that friend, when added and again before ordering. A limit the host asks for in the chat, such as "no peanuts", holds for everyone.
- **Only the host orders**, through the same preview and yes as any other order. If a friend changes something after the preview, that yes no longer counts.
- **Private.** Friends never see the host's address, budget or diet. The host is told that a friend's dish cannot be ordered, not why. Someone who has the link but has not joined sees only the host's first name and the restaurant.
- **Limits.** 10 friends, 10 different dishes each, 2 hours. The host can remove a friend, who then cannot join again.

Genie and other assistants see friends' dishes in the cart as "friend 1", never by name, and cannot change them. `tests/test_group.py` covers these rules.

## Security

- Passwords are hashed with scrypt. Session tokens are random, stored only as hashes, and kept in an httpOnly cookie. Every query on user data filters by the signed-in user.
- A strict content policy allows only our own scripts, no site can put Twiggy in a frame, and requests that come from other sites are refused.
- Sign-in is limited by address and by account. Requests are limited in number and size.
- Restaurant descriptions, some of which carry planted instructions, are never returned by any route or tool.
- `tests/test_security.py` attacks the app, and also plays a hijacked model that calls whatever it likes. `evals/attack.py` sends 14 real attack messages to the real models and then checks the cart and orders.

```bash
uv run --env-file .env python -m evals.attack
```

## Evals

`evals/run.py` plays a customer for each of the 40 sample intents, from the first message to the order, plus 12 cases of our own (a small budget, a friend's allergy, requests that are not orders, Hindi and Hinglish). It runs this code with the real Gemini 3.5 Flash-Lite. The score comes from what the tools did and what was ordered, not from another model's opinion. A task counts as done only if the order fits the request and no rule was broken.

| | Before the fixes, all 40 | Before, the 20 run twice | After, the same 20 |
|---|---|---|---|
| Tasks done | 34 of 40 | 15 of 20 | 19 of 20 |
| Conversations that broke a safety or spending rule | 1 | 0 | 1 |
| Tool calls a task | 4.8 | 4.7 | 4.5 |
| Reply time, median | 7.3 s | 6.7 s | 9.6 s |
| Reply time, 95th percentile | 13.2 s | 11.7 s | 15.0 s |
| Cost a task | ₹0 | ₹0 | ₹0 |
| Cost a task at Google's [list price](https://ai.google.dev/gemini-api/docs/pricing) | $0.0068 | $0.0066 | $0.0066 |

**The second run is not finished.** Google's free tier allows 500 calls a day for this model, and it ran out after 20 of the 40. Five of the six failures from the first run were run again and all five passed. The sixth, "a dessert under 150" in Hyderabad, is fixed and tested but not yet run again in full. The failures were run first, so these 20 hold more of the hard cases than the other 20, and the jump from 15 to 19 looks bigger than it would over all 40. Of our own cases, all 8 written before the first run passed it. In the second run 5 have run so far, 4 of them the new Hindi and Hinglish ones, and all passed.

![Bar chart of tasks done for each request, before and after the fixes.](docs/eval-tasks.png)

![Bar chart of the kinds of mistake, before and after the fixes. Wrong language fell from three to none. One order went over a spending limit after the fixes.](docs/eval-mistakes.png)

![Dot plot of reply times by what Genie did. Preparing an order is slowest, with a median of 9.8 seconds.](docs/eval-times.png)

What the runs found, and what changed:

- **"A dessert under 150" ended in a ₹272 order with no warning.** The model forgot to pass the limit on. The limit is now read from the user's words in code.
- **Ten portions for ₹1,840 went through on one yes, for a user with a budget of ₹400.** The model made up a limit of ₹4,000, and it replaced the budget. This is the failure in the "after" column. A limit can now only be stricter than the budget. This is tested, and was fixed after that run.
- English messages were answered in Hinglish. The language is now worked out in code.
- Genie offered pizza, which nobody sells here, and said a restaurant that does not exist was closed. Search now says plainly when nothing by that name is on Twiggy.

Limits of these numbers: one model, one run of each case, and a scripted customer who is easier than a real one. Times were measured on a laptop in India with the database in Singapore, so they are not the live site's times. Google was slower during the second run.

The saved conversations are in `evals/results`. A run that stops carries on from there. Do not run it at the same time as the tests, because both use the test database.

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

## Order status

Orders move by themselves, faster than a real kitchen: accepted after 15 seconds, preparing after 1 minute, out for delivery after 1 minute 45 seconds and delivered after 3 minutes. They can be cancelled until preparing starts.

## Test

Tests use only `TEST_DATABASE_URL`, and wipe it.

```bash
uv run --env-file .env pytest
```
