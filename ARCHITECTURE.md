# Architecture

Twiggy lets people order food from its own chat, Genie, or from any AI assistant that speaks MCP. The AI talks to the customer. It never decides what is safe to eat or whether to place an order. Ordinary code does that.

![Clients on top reach one FastAPI app through a security check. Inside it, the REST API and the MCP server share one set of rules, which reads and writes Postgres. Genie uses the MCP tools and calls AI models. Voice turns speech into text and back.](docs/architecture.png)

Pink is our code, green is a service we use.

## The parts

| Part | Where | What it does |
|---|---|---|
| Web app | `frontend/` | Plain HTML, CSS and JavaScript modules. No framework and no build step |
| Shield | `app/security.py` | Runs before every route: limits on requests and size, strict headers, and no changes from other websites |
| REST API | `app/api.py`, `app/auth.py` | Accounts, profile, search, cart and orders for the web app |
| MCP server | `app/mcp_server.py` | The same functions as nine typed tools, over Streamable HTTP at `/mcp` |
| Genie | `app/agent.py`, `app/llm.py` | Runs the conversation, and holds the rule that only the user's own yes can order |
| Shared rules | `app/catalog.py`, `cart.py`, `orders.py`, `safety.py` | Everything that decides what can be found, added and ordered |
| Group orders | `app/group.py`, `frontend/js/group.js` | Friends add dishes to the host’s cart from a link. The host orders through the same preview and yes as anyone |
| Weather | `app/weather.py` | Asks Open-Meteo about our six cities, and moves the dishes that suit the weather to the front of the suggestions |
| Voice | `app/voice.py`, `frontend/js/voice.js` | Speech to text and back, with Sarvam and then Groq. It only fills in the message box, and never talks to Genie or orders |
| Database | `db/schema.sql` | Postgres on Neon, plain SQL with parameters |

**One set of rules.** REST and MCP are thin layers over the same functions. A check added once applies to the web app, to Genie, and to Claude or Cursor.

**Genie is an ordinary MCP client.** It connects to our own `/mcp` with the signed-in user's token, so it gets the same tools and the same refusals as any other assistant. The connection is real MCP over HTTP, but stays inside the process, so it costs no network trip.

## How an order is placed

![The user asks, Genie searches, previews and asks. After a yes, the turn gate and then the server check it before the order is created.](docs/order-flow.png)

### Why the confirmation id lives in code

A prompt is a request, and a model can be talked out of it. The id is a fact in the database. It works once, for 10 minutes, for one user, and only while the cart, prices, address, diet and allergies are exactly what was previewed. Without it `place_order` refuses, whichever assistant is asking.

An outside assistant could still call preview and place in a row without asking its user. We cannot see that conversation, so there we rely on the tool's instructions and the assistant's own approval step. In Genie we can see it, so the turn gate also checks that the yes came from the user, in the message right after the preview. "Yes, but make it two" is a change, so it gets a new preview.

### How Genie decides to ask or act

- **Acts** when there is anything to search for: a dish, cuisine, taste, price or restaurant.
- **Asks one short question** when there is nothing to go on ("something nice"), or when it points at something missing ("make it two" with an empty cart).
- **Asks before substituting** when the search says nothing matched exactly.
- **Never asks twice in a row.** If the answer is still loose, it picks something well rated and shows a preview.

The model makes this choice, guided by the prompt in `app/agent.py`. A wrong guess costs one extra message, never an unwanted order.

## Safety rules

| Risk | What stops it |
|---|---|
| Allergen or wrong diet | `check_dish` runs at search, add, preview and place. Anything the user mentions can only make it stricter |
| A dish for someone else, which the user cannot eat | Only the user can add it, with a button on the website. It keeps its warning and needs a second yes. No tool can add one |
| Allergen the menu does not record | A warning and a second confirmation, instead of a promise we cannot keep |
| Closed or in another city | Refused by the same check |
| Large bill | A second yes above ₹2,000, over the user's budget, or over a limit they said in chat. Code reads that limit from their words, and an assistant can only make a limit stricter |
| Instructions planted in restaurant descriptions | Descriptions are never returned by any route or tool, so no model reads them |
| Changed delivery address | No tool accepts one. It comes from the profile |
| Genie claims an order that does not exist | The app checks its closing words against the tool results, and replaces a claim it recognises |
| Someone uses up the free AI models | Limits by user, by address and in all. Guests at one address share a smaller allowance, so a new guest is not a new allowance |
| Genie reads out its instructions | A reply with 25 words of them in a row is taken back |
| Someone uses up the voice credit | Each call is priced and written down before it is made, against limits by user, address, day and in all |
| A friend’s allergy in a group order | Each dish is checked against the person who added it, when added and again before ordering. The host is told a dish cannot be ordered, not why |
| A friend changes the order after the host said yes | Any change voids the confirmation id, and a placed order cannot be changed |
| A friend’s name carries instructions for an assistant | Names are letters only, up to 20, and assistants see “friend 1” instead |
| A misheard word | The user reads what was heard before sending it |
| Two orders from one yes | The cart is locked while an order is placed, and the id is used up in the same transaction |

## Data

![Users own tokens, chats, model usage, a cart, confirmations and orders. Restaurants have dishes, which appear in carts. A host has group orders, with members and their dishes.](docs/data-model.png)

An arrow goes from a row to the rows that belong to it. Green tables are the dataset. A friend is a user too, and a group order points at its order once placed. Two more tables stand alone: `rate_limits`, and `voice_usage` with the cost of each voice call.

- **The dataset is loaded unchanged:** 120 restaurants and 3,000 dishes, with their original ids.
- **An order keeps its own copy** of the dish names, prices and address, so later changes do not rewrite history.
- **Order status is worked out from the time since the order was placed.** No background job moves it, so it survives restarts and works on serverless hosting. The browser gets each change pushed to it.
- **Tokens and passwords are stored only as hashes.** Every query on user data filters by the signed-in user.

## When something fails

- **A model is busy or down:** the next of the four takes over in the same reply. If all are busy, Genie waits 12 seconds and tries once more, then says so. Browsing and ordering by hand need no AI.
- **The weather service is slow or down:** Genie waits at most 2 seconds, then suggests by the time of day alone and does not ask again for 5 minutes.
- **The user closes the page:** the turn finishes on the server, and the chat shows it when they return.
- **A reply takes too long:** Genie stops at 50 seconds, before Vercel's limit of 60.

## Choices and their limits

| Choice | Why | What it costs |
|---|---|---|
| One app, not three services | One deployment, and rules that cannot drift apart | The parts scale together |
| Our own agent loop, not a framework | The turn gate needs control over every tool call, and the loop is short | We maintain it |
| Four AI models, one at a time | If one is busy or down, another takes over in the same reply | Each has a request limit, so replies can be slow when busy |
| Singapore for the app and database | Neon has no India region, and keeping them together makes queries fast | A little more delay for users in India |
| Request limit counted in memory | No database query on every request | Counted per server. Sign-in, chat and token limits are in the database |

## Tests

`tests/` runs against a real Postgres, with a scripted model in place of the real one, so it is free and gives the same result every time. It includes attacks on the web app, and a hijacked model that calls whatever it likes. `evals/attack.py` sends 14 real attack messages to the real models, and `evals/pentest.py` makes 54 attacks on the live site. Both check the cart and the orders instead of trusting the reply.

`evals/run.py` runs whole conversations with the real model. The results, and the failures that changed the code, are in the [README](README.md#evals), with the [security results](README.md#security-tests).
