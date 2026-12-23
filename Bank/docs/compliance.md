# Compliance

New Zealand rules that shape this code. This page is for learning. It is not legal advice, and the
rules can change. Follow the links for the current text. They were checked in December 2026.

| Rule | In short | In this project |
| --- | --- | --- |
| Large cash transactions | Banks report domestic cash transactions of NZD 10,000 or more to the Police Financial Intelligence Unit ([NZ Police](https://www.police.govt.nz/advice/businesses-and-organisations/financial-intelligence-unit-fiu/prescribed-transactions)) | The rule `large_cash` raises an alert |
| Transaction monitoring | In June 2026 the High Court ordered ASB to pay NZD 6.731 million for failings that included monitoring ([Reserve Bank](https://www.rbnz.govt.nz/news-and-events/news/2026/06/asb-bank-ordered-to-pay-largest-aml-cft-penalty-to-date)) | Events cannot be lost, and each decision on an alert is recorded |
| Withholding tax | Banks deduct tax from interest. Without a tax number the rate is 45 % ([Inland Revenue](https://www.ird.govt.nz/rwt/deducting/requirements)) | The customer's rate is used when interest is paid |
| Outsourcing, BS11 | Large banks must keep basic services running if a supplier fails ([Reserve Bank](https://www.rbnz.govt.nz/regulation-and-supervision/banks/prudential-requirements/outsourcing-policy)) | Plain SQL and Python, so the data does not depend on one vendor |
| Depositor compensation | Since 1 July 2025 each depositor is protected up to NZD 100,000 at each institution ([Banking Ombudsman](https://bankomb.org.nz/guides-and-cases/quick-guides/other/depositor-compensation-scheme)) | The total for each customer comes from one ledger |

## AML monitoring

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/aml-dark.svg">
  <img src="diagrams/aml-light.svg" alt="Three rules read each posted transaction. A person decides what an alert means.">
</picture>

Only the first limit comes from a regulation. The other two are examples. A real bank sets its limits
from its own risk assessment, tunes them with data and has them reviewed.

![The console shows an open structuring alert with two buttons, Dismiss and Report](../assets/screenshots/alerts.png)

The code never tells a customer that an alert exists.

## Three lines

Many banks share the work of managing risk between three groups. An engineer is in the first one.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="diagrams/three-lines-dark.svg">
  <img src="diagrams/three-lines-light.svg" alt="The governing body stands above three lines: the business, risk and compliance, and internal audit.">
</picture>

What this means for a change in this repository:

| Question from risk or audit | Where the answer is |
| --- | --- |
| Who changed it, and who approved it? | Pull request, review and commit |
| How do you know that it works? | Tests in the same pull request |
| Who changed the interest rate? | `parameter_changes` and the audit log |
| Can one person move money alone? | [Permission table](security.md#who-may-do-what) |
| Can the records be changed? | [Database rules](database.md#rules-that-the-database-enforces) |

## Personal data

- Collect only what is needed. There is no date of birth or address here, because nothing uses them.
- The tax number is encrypted, and only its last three digits can be shown.
- Tests and demo data use invented people and `example.com`.
