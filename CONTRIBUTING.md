# Contributing

## Set up

```bash
make setup
docker compose up --detach db
export BANK_TEST_DATABASE_URL="postgresql://postgres:$(grep '^BANK_OWNER_PASSWORD=' .env | cut -d= -f2)@localhost:5432/postgres"
make check test
```

`make test-fast` needs no database and takes a few seconds.

## Make a change

1. Create a short branch from `main`, such as `fix/retry-after-withdrawal`.
2. Write a test that fails.
3. Change the code until it passes, then tidy up.
4. Run `make format check test`.
5. Open a small pull request and fill in the template.

Write commit subjects as an instruction, such as "Check for retries before the balance". Use the
body to explain why.

## Rules that reviews look for

- Money is a `Decimal`. A test fails if a float appears in the core code.
- Only `PostingEngine.post` writes to the ledger.
- `domain` and `products` do not import the database or the web framework.
- An applied migration is never edited. Add a new file.
- A new route needs a line in the access table in `tests/api/test_api_security.py`.
- Pictures are code. Edit `scripts/build_diagrams.py`, run `make diagrams` and commit the new files.
  `make check` fails if they do not match.
- A decision that is hard to undo gets a short record in `docs/adr`.
