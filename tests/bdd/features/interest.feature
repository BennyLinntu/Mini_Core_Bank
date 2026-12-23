Feature: Savings interest
  Interest is worked out every day and paid once a month, after tax.

  Scenario Outline: Interest for April
    Given a savings account opened on 2026-04-01 with <balance>
    And the customer pays tax at <tax> percent
    When April has ended
    Then the interest before tax is <gross>
    And the balance is <closing>

    Examples:
      | balance  | tax  | gross  | closing  |
      | 36500.00 | 33   | 90.00  | 36560.30 |
      | 36500.00 | 10.5 | 90.00  | 36580.55 |
      | 60000.00 | 33   | 139.73 | 60093.62 |

  Scenario: A new rate needs a second person
    Given a member of operations asks for a new savings rate
    When the same person tries to approve it
    Then the approval is refused
    When a colleague approves it
    Then the change is approved
