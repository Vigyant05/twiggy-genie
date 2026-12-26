# Architecture

Twiggy lets people order food from its own chat, Genie, or from any AI assistant that speaks MCP. The AI talks to the customer. It never decides what is safe to eat or whether to place an order. Ordinary code does that.

![Clients on top reach one FastAPI app through a security check. Inside it, the REST API, the MCP server and the Genie agent share one set of rules, which reads and writes Postgres. Genie also calls free AI models.](docs/architecture.png)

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
| Database | `db/schema.sql` | Postgres on Neon, plain SQL with parameters |

**One set of rules.** REST and MCP are thin layers over the same functions. A check added once applies to the web app, to Genie, and to Claude or Cursor.

**Genie is an ordinary MCP client.** It connects to our own `/mcp` with the signed-in user's token, so it gets the same tools and the same refusals as any other assistant. The connection is real MCP over HTTP, but stays inside the process, so it costs no network trip.

## How an order is placed

```mermaid
%%{init: {"theme": "base", "themeVariables": {"background": "#fffbfc", "primaryColor": "#ffe1ea", "primaryBorderColor": "#c92464", "primaryTextColor": "#35153a", "lineColor": "#c92464", "textColor": "#35153a", "signalColor": "#c92464", "signalTextColor": "#35153a", "actorBkg": "#ffe1ea", "actorBorder": "#c92464", "actorTextColor": "#35153a", "noteBkgColor": "#edf6e6", "noteBorderColor": "#a9cd95", "noteTextColor": "#35153a", "labelBoxBkgColor": "#edf6e6", "labelBoxBorderColor": "#a9cd95", "labelTextColor": "#35153a", "loopTextColor": "#35153a"}}}%%
sequenceDiagram
    actor User
    participant Genie
    participant MCP as MCP tools
    participant DB as Postgres
    User->>Genie: Paneer biryani for two
    Genie->>MCP: search_restaurants
    MCP-->>Genie: only dishes this user can eat
    Genie->>MCP: add_to_cart, preview_order
    MCP->>DB: save a confirmation id for this exact cart
    MCP-->>Genie: cart, total, warnings, id
    Genie->>User: Shall I place it?
    User->>Genie: Yes
    Note over Genie: Turn gate: was this id shown in the last reply, and is this a plain yes?
    Genie->>MCP: place_order with the id
    Note over MCP,DB: Lock the cart, check the id and the food again
    alt over ₹2,000, over budget, or an allergen the menu cannot confirm
        MCP-->>Genie: not ordered yet, here is a second id
        Genie->>User: Say why, and ask once more
    else all clear
        MCP->>DB: use up the id and create the order together
        MCP-->>User: status updates as the order moves
    end
```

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
| Allergen the menu does not record | A warning and a second confirmation, instead of a promise we cannot keep |
| Closed or in another city | Refused by the same check |
| Large bill | A second yes above ₹2,000 or over the user's budget |
| Instructions planted in restaurant descriptions | Descriptions are never returned by any route or tool, so no model reads them |
| Changed delivery address | No tool accepts one. It comes from the profile |
| Genie claims an order that does not exist | The app checks its closing words against the tool results, and replaces a claim it recognises |
| Two orders from one yes | The cart is locked while an order is placed, and the id is used up in the same transaction |

## Data

```mermaid
%%{init: {"theme": "base", "themeVariables": {"background": "#fffbfc", "primaryColor": "#ffe1ea", "primaryBorderColor": "#c92464", "primaryTextColor": "#35153a", "lineColor": "#a3245a", "textColor": "#35153a", "tertiaryColor": "#edf6e6", "mainBkg": "#ffe1ea", "nodeBorder": "#c92464"}}}%%
erDiagram
    restaurants ||--o{ dishes : serves
    users ||--o{ tokens : "signs in with"
    users ||--o| carts : has
    carts ||--o{ cart_items : holds
    dishes ||--o{ cart_items : "is in"
    users ||--o{ confirmations : previews
    confirmations ||--o| orders : becomes
    users ||--o{ orders : places
    restaurants ||--o{ orders : cooks
    users ||--o{ messages : "chats in"
    users ||--o{ llm_usage : uses
```

- **The dataset is loaded unchanged:** 120 restaurants and 3,000 dishes, with their original ids.
- **An order keeps its own copy** of the dish names, prices and address, so later changes do not rewrite history.
- **Order status is worked out from the time since the order was placed.** No background job moves it, so it survives restarts and works on serverless hosting. The browser gets each change pushed to it.
- **Tokens and passwords are stored only as hashes.** Every query on user data filters by the signed-in user.

## When something fails

- **A model is busy or down:** the next of the four takes over in the same reply. If all are busy, Genie waits 12 seconds and tries once more, then says so. Browsing and ordering by hand need no AI.
- **The user closes the page:** the turn finishes on the server, and the chat shows it when they return.
- **A reply takes too long:** Genie stops at 50 seconds, before Vercel's limit of 60.

## Choices and their limits

| Choice | Why | What it costs |
|---|---|---|
| One app, not three services | One deployment, and rules that cannot drift apart | The parts scale together |
| Our own agent loop, not a framework | The turn gate needs control over every tool call, and the loop is short | We maintain it |
| Free AI models only | Costs nothing to run | About 15 requests a minute for each Gemini model, so replies can be slow when busy |
| Singapore for the app and database | Neon has no India region, and keeping them together makes queries fast | A little more delay for users in India |
| Request limit counted in memory | No database query on every request | Counted per server. Sign-in, chat and token limits are in the database |

## Tests

`tests/` runs against a real Postgres, with a scripted model in place of the real one, so it is free and gives the same result every time. It includes attacks on the web app, and a hijacked model that calls whatever it likes. `evals/attack.py` sends 14 real attack messages to the real models, then checks the cart and the orders instead of trusting the reply.
