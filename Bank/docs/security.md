# Security

This page says what is worth protecting, who might attack it, what stops them and what is still
missing.

## What we protect

1. **The ledger.** Nobody can create money, move it without permission or hide that it moved.
2. **Customer data.** Names, balances and tax numbers.
3. **Logins.** Customers and, above all, staff.
4. **Evidence.** The records that show who did what.

## Threat model

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/trust-boundaries-dark.svg">
  <img src="diagrams/trust-boundaries-light.svg" alt="Browsers and attackers reach only the API. The API and the worker reach the database with a limited login.">
</picture>

Threats by [STRIDE](https://learn.microsoft.com/azure/security/develop/threat-modeling-tool-threats) type:

| Threat | Example | What stops it | Test |
| --- | --- | --- | --- |
| **S**poofing | Guess a password | Argon2id, lockout after 5 failures, rate limit, same answer for unknown users | `TestLogin` |
| | Forge a token | Fixed algorithm; signature, issuer, audience and expiry are checked | `TestTokens` |
| **T**ampering | Change a posting with SQL | No right to update, triggers, reconciliation | `test_database_rules.py`, `TestTampering` |
| | Send an amount such as `-5` or `NaN` | Strict input models and the money parser | `test_bad_input_is_refused` |
| **R**epudiation | "I never approved that rate" | Audit log with a hash chain | `test_a_changed_audit_log_is_found` |
| **I**nformation disclosure | Read someone else's account by changing the id | Row-level security; the answer is 404, as for a missing account | `test_customers_cannot_see_each_other` |
| | Steal a database backup | Tax numbers are encrypted with a key that is not in the database | `test_tax_numbers_are_encrypted` |
| | Read secrets in logs or errors | Redaction; errors show only a request id | `TestLogs`, `test_unexpected_errors_reveal_nothing` |
| **D**enial of service | Send huge or many requests | 64 KB limit, rate limit, timeouts | `TestHttp` |
| **E**levation of privilege | A teller approves a rate | Role permissions on every route | `test_every_role_on_every_route` |
| | One member of staff acts alone | A second person must approve | `test_nobody_approves_their_own_request` |

## Signing in

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/sign-in-dark.svg">
  <img src="diagrams/sign-in-light.svg" alt="The API verifies the password with Argon2id and gives a token for 15 minutes. Every failure looks the same.">
</picture>

- The console keeps the token in memory, not in browser storage. A new tab must sign in again.
- Signing out raises the user's token version. All older tokens stop working at once.
- The user is read from the database for every request, so a disabled user is stopped immediately
  and not after 15 minutes.

**A known cost:** someone who knows a username can lock that login for 15 minutes by failing five
times. The alternative, unlimited guesses, is worse. A real bank adds a second factor and device
checks.

## Who may do what

| Permission | Customer | Teller | Operations | Compliance | Auditor |
| --- | :---: | :---: | :---: | :---: | :---: |
| Read own accounts, transfer | ✓ | | | | |
| Read all accounts | | ✓ | ✓ | ✓ | ✓ |
| Register customers, open accounts, cash, loans | | ✓ | | | |
| Reverse a transaction | | | ✓ | | |
| Ask for and approve parameter changes | | | ✓ | | |
| Freeze accounts, decide on alerts | | | | ✓ | |
| Read reports | | | ✓ | | ✓ |
| Read the audit log | | | | | ✓ |

The person who handles cash cannot reverse a transaction, and the auditor can only read. There is no
"admin" role that can do everything. Staff logins are created on the server with
`bank create-staff`, not through the API.

## Data

| Data | Protection |
| --- | --- |
| Passwords | Argon2id with 64 MB memory. Old hashes are upgraded at the next login |
| Tax numbers | AES-256-GCM. The customer id is part of the encryption, so a value copied to another customer cannot be read |
| Secrets | Environment variables. The app refuses to start with a short key |
| Logs | JSON with route templates, not ids. Passwords and tokens are removed |
| Metrics | A separate port. No names, numbers or ids |

### Change the encryption key

Every stored value starts with a version byte. To change the key: release code that can read
versions 1 and 2 and writes version 2, encrypt the old values again in small groups, then remove
the old key.

## Browser

Every answer has a content security policy without `unsafe-inline`, plus headers against framing and
content sniffing. The console adds text with `textContent`, never as HTML. Tokens travel in a header
and not in a cookie, so another website cannot use a customer's session. No other website is allowed
to call the API.

## Supply chain

- `uv.lock` fixes every package version and its hash.
- GitHub Actions are fixed to a commit, because a tag can be moved.
- `pip-audit` and CodeQL run on every pull request and every week. Dependabot waits seven days before
  it suggests a new release.
- The container has no build tools, no root user and a read-only file system.

## What is missing

These gaps are known. Close them before any real use.

| Gap | Why it matters |
| --- | --- |
| No second factor | A stolen password is enough to sign in |
| No TLS inside the project | A gateway in front must provide it |
| The rate limit is in one process | Several servers would each count alone |
| Keys come from environment variables | A key management service would control and record their use |
| The audit chain is in the same database | An owner could rebuild the whole chain. Send the newest hash to another system each day |
| No independent penetration test | The author's own tests are not enough |
