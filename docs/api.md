# API

The API is HTTP with JSON. Start the server and open <http://localhost:8000/docs> to try it. The
explorer is off in production.

## Endpoints

| Method and path | Who | What it does |
| --- | --- | --- |
| `POST /v1/auth/token` | Everyone | Sign in and get a token for 15 minutes |
| `POST /v1/auth/logout` | Everyone | End every session of this user |
| `GET /v1/me` | Everyone | The signed-in user and their permissions |
| `GET /v1/accounts` | Everyone | Own accounts, or all accounts for staff |
| `GET /v1/accounts/{id}` | Everyone | One account |
| `GET /v1/accounts/{id}/statement` | Everyone | Statement lines, newest first |
| `GET /v1/products` | Everyone | Products and today's parameters |
| `GET /v1/loans/quote` | Everyone | Repayment table for an amount and a number of months |
| `POST /v1/transfers` | Customer | Pay another account, or repay a loan |
| `POST /v1/customers` | Teller | Register a customer |
| `POST /v1/accounts` | Teller | Open an account |
| `POST /v1/accounts/{id}/close` | Teller | Close an empty account |
| `POST /v1/cash/deposits` | Teller | Take in cash |
| `POST /v1/cash/withdrawals` | Teller | Pay out cash |
| `POST /v1/loans` | Teller | Open a loan and pay it out |
| `POST /v1/transactions/{id}/reversal` | Operations | Correct a mistake |
| `POST /v1/products/{code}/parameter-changes` | Operations | Ask for a new value |
| `GET /v1/parameter-changes` | Operations | List the requests |
| `POST /v1/parameter-changes/{id}/{decision}` | Operations | `approve` or `reject` a colleague's request |
| `GET /v1/aml/alerts` | Compliance | List alerts |
| `POST /v1/aml/alerts/{id}/decision` | Compliance | Dismiss or report an alert |
| `POST /v1/accounts/{id}/freeze` | Compliance | Stop customer payments |
| `POST /v1/accounts/{id}/unfreeze` | Compliance | Allow them again |
| `GET /v1/reports/trial-balance` | Operations, auditor | Totals for each ledger account |
| `GET /v1/reports/reconciliation` | Operations, auditor | Result of the four checks |
| `GET /v1/audit-log` | Auditor | Staff and security actions |

"Everyone" means every signed-in user, except for the first line. Three more addresses need no
token: `/health/live`, `/health/ready` and the console at `/console/`.

## Conventions

- **Money is text**, such as `"25.00"`. A JSON number could lose precision, so it is refused.
- **Every request that moves money needs an `Idempotency-Key` header** with 8 to 100 characters. Use
  a new UUID for each new action and the same one for each retry.
- **Unknown fields are refused**, so a spelling mistake cannot go unnoticed.
- **Lists use a cursor.** Send `next_before` from one page as `before` for the next.

## Example: a transfer

```http
POST /v1/transfers HTTP/1.1
Authorization: Bearer eyJ…
Idempotency-Key: 5b0f6c5e-3b0e-4c55-9a55-0f6a1c1f3f11
Content-Type: application/json

{
  "source_account_id": "7a1b0c62-8f0e-4b7e-9f55-0a6f5b2f9c10",
  "target_account_number": "MCB1000000032",
  "amount": "12.50",
  "description": "Lunch"
}
```

```json
{
  "id": "b7f7c7c0-2f38-4a86-8d0c-5a9a4a0e7a55",
  "kind": "transfer",
  "value_date": "2026-12-23",
  "replayed": false
}
```

## Errors

Errors follow [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457). Programs should look at `code`,
which does not change. People can read `detail`.

```json
{
  "type": "about:blank",
  "status": 422,
  "code": "insufficient_funds",
  "title": "The transaction was rejected",
  "detail": "The available balance is too low.",
  "request_id": "0f6e0a3b8c7d4d0f9a53c1b1f3f7c2aa"
}
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/api-answers-dark.svg">
  <img src="diagrams/api-answers-light.svg" alt="What a client should do after each status code of a payment.">
</picture>

| Status | `code` | Meaning |
| --- | --- | --- |
| 401 | `authentication_failed` | The token is missing, expired or wrong |
| 403 | `permission_denied` | Your role does not allow this |
| 404 | `not_found` | It does not exist, or it is not yours |
| 409 | `conflict`, `idempotency_conflict` | The state changed, or the key was used for something else |
| 422 | `invalid_request` | A field is wrong. `errors` lists them |
| 422 | `insufficient_funds`, `account_frozen`, `account_closed`, `loan_overpayment`, `loan_no_withdrawals` | A rule refused the movement |
| 429 | `too_many_requests` | Slow down |
| 503 | `busy` | The account or database is busy. Try again |
