# Bank reconciliation

In Team workspace, open Bank reconciliation. Download the CSV template, then enter your bank statement rows using the columns in order:

```csv
date,description,amount,reference
2027-01-15,Camera supplier,-100.00,TX-001
2027-01-16,Client payment,250.00,TX-002
```

Use ISO dates and CAD amounts. Deposits are positive and withdrawals negative. Each reference must be stable and unique within the account label. Reimporting an identical row is safe. Conflicting references are rejected. Imports are limited to 2 MB and 10,000 rows. Use separate labels for separate CAD accounts. The portal does not connect to your bank.

Select an unmatched row to review exact-amount ledger candidates. Matching is manual and one-to-one. Credit notes reverse the direction. A foreign-currency ledger entry can match only when a CAD rate is recorded and the converted amount matches exactly. Fees, split payments, transfers and exchange differences need accountant review. Excluded rows require a reason. Reset a match before editing or voiding the linked ledger entry. The reconciliation history records imports, matches, exclusions and resets.

CSV and PDF exports use the selected dates and account filter. Keep original bank statements and independently back up the database. This workflow does not reconcile opening and closing bank statement balances or replace a general ledger.
