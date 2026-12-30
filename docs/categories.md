# Categories and rules

- One category list for the household, kept in the ledger and edited by the admin. Rules are personal.
- Everything stored refers to neutral ids (`C0001`); people, the AI, commands and exports see names. Renaming touches one row.
- "Uncategorized" and the types that aren't spending (income, transfers, card payments, crypto) are fixed, because totals depend on them.
- Each category says in words what belongs in it; the AI sorts by that.

**Removing one** (`finance/sorting/category_removal.py`) leaves its transactions unsorted, or moves them and its rules to another. The dialog says beforehand how many are touched. Restoring brings back everything not sorted again since.

**Checking past transactions for one** (`finance/sorting/category_check.py`) asks the AI, per merchant, only whether it belongs in the new category or stays. Nothing changes until the person accepts. Rows sorted by hand are listed apart.
