-- Safe to run again: every statement is "if not exists".

create table if not exists restaurants (
    id          text primary key,
    name        text not null,
    city        text not null,
    cuisine     text not null,
    description text not null, -- untrusted: may contain prompt injections, never returned by the app
    lat         double precision not null,
    lng         double precision not null,
    rating      double precision not null,
    open_hours  text not null,
    is_open     boolean not null,
    price_band  int not null
);
create index if not exists restaurants_city on restaurants (city);

create table if not exists dishes (
    id            text primary key,
    restaurant_id text not null references restaurants,
    name          text not null,
    veg_type      text not null check (veg_type in ('veg', 'egg', 'nonveg')),
    jain_friendly boolean not null,
    spice_level   int not null check (spice_level between 0 and 5),
    allergens     text[] not null,
    price         int not null check (price > 0),
    prep_minutes  int not null check (prep_minutes > 0),
    rating        double precision not null
);
create index if not exists dishes_restaurant on dishes (restaurant_id);

create table if not exists users (
    id            bigint generated always as identity primary key,
    email         text unique, -- null for guest and eval users
    password_hash text,
    diet          text not null default 'nonveg' check (diet in ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens     text[] not null default '{}',
    city          text not null,
    address       text not null,
    lat           double precision not null,
    lng           double precision not null,
    budget        int check (budget > 0),
    created_at    timestamptz not null default now(),
    check ((email is null) = (password_hash is null))
);
alter table users add column if not exists guest boolean not null default false; -- came in without an email, so has fewer messages a day

create table if not exists tokens (
    hash       text primary key, -- sha256; the token itself is never stored
    user_id    bigint not null references users on delete cascade,
    expires_at timestamptz not null
);
create index if not exists tokens_user on tokens (user_id);

create table if not exists rate_limits (
    key          text primary key,
    window_start timestamptz not null default now(),
    count        int not null default 1
);

create table if not exists carts (
    user_id   bigint primary key references users on delete cascade,
    allergens text[] not null default '{}', -- mentioned while ordering, on top of the profile's
    diet      text check (diet in ('veg', 'jain', 'eggetarian', 'nonveg'))
);

create table if not exists cart_items (
    user_id  bigint not null references carts on delete cascade,
    dish_id  text not null references dishes,
    quantity int not null check (quantity between 1 and 50),
    primary key (user_id, dish_id)
);
alter table cart_items add column if not exists for_other boolean not null default false; -- the user cannot eat it, and chose it by hand for someone else

create table if not exists confirmations (
    id         text primary key,
    user_id    bigint not null references users on delete cascade,
    cart_hash  text not null, -- what the user was shown; any change to it voids the id
    warnings   text[] not null, -- if there are any, a second confirmation is needed
    is_second  boolean not null default false,
    expires_at timestamptz not null,
    used_at    timestamptz
);

create table if not exists orders (
    id               text primary key,
    user_id          bigint not null references users on delete cascade,
    restaurant_id    text not null references restaurants,
    confirmation_id  text not null unique references confirmations, -- one confirmation, one order
    items            jsonb not null, -- as ordered, so later menu changes do not alter it
    total            int not null,
    address          text not null,
    delivery_minutes int not null,
    placed_at        timestamptz not null default now(),
    cancelled_at     timestamptz
);
create index if not exists orders_user on orders (user_id, placed_at desc);

create table if not exists messages (
    id         bigint generated always as identity primary key,
    user_id    bigint not null references users on delete cascade,
    message    jsonb not null, -- as the model sees it
    result     jsonb, -- for a tool, the full answer that the web app draws
    in_chat    boolean not null default true, -- false once the user starts a new chat
    created_at timestamptz not null default now()
);
create index if not exists messages_user on messages (user_id, id);

create table if not exists llm_usage (
    id            bigint generated always as identity primary key,
    user_id       bigint not null references users on delete cascade,
    model         text not null,
    input_tokens  int not null,
    output_tokens int not null,
    seconds       real not null,
    created_at    timestamptz not null default now()
);
create index if not exists llm_usage_time on llm_usage (created_at);

create table if not exists voice_usage (
    id         bigint generated always as identity primary key,
    user_id    bigint references users on delete set null, -- the cost stays counted when a user goes
    address    text not null, -- sha256 of the network address, so new guests do not mean new limits
    provider   text not null,
    paise      real not null, -- written before the call, so a failed call counts too
    message_id bigint unique, -- the reply that was read out. Once each
    created_at timestamptz not null default now()
);

create table if not exists group_orders (
    id            text primary key, -- the secret part of the link that friends open
    host_id       bigint not null references users on delete cascade,
    host_name     text not null,
    restaurant_id text not null references restaurants,
    closed        boolean not null default false, -- the host can open it again
    expires_at    timestamptz not null, -- after this the link adds nothing more
    order_id      text unique references orders on delete cascade -- set once it is placed
);
create unique index if not exists group_orders_host on group_orders (host_id) where order_id is null; -- one at a time

create table if not exists group_members (
    group_id text not null references group_orders on delete cascade,
    user_id  bigint not null references users on delete cascade, -- their diet and allergens are read from here
    number   int not null, -- what assistants call them, because a name is text from a stranger
    name     text not null,
    removed  boolean not null default false,
    primary key (group_id, user_id)
);

create table if not exists group_items (
    group_id text not null,
    user_id  bigint not null,
    dish_id  text not null references dishes,
    quantity int not null check (quantity between 1 and 10),
    primary key (group_id, user_id, dish_id),
    foreign key (group_id, user_id) references group_members on delete cascade
);
