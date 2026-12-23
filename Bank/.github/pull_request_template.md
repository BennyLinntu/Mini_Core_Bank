## What changes for the user

## Why

## How it was tested

## Checklist

- [ ] A test fails without this change
- [ ] Money uses `Decimal`, and every new movement goes through the posting engine
- [ ] New routes are listed in `ACCESS` in `tests/api/test_api_security.py`
- [ ] Applied migrations were not edited
- [ ] No secrets or personal data in code, tests or logs
