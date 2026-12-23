Feature: Withdrawals
  The bank pays out only money that the customer may use.

  Scenario Outline: An everyday account stops at its limit
    Given an everyday account with a balance of <opening> and an overdraft of <overdraft>
    When the customer withdraws <amount>
    Then the withdrawal is <result>
    And the balance is <closing>

    Examples: No overdraft
      | opening | overdraft | amount | result   | closing |
      | 100.00  | 0.00      | 40.00  | accepted | 60.00   |
      | 100.00  | 0.00      | 100.00 | accepted | 0.00    |
      | 100.00  | 0.00      | 100.01 | refused  | 100.00  |

    Examples: With an overdraft
      | opening | overdraft | amount | result   | closing |
      | 100.00  | 50.00     | 150.00 | accepted | -50.00  |
      | 100.00  | 50.00     | 150.01 | refused  | 100.00  |

  Scenario: The first savings withdrawal of the month is free
    Given a savings account with a balance of 100.00
    When the customer withdraws 10.00
    And the customer withdraws 10.00
    Then the balance is 79.00

  Scenario: A lost reply does not take the money twice
    Given an everyday account with a balance of 100.00 and an overdraft of 0.00
    When the customer withdraws 80.00 but the reply is lost
    And the app sends the same request again
    Then the withdrawal is accepted
    And the balance is 20.00
