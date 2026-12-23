"""Draws every picture in the documentation, in a light and a dark version.

uv run python scripts/build_diagrams.py            write the files in docs/diagrams
uv run python scripts/build_diagrams.py --check    fail if a file is missing or out of date
"""

import sys
from collections.abc import Callable
from pathlib import Path
from typing import ClassVar, Protocol

from diagram_kit import THEMES, Canvas, Card, Flow, Sequence, wrap

OUT = Path(__file__).parent.parent / "docs" / "diagrams"
POSTGRES = "tech/postgresql"


class Picture(Protocol):
    def draw(self, theme: str) -> Canvas: ...


PICTURES: dict[str, Callable[[], Picture]] = {}


def picture(make: Callable[[], Picture]) -> Callable[[], Picture]:
    PICTURES[make.__name__.replace("_", "-")] = make
    return make


# --- The system -------------------------------------------------------------------------------


@picture
def architecture() -> Picture:
    f = Flow(
        "Requests pass the API and the services before they reach PostgreSQL. "
        "An event worker reads the outbox.",
        columns=3,
        gap=(50, 70),
    )
    f.add(
        "web", Card(0, 0, "monitor", "Web console", "Customers and staff, in a browser", "people")
    )
    f.add(
        "client",
        Card(1, 0, "braces", "API clients", "Anything that speaks HTTP and JSON", "people"),
    )
    f.add("ops", Card(2, 0, "terminal", "Operators", "The bank command", "people"))
    f.add(
        "api",
        Card(0.5, 1, "tech/fastapi", "API", "Login, permissions, input checks, rate limit", "data"),
    )
    f.add("jobs", Card(2, 1, "calendar-clock", "Daily jobs", "Accrue, pay interest, reconcile"))
    f.add(
        "products",
        Card(0, 2, "blocks", "Products as code", "Rules, fees and interest, in versioned Python"),
    )
    f.add(
        "engine",
        Card(
            1, 2, "scale", "Posting engine", "Lock, check, write once. The only way to move money"
        ),
    )
    f.add(
        "aml",
        Card(2, 2, "siren", "AML monitor", "Three rules look at every movement of money", "ask"),
    )
    f.add(
        "db",
        Card(
            1,
            3,
            POSTGRES,
            "PostgreSQL",
            "Balanced transactions, fixed history, audit chain, outbox",
            "data",
        ),
    )
    f.add(
        "worker",
        Card(2, 3, "activity", "Event worker", "Reads the outbox, handles each event once"),
    )
    f.group("Services", "layers", ["products", "engine", "aml"])
    f.link("web", "api")
    f.link("client", "api")
    f.link("ops", "jobs")
    f.link("api", "engine", bend=-20)
    f.link("jobs", "engine", bend=-20, enter=40)
    f.link("engine", "products", both=True)
    f.link("engine", "db")
    f.link("db", "worker")
    f.link("worker", "aml")
    return f


@picture
def layers() -> Picture:
    f = Flow(
        "Six checks: identity, permission, input, product rules, balanced books and later review.",
        columns=3,
        gap=(52, 52),
        stack=True,
    )
    steps = (
        (
            "key-round",
            "Who are you?",
            "A short-lived token, checked against the user each time",
            "people",
        ),
        (
            "user-round-check",
            "May you do this?",
            "Role permissions, then ownership of the account",
            "people",
        ),
        (
            "file-check",
            "Is the request valid?",
            "Exact amounts, known fields, account number check digit",
            "data",
        ),
        (
            "blocks",
            "Does the product agree?",
            "Balance, limits, fees and account status, under a lock",
            "step",
        ),
        (
            "book-open-check",
            "Do the books balance?",
            "Debits equal credits, in code and again in the database",
            "step",
        ),
        ("eye", "Did it go right?", "Daily reconciliation, audit chain and AML monitoring", "ask"),
    )
    for n, (icon, title, detail, tone) in enumerate(steps):
        f.add(str(n), Card(n % 3, n // 3, icon, title, detail, tone, number=n + 1))
    f.link("0", "1", "2")
    f.link("2", "3")
    f.link("3", "4", "5")
    return f


@picture
def deployment() -> Picture:
    f = Flow(
        "One container image runs the API, the event worker and the daily jobs. All three use PostgreSQL.",
        columns=3,
        gap=(92, 34),
    )
    f.add("client", Card(0, 0, "globe", "Browser, API client", "Over HTTPS", "people"))
    f.add("cron", Card(0, 2, "clock", "Scheduler", "Once a day", "people"))
    f.add("api", Card(1, 0, "tech/fastapi", "API", "bank serve", "data"))
    f.add("worker", Card(1, 1, "activity", "Event worker", "bank worker"))
    f.add("job", Card(1, 2, "calendar-clock", "Daily jobs", "bank run-days\nbank reconcile"))
    f.add(
        "prometheus", Card(2, 0, "tech/prometheus", "Prometheus", "Reads the metrics port", "plain")
    )
    f.add("db", Card(2, 1, POSTGRES, "PostgreSQL", "The only place with state", "data"))
    f.add("migrate", Card(2, 2, "table-2", "Migrations", "bank migrate, with the owner login"))
    f.group("Same container image", "container", ["api", "worker", "job"])
    f.link("client", "api")
    f.link("cron", "job")
    f.link("api", "db", sides="rl", leave=14, enter=-14)
    f.link("worker", "db")
    f.link("job", "db", sides="rl", enter=14)
    f.link("migrate", "db")
    f.link("prometheus", "api", sides="lr", leave=-10, enter=-10, dashed=True)
    return f


@picture
def code_layers() -> Picture:
    f = Flow(
        "The api and cli layers use the services. Services use products and storage. "
        "Every layer may use the domain, and the domain uses none of them.",
        columns=2,
        gap=(96, 48),
        width=820,
    )
    f.add("api", Card(0, 0, "tech/fastapi", "api", "Routes, input models, errors", "data"))
    f.add("cli", Card(1, 0, "terminal", "cli", "Commands", "data"))
    f.add("services", Card(0.5, 1, "workflow", "services", "Use cases and the posting engine"))
    f.add("products", Card(0, 2, "blocks", "products", "Rules, fees, interest"))
    f.add("storage", Card(1, 2, "hard-drive", "storage", "SQL and nothing else"))
    f.add(
        "domain",
        Card(0.5, 3, "coins", "domain", "Money, journals, time.\nEvery layer may use it", "good"),
    )
    f.link("api", "services", bend=0)
    f.link("cli", "services")
    f.link("services", "products")
    f.link("services", "storage")
    f.link("storage", "products")
    f.link("products", "domain")
    f.link("storage", "domain")
    return f


@picture
def transfer() -> Picture:
    s = Sequence(
        "A transfer passes the API, the posting engine and the product rules. PostgreSQL stores it in one transaction."
    )
    s.person("c", "circle-user-round", "Customer", "people")
    s.person("a", "tech/fastapi", "API", "data")
    s.person("e", "scale", "Posting engine")
    s.person("p", "blocks", "Product rules")
    s.person("d", POSTGRES, "PostgreSQL", "data")
    s.say("c", "a", "POST /v1/transfers")
    s.do("a", "Check token, permission and input")
    s.say("a", "e", "Balanced journal")
    s.say("e", "d", "Was this key used before?")
    s.say("d", "e", "No", reply=True)
    s.say("e", "d", "Lock both accounts, in a fixed order")
    s.say("e", "p", "before_posting, fees")
    s.say("p", "e", "Allowed, no fee", reply=True)
    s.say("e", "d", "Transaction, postings, balances, outbox event")
    s.do("d", "Debits = credits?")
    s.say("d", "e", "Committed", reply=True)
    s.say("e", "a", "Transaction id", reply=True)
    s.say("a", "c", "201 Created", reply=True)
    s.note("c", "d", "The same key again returns the same answer and moves no money.", "copy-check")
    return s


@picture
def outbox() -> Picture:
    s = Sequence(
        "The posting and its event are stored in one database transaction. The worker reads the event later.",
        head=180,
    )
    s.person("e", "scale", "Posting engine")
    s.person("d", POSTGRES, "PostgreSQL", "data")
    s.person("w", "activity", "Event worker")
    s.person("m", "siren", "AML monitor", "ask")
    s.frame("One database transaction", "lock")
    s.say("e", "d", "Postings and balances")
    s.say("e", "d", "Row in the outbox")
    s.end()
    s.frame("Every second", "repeat")
    s.say("w", "d", "Next event, skip locked")
    s.say("d", "w", "transaction.posted", reply=True)
    s.say("w", "d", "First time here?")
    s.say("w", "m", "handle(event)")
    s.say("m", "d", "Alert, if a rule matches")
    s.say("w", "d", "Mark as published")
    s.end()
    return s


# --- The ledger and the products --------------------------------------------------------------


@picture
def posting() -> Picture:
    f = Flow(
        "The posting engine checks the key, locks the balances, checks the key again, then the "
        "accounts and the product rules, and writes everything in one transaction.",
        columns=3,
        gap=(92, 40),
    )
    f.add("start", Card(1, 0, "circle-play", "post(journal, key)", tone="people", pill=True))
    f.add("seen", Card(1, 1, "key-round", "Key used before?", tone="ask", ask=True))
    f.add("replay", Card(0, 2, "copy-check", "Return the first result", "No money moves", "good"))
    f.add("conflict", Card(2, 1, "ban", "Refuse", "Key conflict", "stop"))
    f.add("lock", Card(1, 2, "lock", "Lock the balance rows", "Always in the same order"))
    f.add("again", Card(1, 3, "hourglass", "Key used while we waited?", tone="ask", ask=True))
    f.add("status", Card(1, 4, "snowflake", "Accounts active?", tone="ask", ask=True))
    f.add("refuse", Card(2, 4, "ban", "Refuse", "Frozen or closed", "stop"))
    f.add("rules", Card(1, 5, "blocks", "Product rules agree?", tone="ask", ask=True))
    f.add("reject", Card(2, 5, "ban", "Refuse", "For example insufficient_funds", "stop"))
    f.add(
        "write", Card(1, 6, "save", "Add fees and write", "Transaction, postings, balances, event")
    )
    f.add("commit", Card(1, 7, POSTGRES, "Database: balanced?", tone="ask", ask=True))
    f.add("rollback", Card(2, 7, "undo-2", "Roll everything back", tone="stop"))
    f.add("done", Card(1, 8, "circle-check", "Posted", tone="good", pill=True))
    f.link("start", "seen")
    f.link("seen", "replay", label="yes,\nsame request", sides="lt", segment=1)
    f.link("seen", "conflict", label="other\nrequest")
    f.link("seen", "lock", label="no")
    f.link("lock", "again")
    f.link("again", "replay", label="yes", sides="lb", segment=0)
    f.link("again", "status", label="no")
    f.link("status", "refuse", label="no")
    f.link("status", "rules", label="yes")
    f.link("rules", "reject", label="no")
    f.link("rules", "write", label="yes")
    f.link("write", "commit")
    f.link("commit", "rollback", label="no")
    f.link("commit", "done", label="yes")
    return f


@picture
def lock_race() -> Picture:
    s = Sequence(
        "Two withdrawals of 80.00 from a balance of 100.00. The second one waits for the lock and is then refused.",
        width=880,
        head=190,
    )
    s.person("a", "banknote", "Withdrawal A: 80.00")
    s.person("d", "lock", "Balance row: 100.00", "data")
    s.person("b", "banknote", "Withdrawal B: 80.00", "people")
    s.say("a", "d", "SELECT ... FOR UPDATE")
    s.say("b", "d", "SELECT ... FOR UPDATE")
    s.note("b", "b", "B waits", "hourglass")
    s.say("a", "d", "Balance is now 20.00, commit")
    s.say("d", "b", "Lock granted, balance 20.00", reply=True)
    s.do("b", "insufficient_funds")
    return s


@picture
def reversal() -> Picture:
    f = Flow(
        "A wrong deposit stays in the books. A reversal cancels it and a new deposit goes to the right account.",
        columns=3,
        gap=(70, 40),
    )
    f.add("wrong", Card(0, 0, "circle-x", "Deposit 90.00", "Wrong account. The row stays", "stop"))
    f.add(
        "reversal",
        Card(1, 0, "undo-2", "Reversal 90.00", "reverses_id = the wrong deposit", "step"),
    )
    f.add("right", Card(2, 0, "circle-check", "Deposit 90.00", "Right account", "good"))
    f.link("wrong", "reversal", "right")
    return f


@picture
def hooks() -> Picture:
    f = Flow(
        "before_posting and fees run when money moves. daily_interest runs when a day ends.",
        columns=4,
        gap=(50, 44),
    )
    f.add("move", Card(0, 0, "arrow-left-right", "Money moves", tone="people", pill=True))
    f.add("before", Card(1, 0, "shield-check", "before_posting", "Allow or refuse"))
    f.add("fees", Card(2, 0, "receipt", "fees", "What it costs"))
    f.add("night", Card(0, 1, "moon", "A day ends", tone="people", pill=True))
    f.add("interest", Card(1.5, 1, "percent", "daily_interest", "What was earned"))
    f.add("ledger", Card(3, 0.5, POSTGRES, "Ledger", "Balanced journals", "data"))
    f.link("move", "before", "fees")
    f.link("fees", "ledger", sides="rt")
    f.link("night", "interest")
    f.link("interest", "ledger", sides="rb")
    return f


@picture
def maker_checker() -> Picture:
    f = Flow(
        "One person asks for a new rate. Another person approves or rejects it.",
        columns=4,
        gap=(58, 34),
    )
    f.add("ask", Card(0, 0.5, "pencil", "One person asks", tone="people"))
    f.add("pending", Card(1, 0.5, "hourglass", "Pending", "Changes nothing yet", "ask"))
    f.add("approved", Card(2, 0, "user-round-check", "Approved", "By another person", "good"))
    f.add("used", Card(3, 0, "percent", "In use", "From its start date"))
    f.add("rejected", Card(2, 1, "circle-x", "Rejected", "By another person", "stop"))
    f.link("ask", "pending")
    f.link("pending", "approved", sides="rl", leave=-10)
    f.link("pending", "rejected", sides="rl", leave=10)
    f.link("approved", "used")
    return f


@picture
def interest() -> Picture:
    f = Flow(
        "Interest is accrued every day with five decimals and paid once a month in cents, less withholding tax.",
        columns=4,
        gap=(40, 88),
        stack=True,
    )
    daily = (
        ("moon", "Closing balance", "At the end of the day", "data"),
        ("percent", "Rate", "The one for that date", "data"),
        ("calculator", "Accrue", "With five decimals", "step"),
        (
            "book-open-check",
            "Book it",
            "Debit interest expense, credit accrued interest payable",
            "step",
        ),
    )
    monthly = (
        ("calendar-days", "Add up", "All unpaid days", "data"),
        ("coins", "Round once", "To whole cents", "step"),
        ("piggy-bank", "Pay", "Debit accrued interest payable, credit the customer", "good"),
        ("landmark", "Hold back tax", "Debit the customer, credit withholding tax payable", "ask"),
    )
    for row, (name, steps) in enumerate((("d", daily), ("m", monthly))):
        for n, (icon, title, detail, tone) in enumerate(steps):
            f.add(f"{name}{n}", Card(n, row, icon, title, detail, tone, number=row * 4 + n + 1))
        f.link(*(f"{name}{n}" for n in range(4)))
    f.link("d3", "m0", bend=-14, enter=50)
    f.group("Every day, for each account", "repeat", ["d0", "d1", "d2", "d3"])
    f.group("Once a month", "calendar-clock", ["m0", "m1", "m2", "m3"])
    return f


# --- The database -----------------------------------------------------------------------------


class Tables:
    """An entity diagram. Crow's feet show how many rows belong together."""

    ROW, HEAD = 21, 46
    TABLES: ClassVar = {
        # name: (x, y, width, icon, tone, columns)
        "customers": (
            28,
            28,
            250,
            "users",
            "people",
            ["id|uuid|PK", "full_name|text", "tax_number_encrypted|bytea"],
        ),
        "users": (
            28,
            226,
            250,
            "circle-user-round",
            "people",
            ["id|uuid|PK", "customer_id|uuid|FK", "password_hash|text"],
        ),
        "aml_alerts": (
            28,
            414,
            250,
            "siren",
            "stop",
            ["id|uuid|PK", "account_id|uuid|FK", "rule|text", "status|text"],
        ),
        "accounts": (
            375,
            28,
            250,
            "wallet",
            "step",
            [
                "id|uuid|PK",
                "number|text|UK",
                "category|text",
                "product_code|text",
                "product_version|smallint",
                "status|text",
            ],
        ),
        "postings": (
            375,
            292,
            250,
            "scroll-text",
            "step",
            [
                "id|bigint|PK",
                "transaction_id|uuid|FK",
                "account_id|uuid|FK",
                "direction|char",
                "amount|numeric",
                "balance_after|numeric",
            ],
        ),
        "transactions": (
            375,
            556,
            250,
            "arrow-left-right",
            "step",
            [
                "id|uuid|PK",
                "idempotency_key|text|UK",
                "kind|text",
                "value_date|date",
                "posting_count|smallint",
                "reverses_id|uuid|UK",
            ],
        ),
        "balances": (
            722,
            28,
            250,
            "scale",
            "step",
            ["account_id|uuid|PK", "balance|numeric", "floor|numeric"],
        ),
        "interest_accruals": (
            722,
            292,
            250,
            "percent",
            "ask",
            ["account_id|uuid|PK", "accrual_date|date|PK", "amount|numeric", "paid_by|uuid|FK"],
        ),
        "parameter_changes": (28, 800, 205, "pencil", "people", ["id|uuid|PK", "status|text"]),
        "product_parameters": (
            274,
            800,
            212,
            "blocks",
            "good",
            ["effective_from|date|PK", "change_id|uuid|FK"],
        ),
        "outbox": (527, 800, 205, "inbox", "data", ["id|bigint|PK", "topic|text"]),
        "handled_events": (
            767,
            800,
            205,
            "copy-check",
            "data",
            ["consumer|text|PK", "event_id|bigint|FK"],
        ),
    }

    def height(self, name: str) -> float:
        return self.HEAD + len(self.TABLES[name][5]) * self.ROW + 14

    def draw(self, theme: str) -> Canvas:
        c = Canvas(
            theme, 1000, 976, "The main tables. Accounts and transactions both have many postings."
        )
        self.lines(c)
        for name, (x, y, w, icon, tone, columns) in self.TABLES.items():
            c.box(x, y, w, self.height(name))
            c.tile(icon, x + 27, y + 25, tone, size=30)
            c.text(x + 51, y + 30, name, size=14.5, bold=True)
            for n, column in enumerate(columns):
                field, kind, *key = column.split("|")
                line_y = y + self.HEAD + 14 + n * self.ROW
                c.text(x + 14, line_y, field, size=12.5, mono=True)
                c.text(
                    x + w - (44 if key else 14), line_y, kind, size=12, colour="soft", anchor="end"
                )
                if key:
                    soft, strong = c.tone(
                        "ask" if key[0] == "PK" else "data" if key[0] == "FK" else "people"
                    )
                    c.shapes.append(
                        f'<rect x="{x + w - 38:g}" y="{line_y - 12:g}" width="26" height="16" rx="5" fill="{soft}"/><text x="{x + w - 25:g}" y="{line_y:g}" font-size="10" font-weight="700" fill="{strong}" text-anchor="middle">{key[0]}</text>'
                    )
        c.text(
            28,
            952,
            "PK: primary key. FK: foreign key. UK: unique. A crow's foot means many. A circle means that there may be none.",
            size=12.5,
            colour="soft",
        )
        return c

    def lines(self, c: Canvas) -> None:
        one, many = "one", "many"
        maybe = "maybe"
        for points, start, end, words, at in (
            ([(153, 151), (153, 226)], maybe, many, "signs in with", (153, 189)),
            ([(278, 90), (375, 90)], maybe, many, "owns", (326, 90)),
            ([(625, 90), (722, 90)], one, maybe, "has", (673, 90)),
            ([(500, 214), (500, 292)], one, many, "moves through", (500, 253)),
            ([(500, 556), (500, 478)], one, "some", "is made of", (500, 517)),
            ([(625, 170), (780, 170), (780, 292)], one, many, "earns each day", (780, 226)),
            ([(625, 620), (847, 620), (847, 436)], maybe, many, "books or pays", (847, 536)),
            (
                [(375, 170), (326, 170), (326, 486), (278, 486)],
                one,
                many,
                "is watched by",
                (326, 330),
            ),
            (
                [(375, 616), (326, 616), (326, 700), (375, 700)],
                maybe,
                maybe,
                "reverses",
                (326, 658),
            ),
            ([(233, 850), (274, 850)], maybe, maybe, "", (0, 0)),
            ([(732, 850), (767, 850)], one, many, "", (0, 0)),
        ):
            c.wire(points, tip=False)
            self.foot(c, points[1], points[0], start)
            self.foot(c, points[-2], points[-1], end)
            if words:
                c.label(*at, words)

    @staticmethod
    def foot(c: Canvas, before: tuple[float, float], end: tuple[float, float], kind: str) -> None:
        length = abs(end[0] - before[0]) + abs(end[1] - before[1])
        dx, dy = (end[0] - before[0]) / length, (end[1] - before[1]) / length
        colour, paper = c.colours["wire"], c.colours["paper"]

        def at(back: float, aside: float) -> str:
            return f"{end[0] - back * dx - aside * dy:g} {end[1] - back * dy + aside * dx:g}"

        path = ""
        if kind in ("many", "some"):
            path += f"M{at(11, 0)}L{at(0, 6)}M{at(11, 0)}L{at(0, -6)}"
        else:
            path += f"M{at(6, 6)}L{at(6, -6)}"
        if kind == "some":
            path += f"M{at(14, 6)}L{at(14, -6)}"
        if kind == "one":
            path += f"M{at(10, 6)}L{at(10, -6)}"
        c.shapes.append(f'<path d="{path}" fill="none" stroke="{colour}" stroke-width="1.75"/>')
        if kind in ("many", "maybe"):
            x, y = at(15 if kind == "many" else 11, 0).split()
            c.shapes.append(
                f'<circle cx="{x}" cy="{y}" r="4" fill="{paper}" stroke="{colour}" stroke-width="1.75"/>'
            )


@picture
def tables() -> Picture:
    return Tables()


@picture
def database_roles() -> Picture:
    f = Flow(
        "Migrations use the owner login. The application and analysts use logins with fewer rights.",
        columns=3,
        gap=(104, 36),
    )
    f.add("owner", Card(0, 0, "key-round", "bank_owner", "Login for migrations only", "ask"))
    f.add("api", Card(0, 1, "server", "bank_api", "Login for API, worker, jobs", "data"))
    f.add(
        "app",
        Card(
            1, 1, "users", "bank_app", "Group. Reads, adds ledger rows, updates a few named columns"
        ),
    )
    f.add("analyst", Card(0, 2, "user-round-search", "An analyst", "Personal login", "people"))
    f.add(
        "ro",
        Card(
            1, 2, "eye", "bank_readonly", "Group. Reads the books, but no passwords or tax numbers"
        ),
    )
    f.add(
        "schema",
        Card(2, 1, POSTGRES, "schema bank", "Tables, triggers, row-level security", "data"),
    )
    f.link("owner", "schema", label="owns everything", sides="rt", segment=0)
    f.link("api", "app", label="member of")
    f.link("app", "schema", label="limited")
    f.link("analyst", "ro", label="member of")
    f.link("ro", "schema", label="reads", sides="rb", segment=0)
    return f


@picture
def expand_contract() -> Picture:
    f = Flow(
        "Change a column in five steps, so that old and new code both work at every moment.",
        columns=5,
        gap=(34, 40),
        stack=True,
    )
    for n, (icon, title, detail, tone) in enumerate(
        (
            ("table-2", "Expand", "Add a new column that may be empty", "data"),
            ("code", "Write both", "Release code that writes both columns", "step"),
            ("repeat", "Fill", "Fill old rows, in small groups", "data"),
            ("eye", "Read new", "Release code that reads the new column", "step"),
            ("trash-2", "Contract", "Remove the old column", "stop"),
        )
    ):
        f.add(str(n), Card(n, 0, icon, title, detail, tone, number=n + 1))
    f.link("0", "1", "2", "3", "4")
    return f


# --- Delivery and operations ------------------------------------------------------------------


class Branches:
    def draw(self, theme: str) -> Canvas:
        c = Canvas(
            theme,
            1000,
            330,
            "Two short branches leave main and come back after one or two commits.",
        )
        lanes = {"feat": (72, "people"), "main": (168, "step"), "fix": (264, "ask")}
        for name, title, icon in (
            ("feat", "feat/tiered-interest", "git-branch"),
            ("main", "main", "landmark"),
            ("fix", "fix/retry-order", "bug"),
        ):
            y, tone = lanes[name]
            wrap(title, 142, 13, bold=True)
            c.box(28, y - 21, 186, 42, radius=21)
            c.icon(icon, 42, y - 9, 18, tone)
            c.text(68, y + 4.5, title, bold=True)
        main, feat, fix = lanes["main"][0], lanes["feat"][0], lanes["fix"][0]
        c.wire([(214, main), (960, main)], tone="step")
        c.wire(
            [(262, main), (300, main), (300, feat), (530, feat), (530, main - 13)], tone="people"
        )
        c.wire([(590, main), (628, main), (628, fix), (790, fix), (790, main + 13)], tone="ask")
        for x, lane, icon, words, above in (
            (252, "main", "tag", "1.0.0", False),
            (358, "feat", "flask-conical", "Add failing test", True),
            (478, "feat", "percent", "Add savings v2", True),
            (530, "main", "git-merge", "Merge", False),
            (709, "fix", "key-round", "Check key first", False),
            (790, "main", "git-merge", "Merge", True),
            (890, "main", "tag", "v1.0.1", False),
        ):
            y, tone = lanes[lane]
            soft, strong = c.tone(tone)
            c.shapes.append(
                f'<circle cx="{x}" cy="{y}" r="16" fill="{soft}" stroke="{strong}" stroke-width="1.75"/>'
            )
            c.icon(icon, x - 8, y - 8, 16, tone)
            c.text(
                x,
                y - 25 if above else y + 34,
                words,
                size=12.5,
                bold=True,
                colour="soft",
                anchor="middle",
            )
        return c


@picture
def branches() -> Picture:
    return Branches()


@picture
def pipeline() -> Picture:
    f = Flow(
        "A pull request passes lint, types, tests and security checks, a container test and a review.",
        columns=5,
        gap=(52, 26),
        stack=True,
        above=34,
    )
    f.add("pr", Card(0, 1, "git-pull-request", "Pull request", tone="people"))
    f.add("lint", Card(1, 0, "tech/python", "Lint and types", "ruff, mypy", "plain"))
    f.add(
        "tests",
        Card(1, 1, "tech/pytest", "Tests", "Python 3.12 and 3.13, with PostgreSQL", "plain"),
    )
    f.add("security", Card(1, 2, "shield-check", "Security", "pip-audit, CodeQL"))
    f.add(
        "container",
        Card(2, 1, "tech/docker", "Container", "Build it, load demo data, reconcile", "data"),
    )
    f.add("review", Card(3, 1, "user-round-check", "Review approved?", tone="ask", ask=True))
    f.add("main", Card(4, 1, "git-merge", "Merge to main", tone="good"))
    f.link("pr", "lint", sides="rl")
    f.link("pr", "tests")
    f.link("pr", "security", sides="rl")
    f.link("lint", "container", sides="rt")
    f.link("tests", "container")
    f.link("container", "review")
    f.link("security", "review", sides="rb")
    f.link("review", "main", label="yes")
    f.link("review", "pr", label="no, change it", sides="tt", bend=142)
    return f


@picture
def release() -> Picture:
    f = Flow(
        "A release goes to staging, waits for approval, migrates the database and starts with 5 % of the traffic.",
        columns=6,
        gap=(34, 46),
        stack=True,
    )
    for n, (key, icon, title, detail, tone) in enumerate(
        (
            ("build", "package-check", "Build once", "And sign the image", "step"),
            ("staging", "flask-conical", "Staging", "Same image, sample data", "step"),
            ("approve", "user-round-check", "Approve", "A second person", "people"),
            ("migrate", POSTGRES, "Migrate", "Add only, never remove", "data"),
            ("canary", "split", "5 % of traffic", "For 30 minutes", "step"),
            ("healthy", "gauge", "Healthy?", "Errors and books are fine", "ask"),
        )
    ):
        f.add(key, Card(n, 0, icon, title, detail, tone, ask=key == "healthy"))
    f.add("all", Card(5, 1, "rocket", "All traffic", tone="good"))
    f.add("back", Card(4, 1, "undo-2", "Old image", "Go back at once", tone="stop"))
    f.link("build", "staging", "approve", "migrate", "canary", "healthy")
    f.link("healthy", "all", label="yes", leave=20, enter=20)
    f.link("healthy", "back", label="no", leave=-30, segment=1)
    return f


@picture
def incident() -> Picture:
    f = Flow(
        "Acknowledge, stop wrong postings, roll back or follow the runbook, check, then review.",
        columns=4,
        gap=(52, 46),
    )
    f.add("alert", Card(0, 0, "bell-ring", "Alert", tone="stop", pill=True))
    f.add("ack", Card(1, 0, "user-round-check", "Acknowledge", tone="step", number=1))
    f.add(
        "impact",
        Card(2, 0, "book-open-check", "Could postings be wrong?", tone="ask", ask=True, number=2),
    )
    f.add("stop", Card(3, 0, "ban", "Stop the source", "Pause the job or the release", "stop"))
    f.add(
        "recent",
        Card(2, 1, "rocket", "Was there a recent release?", tone="ask", ask=True, number=3),
    )
    f.add("rollback", Card(1, 1, "undo-2", "Roll back", "The code, not the data"))
    f.add("runbook", Card(2, 2, "scroll-text", "Follow the runbook"))
    f.add("check", Card(1, 2, "gauge", "Check", "Metrics, then bank reconcile", number=4))
    f.add("fine", Card(1, 3, "activity", "All fine?", tone="ask", ask=True))
    f.add("help", Card(2, 3, "life-buoy", "Call a second person", tone="people"))
    f.add(
        "review",
        Card(0, 3, "clipboard-check", "Review", "Within two working days", "good", number=5),
    )
    f.link("alert", "ack", "impact")
    f.link("impact", "stop", label="yes")
    f.link("impact", "recent", label="no")
    f.link("stop", "recent", sides="br")
    f.link("recent", "rollback", label="yes")
    f.link("recent", "runbook", label="no")
    f.link("rollback", "check")
    f.link("runbook", "check")
    f.link("check", "fine")
    f.link("fine", "help", label="no")
    f.link("help", "runbook")
    f.link("fine", "review", label="yes")
    return f


# --- Security and compliance ------------------------------------------------------------------


@picture
def trust_boundaries() -> Picture:
    f = Flow(
        "Browsers and attackers reach only the API. The API and the worker reach the database with a limited login.",
        columns=3,
        gap=(104, 36),
    )
    f.add("attacker", Card(0, 0, "skull", "Attacker", tone="stop"))
    f.add("customer", Card(0, 1, "globe", "Customer's browser", tone="people"))
    f.add("staff", Card(0, 2.35, "users", "Staff", "Signed in, limited by role", "people"))
    f.add("api", Card(1, 1, "tech/fastapi", "API", "TLS and gateway in front", "data"))
    f.add("worker", Card(2, 0, "activity", "Worker and jobs"))
    f.add("db", Card(2, 1, POSTGRES, "PostgreSQL", "Row-level security", "data"))
    f.add("backup", Card(2, 2, "archive", "Backups", tone="data"))
    f.group("Not trusted", "triangle-alert", ["attacker", "customer"], "stop")
    f.group("Trust boundary 1", "shield-check", ["api"], "step")
    f.group("Trust boundary 2: private network", "lock", ["worker", "db", "backup"], "step")
    f.link("attacker", "api", sides="rl", enter=-10)
    f.link("customer", "api", enter=0)
    f.link("staff", "api", sides="rb")
    f.link("api", "db", label="limited\nlogin")
    f.link("worker", "db")
    f.link("db", "backup")
    return f


@picture
def sign_in() -> Picture:
    s = Sequence(
        "The API verifies the password with Argon2id and gives a token for 15 minutes. Every failure looks the same.",
        width=940,
        head=180,
    )
    s.person("u", "circle-user-round", "User", "people")
    s.person("a", "tech/fastapi", "API", "data")
    s.person("d", POSTGRES, "PostgreSQL", "data")
    s.say("u", "a", "Username and password")
    s.say("a", "d", "Lock the user row")
    s.do("a", "Verify with Argon2id, even for an unknown user")
    s.frame("Right password, not locked, active", "circle-check")
    s.say("a", "d", "Reset the failure count")
    s.say("a", "u", "Token for 15 minutes", reply=True)
    s.other("Anything else", "circle-x")
    s.say("a", "d", "Count the failure, lock after five")
    s.say("a", "u", "401, always the same text", reply=True)
    s.end()
    s.say("u", "a", "Request with the token")
    s.do("a", "Check signature and expiry")
    s.say("a", "d", "Active? Same token version?")
    s.say("a", "u", "Answer", reply=True)
    return s


@picture
def aml() -> Picture:
    f = Flow(
        "Three rules read each posted transaction. A person decides what an alert means.",
        columns=5,
        gap=(46, 26),
        stack=True,
    )
    f.add("event", Card(0, 1, "inbox", "New event", "transaction.posted", "data"))
    f.add("large", Card(1, 0, "banknote", "Large cash", "10,000 or more", "ask", ask=True))
    f.add(
        "split",
        Card(
            1,
            1,
            "split",
            "Structuring",
            "Three smaller deposits pass 10,000 in 7 days",
            "ask",
            ask=True,
        ),
    )
    f.add(
        "rapid",
        Card(
            1,
            2,
            "timer",
            "Rapid movement",
            "80 % of 5,000 or more leaves within a day",
            "ask",
            ask=True,
        ),
    )
    f.add("alert", Card(2, 1, "bell-ring", "Alert", "One per rule and case", "stop"))
    f.add("person", Card(3, 1, "user-round-search", "Compliance decides", tone="people"))
    f.add("dismissed", Card(4, 0, "circle-check", "Dismiss", "Good reason, with a note", "good"))
    f.add("freeze", Card(4, 1, "snowflake", "Freeze", "Needs time to look", "data"))
    f.add("reported", Card(4, 2, "send", "Report", "Suspicious, with a note", "stop"))
    for rule in ("large", "split", "rapid"):
        f.link("event", rule, sides="rl")
        f.link(rule, "alert", sides="rl")
    f.link("alert", "person")
    for result in ("dismissed", "freeze", "reported"):
        f.link("person", result, sides="rl")
    return f


@picture
def three_lines() -> Picture:
    f = Flow(
        "The governing body stands above three lines: the business, risk and compliance, and internal audit.",
        columns=3,
        gap=(56, 50),
    )
    f.add("board", Card(1, 0, "landmark", "Governing body", tone="people"))
    f.add(
        "first",
        Card(
            0,
            1,
            "wrench",
            "First line",
            "Business and engineering. Own the risks of what they build",
            number=1,
        ),
    )
    f.add(
        "second",
        Card(
            1,
            1,
            "shield-check",
            "Second line",
            "Risk and compliance. Set standards and challenge",
            "ask",
            number=2,
        ),
    )
    f.add(
        "third",
        Card(2, 1, "eye", "Third line", "Internal audit. Checks independently", "data", number=3),
    )
    f.link("board", "first", tip=False)
    f.link("board", "second", tip=False)
    f.link("board", "third", tip=False)
    f.link("first", "second", tip=False, dashed=True)
    return f


# --- The API, tests and learning --------------------------------------------------------------


@picture
def api_answers() -> Picture:
    f = Flow(
        "What a client should do after each status code of a payment.",
        columns=5,
        gap=(22, 76),
        stack=True,
    )
    f.add(
        "answer",
        Card(
            2,
            0,
            "circle-question-mark",
            "Which status?",
            "The answer to a payment",
            "ask",
            ask=True,
        ),
    )
    for n, (icon, label, title, detail, tone) in enumerate(
        (
            ("circle-check", "201", "Done", "replayed: true means that it was done before", "good"),
            ("log-in", "401", "Sign in", "Then retry with the same key", "people"),
            ("bug", "409", "Fix the client", "The key belongs to another request", "stop"),
            (
                "file-text",
                "422",
                "Tell the user",
                "Show the reason. Use a new key after a change",
                "ask",
            ),
            ("refresh-cw", "429, 503, none", "Wait and retry", "With the same key", "step"),
        )
    ):
        f.add(label, Card(n, 1, icon, title, detail, tone))
        f.link("answer", label, label=label, bend=-22, segment=1 if n == 2 else 2)
    return f


class Pyramid:
    LEVELS = (
        ("shield-check", "API and security", "The attacker's view", "stop"),
        (POSTGRES, "Integration", "Real PostgreSQL, concurrency, crashes", "data"),
        ("tech/cucumber", "BDD", "Examples a business person can read", "good"),
        ("repeat", "Property-based", "Rules that hold for every input", "people"),
        ("blocks", "Unit", "One rule, no database, milliseconds", "step"),
    )

    def draw(self, theme: str) -> Canvas:
        c = Canvas(
            theme,
            1000,
            452,
            "Five kinds of tests, from fast unit tests at the bottom to API and security tests at the top.",
        )
        for n, (icon, title, detail, tone) in enumerate(self.LEVELS):
            w, y = 388 + n * 110, 28 + n * 80
            c.box(558 - w / 2, y, w, 68)
            c.tile(icon, 429, y + 34, tone)
            c.text(464, y + 30, title, size=15, bold=True)
            c.text(464, y + 50, detail, colour="soft")
        c.wire([(66, 412), (66, 40)])
        c.label(66, 226, "Slower,\ncloser to\nthe real\nbank")
        return c


@picture
def test_pyramid() -> Picture:
    return Pyramid()


@picture
def red_green() -> Picture:
    f = Flow(
        "Write a failing test, make it pass, tidy up, and start again.",
        columns=3,
        gap=(70, 40),
        width=900,
        below=22,
    )
    f.add("red", Card(0, 0, "circle-x", "Red", "Write a test that fails", "stop", number=1))
    f.add(
        "green", Card(1, 0, "circle-check", "Green", "The least code that passes", "good", number=2)
    )
    f.add(
        "tidy", Card(2, 0, "refresh-cw", "Refactor", "Tidy up, tests stay green", "step", number=3)
    )
    f.link("red", "green", "tidy")
    f.link("tidy", "red", label="next rule", sides="bb", bend=2)
    return f


@picture
def learning_path() -> Picture:
    f = Flow(
        "Six steps: ledger, products, database, concurrency, security and delivery.",
        columns=6,
        gap=(34, 40),
        stack=True,
    )
    for n, (icon, title, detail, tone) in enumerate(
        (
            ("scale", "Ledger", "Debits and credits", "step"),
            ("blocks", "Products", "Rules as code", "step"),
            (POSTGRES, "Database", "Rules in SQL", "data"),
            ("lock", "Concurrency", "Locks and retries", "ask"),
            ("shield-check", "Security", "Six layers", "people"),
            ("rocket", "Delivery", "Tests to release", "good"),
        )
    ):
        f.add(str(n), Card(n, 0, icon, title, detail, tone, number=n + 1))
    f.link("0", "1", "2", "3", "4", "5")
    return f


def main() -> int:
    files = {
        OUT / f"{name}-{theme}.svg": make().draw(theme).svg()
        for name, make in PICTURES.items()
        for theme in THEMES
    }
    if "--check" in sys.argv:
        old = [p.name for p, svg in files.items() if not p.exists() or p.read_text("utf-8") != svg]
        extra = [p.name for p in OUT.glob("*.svg") if p not in files]
        for name in old + extra:
            print(f"Out of date: docs/diagrams/{name}")
        return 1 if old or extra else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for path, svg in files.items():
        path.write_text(svg, encoding="utf-8", newline="\n")
    print(f"{len(PICTURES)} pictures, {len(files)} files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
