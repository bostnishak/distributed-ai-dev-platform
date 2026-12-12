# Recipe Book — Software Requirements Specification

## 1. Purpose and Scope
A web application for keeping cooking recipes. Users add recipes with a category, preparation time and number of servings, attach ingredients to each recipe, find recipes by category, name or time, and see a small summary of the collection. The system is one web app with a REST API and a SQLite database. Recommended stack: Python, FastAPI, SQLite, plain HTML/CSS/JavaScript. There is no login.

Out of scope: user accounts, photos, ratings, shopping lists, unit conversion.

## 2. Users
- Home cook: adds, edits, searches and deletes recipes and their ingredients.

## 3. Functional Requirements
- FR-1: The user can add a recipe with a name, a category, a preparation time in minutes, a number of servings and instructions.
- FR-2: The recipe name is trimmed of leading and trailing spaces before it is checked and saved.
- FR-3: The recipe name cannot be empty and must be 120 characters or fewer.
- FR-4: Two recipes cannot have the same name; the comparison ignores upper/lower case.
- FR-5: The category is one of: breakfast, lunch, dinner, dessert, snack.
- FR-6: The preparation time is a whole number between 1 and 600 minutes (inclusive).
- FR-7: The number of servings is a whole number between 1 and 50 (inclusive).
- FR-8: Instructions are optional text up to 5000 characters.
- FR-9: The user can list recipes sorted alphabetically by name. The list can be filtered by category, limited to a maximum preparation time, and searched by name (ignoring case, matching any part). Filters can be combined. With no filter and no search, all recipes are returned.
- FR-10: The user can open a recipe and see all its fields and its ingredients.
- FR-11: The user can edit a recipe; the same rules as when adding apply.
- FR-12: The user can delete a recipe; its ingredients are deleted with it.
- FR-13: The user can add an ingredient (name and quantity text such as "200 g") to an existing recipe and delete an ingredient.
- FR-14: The summary shows the total number of recipes, the number per category and the average preparation time rounded to one decimal place (0 when there are no recipes).

## 4. Non-Functional Requirements
- NFR-1: Data is stored in SQLite and survives a restart of the application.
- NFR-2: Every API error answers with a JSON body {"error": "message"}.
- NFR-3: User text is displayed as text, never interpreted as HTML.
- NFR-4: The pages work on a phone screen (360px wide) and on a desktop.

## 5. API Contract
All bodies are JSON. created_at is an ISO 8601 timestamp set by the server.

### 5.1 GET /api/recipes
Query parameters (all optional): category, max_minutes, search. Empty or missing means "no filter".
200: {"count": n, "recipes": [{"id", "name", "category", "prep_minutes", "servings", "created_at"}]} sorted by name (case-insensitive).
- 400 {"error": "Category must be one of breakfast, lunch, dinner, dessert, snack."} when category is given and not in the list.

### 5.2 POST /api/recipes
Body: {"name": "Pancakes", "category": "breakfast", "prep_minutes": 20, "servings": 4, "instructions": "Mix and fry."}
201: {"id", "name", "category", "prep_minutes", "servings", "instructions", "created_at"}
Errors:
- 400 {"error": "Recipe name cannot be empty."}
- 400 {"error": "Recipe name must be 120 characters or fewer."}
- 400 {"error": "Category must be one of breakfast, lunch, dinner, dessert, snack."}
- 400 {"error": "Preparation time must be between 1 and 600 minutes."}
- 400 {"error": "Servings must be between 1 and 50."}
- 409 {"error": "This recipe already exists."}

### 5.3 GET /api/recipes/{id}
200: {"id", "name", "category", "prep_minutes", "servings", "instructions", "created_at", "ingredients": [{"id", "name", "quantity"}]}
404 {"error": "Recipe not found."}

### 5.4 PUT /api/recipes/{id}
Body: any of the fields of 5.2; fields not sent stay as they are.
200: the updated recipe (as in 5.2). Errors: those of 5.2 and 404 {"error": "Recipe not found."}. Renaming to the name of another recipe answers 409.

### 5.5 DELETE /api/recipes/{id}
200: {"id": id, "deleted": true}. 404 {"error": "Recipe not found."}

### 5.6 POST /api/recipes/{id}/ingredients
Body: {"name": "Flour", "quantity": "200 g"}
201: {"id", "recipe_id", "name", "quantity"}
Errors:
- 400 {"error": "Ingredient name cannot be empty."}
- 404 {"error": "Recipe not found."}

### 5.7 DELETE /api/ingredients/{id}
200: {"id": id, "deleted": true}. 404 {"error": "Ingredient not found."}

### 5.8 GET /api/stats
200: {"total_recipes": n, "by_category": {"breakfast": a, "lunch": b, "dinner": c, "dessert": d, "snack": e}, "average_prep_minutes": x}
All five categories are always present, with 0 when empty.

## 6. Pages
- P-1 Recipes (index.html): recipe cards in a grid with name, category badge, time and servings; a search box, a category dropdown and a "max minutes" field filter the grid.
- P-2 New / edit recipe (recipe_form.html): a form with all recipe fields; on edit it is filled with the current values. API errors are shown above the form.
- P-3 Recipe detail (recipe.html?id=n): all fields, the instructions as text, the ingredient list with a delete button per ingredient and a small form to add an ingredient; a delete-recipe button with a confirmation.
- P-4 Summary (stats.html): totals per category as bars and the average preparation time.
All pages share a header with the app name and links to P-1, P-2 and P-4.

## 7. Design
- Color palette (warm kitchen): primary #C2410C (terracotta), primary dark #9A3412, accent #EAB308 (saffron), background #FFF7ED (cream), surface #FFFFFF, text #292524, muted text #78716C, border #FED7AA, success #15803D, danger #B91C1C.
- Category badge colors: breakfast #F59E0B, lunch #10B981, dinner #6366F1, dessert #EC4899, snack #8B5CF6.
- Fonts: headings "Merriweather" (serif), body "Source Sans 3", falling back to Georgia and sans-serif; base size 16px.
- Layout: max width 1000px; recipe grid of 3 columns on desktop, 2 on tablet, 1 on phone; cards with 12px rounded corners.

## 8. Acceptance Criteria
- AC-1: Adding "Pancakes" (breakfast, 20 min, 4 servings) answers 201.
- AC-2: A recipe named "  " answers 400 "Recipe name cannot be empty."
- AC-3: Adding "PANCAKES" again answers 409 "This recipe already exists."
- AC-4: Category "brunch" answers 400 with the category message.
- AC-5: prep_minutes 0 or 601 answers 400 "Preparation time must be between 1 and 600 minutes."
- AC-6: servings 51 answers 400 "Servings must be between 1 and 50."
- AC-7: Filtering by category=dinner shows only dinner recipes.
- AC-8: max_minutes=30 hides a recipe that takes 90 minutes.
- AC-9: Searching "cake" finds "Pancakes".
- AC-10: An ingredient added to a recipe appears in GET /api/recipes/{id}.
- AC-11: Recipe 9999 answers 404 "Recipe not found."
- AC-12: After deleting a recipe its ingredients are gone as well.
- AC-13: /api/stats shows the right totals and average.
