# Expense Tracker — Software Requirements Specification

## 1. Purpose and Scope
A personal web application for recording expenses in categories and seeing where the money goes each month. Users create categories with a color, add expenses with an amount and a date, filter them by category and month, and see a monthly summary per category. It is one web app with a REST API and a SQLite database. Recommended stack: Python, FastAPI, SQLite, plain HTML/CSS/JavaScript. There is no login. Amounts are in one currency (TRY) and have at most two decimals.

Out of scope: incomes, budgets, multiple currencies, bank imports, user accounts.

## 2. Users
- Individual user: manages categories and expenses and reads the monthly summary.

## 3. Functional Requirements
- FR-1: A category has a name and a color written as a hex code (#RRGGBB).
- FR-2: The category name is trimmed, cannot be empty and must be 50 characters or fewer. Two categories cannot have the same name (ignoring case).
- FR-3: The category list is sorted by name and shows the total amount spent in each category (all time).
- FR-4: A category that still has expenses cannot be deleted; an empty one can.
- FR-5: An expense has a category, a description, an amount and a date (spent_on, YYYY-MM-DD).
- FR-6: The description is trimmed, cannot be empty and must be 200 characters or fewer.
- FR-7: The amount must be greater than 0 and at most 1000000. It is rounded to two decimals when saved.
- FR-8: The expense list is sorted by date, newest first; expenses on the same date are sorted by id, newest first.
- FR-9: The expense list can be filtered by category and by month (YYYY-MM) and searched by description (ignoring case, any part). Filters can be combined; with none, all expenses are returned. The response also gives the total of the listed expenses.
- FR-10: The user can open, edit and delete an expense. Editing follows the same rules as adding.
- FR-11: The monthly summary gives, for one month, the total, the number of expenses and the total per category (only categories with expenses in that month, largest total first).

## 4. Non-Functional Requirements
- NFR-1: Data is stored in SQLite and survives a restart.
- NFR-2: Every API error answers with a JSON body {"error": "message"}.
- NFR-3: Amounts are returned as numbers with at most two decimals (for example 12.5 or 12.55).
- NFR-4: User text is displayed as text, never as HTML.

## 5. API Contract
All bodies are JSON. created_at is an ISO 8601 timestamp set by the server.

### 5.1 GET /api/categories
200: {"count": n, "categories": [{"id", "name", "color", "total_amount", "created_at"}]} sorted by name.

### 5.2 POST /api/categories
Body: {"name": "Groceries", "color": "#16A34A"}
201: {"id", "name", "color", "created_at"}
Errors:
- 400 {"error": "Category name cannot be empty."}
- 400 {"error": "Category name must be 50 characters or fewer."}
- 400 {"error": "Color must be a hex code like #1A2B3C."}
- 409 {"error": "This category already exists."}

### 5.3 DELETE /api/categories/{id}
200: {"id": id, "deleted": true}
- 404 {"error": "Category not found."}
- 409 {"error": "Category has expenses and cannot be deleted."}

### 5.4 GET /api/expenses
Query parameters (optional): category_id, month (YYYY-MM), search.
200: {"count": n, "total": t, "expenses": [{"id", "category_id", "category_name", "description", "amount", "spent_on", "created_at"}]}
- 400 {"error": "Month must be in YYYY-MM format."} when month is given in another format.

### 5.5 POST /api/expenses
Body: {"category_id": 1, "description": "Weekly shopping", "amount": 450.75, "spent_on": "2026-11-03"}
201: {"id", "category_id", "category_name", "description", "amount", "spent_on", "created_at"}
Errors:
- 400 {"error": "Description cannot be empty."}
- 400 {"error": "Description must be 200 characters or fewer."}
- 400 {"error": "Amount must be greater than 0."}
- 400 {"error": "Amount must be 1000000 or less."}
- 400 {"error": "Date must be in YYYY-MM-DD format."}
- 404 {"error": "Category not found."}

### 5.6 GET /api/expenses/{id}
200: the expense object. 404 {"error": "Expense not found."}

### 5.7 PUT /api/expenses/{id}
Body: any of category_id, description, amount, spent_on; fields not sent stay as they are.
200: the updated expense. Errors: those of 5.5 and 404 {"error": "Expense not found."}

### 5.8 DELETE /api/expenses/{id}
200: {"id": id, "deleted": true}. 404 {"error": "Expense not found."}

### 5.9 GET /api/summary?month=YYYY-MM
200: {"month": "2026-11", "total": t, "count": n, "by_category": [{"category_id", "category_name", "total"}]}
- 400 {"error": "Month must be in YYYY-MM format."} when month is missing or in another format.

## 6. Pages
- P-1 Expenses (index.html): a form to add an expense (category dropdown, description, amount, date defaulting to today), the expense table with edit and delete buttons, filters for category and month, a search box, and the total of the listed expenses.
- P-2 Categories (categories.html): the category list with a color dot and total; a form with a name field and a color picker; a delete button that shows the API error when the category still has expenses.
- P-3 Monthly summary (summary.html): a month picker, the total, and a horizontal bar per category drawn in the category's color.
- P-4 Edit expense (edit.html?id=n): the expense form filled with current values.
All pages share a side navigation on desktop and a top bar on phones, with links to P-1, P-2 and P-3.

## 7. Design
- Color palette (calm finance): primary #0D9488 (teal), primary dark #115E59, accent #F97316 (orange, used for totals), background #F0FDFA, surface #FFFFFF, text #134E4A, muted text #5F7C7A, border #CCFBF1, danger #E11D48, success #059669.
- Font: "Nunito Sans", falling back to Segoe UI and sans-serif; amounts use a monospaced font "JetBrains Mono" aligned to the right with two decimals and the suffix " TRY".
- Layout: side navigation 220px wide on desktop; content max width 960px; tables with zebra rows (#F8FFFE); cards with 10px rounded corners.

## 8. Acceptance Criteria
- AC-1: Creating category "Groceries" with color "#16A34A" answers 201.
- AC-2: Color "green" answers 400 "Color must be a hex code like #1A2B3C."
- AC-3: Creating "groceries" again answers 409 "This category already exists."
- AC-4: An expense of 450.75 on 2026-11-03 answers 201.
- AC-5: Amount 0 answers 400 "Amount must be greater than 0."; amount -5 answers the same.
- AC-6: Amount 1000001 answers 400 "Amount must be 1000000 or less."
- AC-7: Expense for category 9999 answers 404 "Category not found."
- AC-8: Filtering by month 2026-11 lists only November expenses with the right total.
- AC-9: Month "11-2026" answers 400 "Month must be in YYYY-MM format."
- AC-10: Deleting a category with expenses answers 409 "Category has expenses and cannot be deleted."
- AC-11: The summary for 2026-11 gives the right total and per-category totals.
- AC-12: Editing an expense amount changes the totals.
- AC-13: A deleted expense answers 404 "Expense not found."
