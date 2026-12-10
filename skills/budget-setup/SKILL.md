---
name: budget-setup
description: Sets up a household budget spreadsheet. Interviews the user about who is tracking, their pay, the spending categories and a yearly amount for each, then builds an Excel workbook to import into Google Sheets and walks them through filling in the rest. Use when someone wants to start budgeting, set next year's budget, or fill in the household finance template.
---

# Budget setup

Builds the yearly household budget workbook (Settings, Income, Budget,
Monthly Expenses, two Expense Logs, Accounts, Net Worth, Savings Log and a
Dashboard tab, all formulas live) and helps the user fill it in. Everything
runs on their machine; ask for no logins, account numbers or passwords.

The workbook is made by `scripts/build_template.py` (Python 3.9+, needs
`openpyxl`: `pip install openpyxl`). Run it from this skill's folder.

## 1. Interview (a few questions at a time, not all at once)

1. **Who is tracking.** Their first name, and a partner's first name if the
   budget is shared (leave `--partner` out if it's just them).
2. **Year** the budget is for.
3. **Pay frequency** for each person: 12 monthly, 24 twice a month, 26 every
   other week.
4. **Categories.** Show the default groups below and ask what to drop, add or
   rename. Keep it short: fewer than about 25 categories is easier to keep up.
5. **A yearly amount per category.** Ask for rough numbers, in dollars per
   year. If they have last year's spending (a bank or card export, a
   spreadsheet), offer to total it by category and use that as a starting
   point, then ask what changes next year (a raise, a move, a new child).
   Round to the nearest $50 or $100; precision here is false comfort.
   **If they don't know their numbers**, don't build a plan with only the
   few amounts they know. Offer a method instead: add up the last three
   months of a card or bank statement by category, or for each category
   offer a rough range to choose from (for example groceries per person per
   month: under $300, $300 to $500, over $500), say these are typical guesses
   and not advice, and use the middle of the range they pick. Put in an
   amount only after they accept it.
6. **A housing payment that includes a down payment or principal** (a
   mortgage whose entries are partly savings): mark it `in_totals` = `no`
   so it doesn't count as spending.

Default groups, with the exact category names (the "Other" in each group
has its own name, and every category name must be unique across the whole
plan, because the sheet matches expenses to a category by its name alone):

- Utilities: Cleaning, Electricity, Heat/gas, Utilities - Other, Trash,
  TV/Phone/Internet, Water
- Uncategorized: General
- Entertainment: Games, Movies, Music, Entertainment - Other, Sports
- Food and drink: Dining out, Groceries, Liquor, Food and drink - Other
- Home: Electronics, Furniture, Household supplies, Maintenance, Mortgage,
  Home - Other, Pets, Rent, Services
- Transportation: Bicycle, Bus/train, Car, Gas/fuel, Hotel,
  Transportation - Other, Parking, Plane, Taxi
- Life: Childcare, Clothing, Education, Gifts, Insurance, Medical expenses,
  Life - Other, Taxes

Put only the categories they will use in the plan: leave out the rest
rather than listing them at $0.

## 2. Write the plan

Save what they decided as `budget plan <year>.csv` with this header and one
row per category, in dollars per year. `in_totals` is optional (`yes`/`no`):

```
group,category,yearly_budget,in_totals
Food and drink,Groceries,9600,yes
Food and drink,Dining out,3000,yes
Home,Rent,28800,yes
```

Show them the CSV and the total, and the total against their take-home pay
if they gave it, before building. Fix anything they flag.

## 3. Build the workbook

```
pip install openpyxl
python scripts/build_template.py --budgets "budget plan 2027.csv" \
  --year 2027 --name Alex --partner Sam --paychecks 24 --partner-paychecks 26 \
  --out "Budget - 2027.xlsx"
```

Without `--budgets` the default categories carry zero amounts. Without
`--partner` the partner columns stay empty. Tell them where the file is.

## 4. Import it into Google Sheets

Drive, **New > File upload**, then open the file and choose **File > Save as
Google Sheets**. Or sheets.google.com, **File > Import > Upload**. Excel
works too, but the Dashboard tab's top-5 lists are Google Sheets formulas
and stay blank elsewhere.

## 5. Fill in the rest, in tab order

Amber cells are inputs; everything else calculates. Walk through them one
tab at a time and wait for them before moving on:

- **Settings**: already set from the interview; check the names and year.
- **Income**: each person's per-paycheck gross pay, withholding and 401(k)
  from a pay stub. Take-home and yearly totals calculate.
- **Budget**: the yearly amounts are already in from the plan. Sanity-check
  that spending plus savings fits inside take-home.
- **Expense Log** (and **Partner Expense Log** for a partner): one row per
  expense in the existing columns. The column that matters is **My Owed**
  (column I): that person's share of the expense, whoever paid. A shared
  bill goes in both logs with each person's share. A Splitwise CSV export
  pastes in as is; otherwise one row per transaction from a bank or card
  statement, with `My Owed` = the amount, is enough. Categories must match
  a Sub-Category on the Budget tab exactly.
- **Accounts**: current balance of each bank, brokerage and loan account,
  entered by hand. (Importing balances automatically needs a separate
  pipeline; skip it.)
- **Net Worth**: list each account once with a **Balance Key** (the account's
  label from Accounts) and each person's % of it: 100/0 for one person's,
  50/50 for joint, and the house and mortgage at full value with each owner's
  %. Enter the mortgage balance as a negative number. Just one person:
  100% on every row.
- **Savings Log**: optional. Dividends, interest and realized gains for the
  year.
- **Dashboard**: fills itself in.

Month end: on Net Worth, copy the finished month's column and paste values
only so it stops changing; record what each person put into each account
that month in the contributions rows at the bottom.

## Notes

- Never ask for or store passwords, full account numbers or credentials.
  Balances and categories are enough.
- Amounts are dollars per year in the plan CSV, per paycheck on Income.
- If the user later wants a different year's workbook with new amounts, redo
  steps 2 to 3 with a new CSV; the old workbook is never changed.
