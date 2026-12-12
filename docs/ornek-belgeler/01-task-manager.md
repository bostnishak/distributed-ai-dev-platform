# Task Manager — Software Requirements Specification

## 1. Purpose and Scope
A small web application where a team keeps projects and the tasks inside them. Users create projects, add tasks with a priority and an optional due date, move tasks between statuses, and see simple statistics. The system is a single web app with a REST API and a SQLite database. Recommended stack: Python, FastAPI, SQLite, plain HTML/CSS/JavaScript. There is no login; everyone who opens the app is the same user.

Out of scope: user accounts, comments, file attachments, notifications.

## 2. Users
- Team member: creates projects and tasks, updates task status, deletes finished work.

## 3. Functional Requirements
- FR-1: The user can create a project with a name and an optional description.
- FR-2: The project name is trimmed of leading and trailing spaces before it is checked and saved.
- FR-3: A project name cannot be empty and must be 100 characters or fewer.
- FR-4: Two projects cannot have the same name; the comparison ignores upper/lower case.
- FR-5: The user can list all projects, sorted alphabetically by name; each project shows how many tasks it has.
- FR-6: The user can open one project and see its details.
- FR-7: The user can delete a project; all of its tasks are deleted with it.
- FR-8: The user can add a task to an existing project with a title, a priority (low, medium or high; default medium) and an optional due date (YYYY-MM-DD).
- FR-9: The task title is trimmed, cannot be empty and must be 150 characters or fewer.
- FR-10: A new task always starts with status "todo".
- FR-11: The user can change a task's title, status (todo, in_progress, done), priority or due date.
- FR-12: The user can delete a task.
- FR-13: The task list can be filtered by project, status and priority, and searched by title. The search ignores upper/lower case and matches any part of the title. Filters can be combined. With no filter and no search, all tasks are returned.
- FR-14: Tasks are listed in the order they were created (oldest first).
- FR-15: The statistics view shows the total number of tasks, the number per status and the number per priority.

## 4. Non-Functional Requirements
- NFR-1: Data is stored in SQLite and survives a restart of the application.
- NFR-2: Every API error answers with a JSON body of the form {"error": "message"}.
- NFR-3: User text is shown as text, never as HTML (no script injection).
- NFR-4: Each API call answers within one second for up to 1000 tasks.

## 5. API Contract
All bodies are JSON. Dates are strings in YYYY-MM-DD format. created_at is an ISO 8601 timestamp set by the server.

### 5.1 GET /api/projects
200: {"count": n, "projects": [{"id", "name", "description", "task_count", "created_at"}]} sorted by name (A–Z, case-insensitive).

### 5.2 POST /api/projects
Body: {"name": "Website Redesign", "description": "Q1 work"}
201: {"id", "name", "description", "created_at"}
Errors:
- 400 {"error": "Project name cannot be empty."}
- 400 {"error": "Project name must be 100 characters or fewer."}
- 409 {"error": "This project already exists."}

### 5.3 GET /api/projects/{id}
200: {"id", "name", "description", "task_count", "created_at"}
404 {"error": "Project not found."}

### 5.4 DELETE /api/projects/{id}
200: {"id": id, "deleted": true}. Its tasks are deleted too.
404 {"error": "Project not found."}

### 5.5 GET /api/tasks
Query parameters (all optional): project_id, status, priority, search.
200: {"count": n, "tasks": [{"id", "project_id", "title", "status", "priority", "due_date", "created_at"}]} oldest first.
An empty or missing parameter means "no filter".

### 5.6 POST /api/tasks
Body: {"project_id": 1, "title": "Design homepage", "priority": "high", "due_date": "2026-12-31"}
priority and due_date are optional (priority defaults to "medium", due_date to null).
201: {"id", "project_id", "title", "status": "todo", "priority", "due_date", "created_at"}
Errors:
- 400 {"error": "Task title cannot be empty."}
- 400 {"error": "Task title must be 150 characters or fewer."}
- 400 {"error": "Priority must be low, medium or high."}
- 400 {"error": "Due date must be in YYYY-MM-DD format."}
- 404 {"error": "Project not found."}

### 5.7 GET /api/tasks/{id}
200: the task object. 404 {"error": "Task not found."}

### 5.8 PUT /api/tasks/{id}
Body: any of {"title", "status", "priority", "due_date"}. Fields that are not sent stay as they are.
200: the updated task object.
Errors: the title, priority and due date errors of 5.6, and
- 400 {"error": "Status must be todo, in_progress or done."}
- 404 {"error": "Task not found."}

### 5.9 DELETE /api/tasks/{id}
200: {"id": id, "deleted": true}. 404 {"error": "Task not found."}

### 5.10 GET /api/stats
200: {"total": n, "by_status": {"todo": a, "in_progress": b, "done": c}, "by_priority": {"low": x, "medium": y, "high": z}}
All six keys are always present, with 0 when there are none.

## 6. Pages
- P-1 Projects (index.html): list of projects with their task counts, a form to add a project, a delete button per project. Clicking a project opens its board.
- P-2 Board (board.html?project_id=n): the project's tasks in three columns (To do, In progress, Done). A form adds a task (title, priority, due date). Each card has buttons to move it to another status and to delete it. Priority is shown as a colored badge.
- P-3 All tasks (tasks.html): a table of all tasks with a search box and dropdown filters for status and priority.
- P-4 Statistics (stats.html): totals per status and per priority as simple horizontal bars.
Every page has the same top navigation bar with links to P-1, P-3 and P-4. Error messages from the API are shown above the form in red.

## 7. Design
- Color palette: primary #2563EB (blue), primary dark #1E40AF, background #F8FAFC, surface/cards #FFFFFF, text #0F172A, muted text #64748B, border #E2E8F0, success/done #16A34A, warning/in progress #F59E0B, danger/high priority #DC2626.
- Font: "Inter", falling back to system-ui, sans-serif; base size 15px.
- Layout: centered content, max width 1100px, cards with 8px rounded corners and a light shadow; the board uses three equal columns on wide screens and one column under 700px.
- Buttons: filled primary for main actions, outlined for secondary, red text for delete.

## 8. Acceptance Criteria
- AC-1: Creating "Website Redesign" answers 201 and the project appears in the list.
- AC-2: Creating a project with name "   " answers 400 "Project name cannot be empty."
- AC-3: Creating "website redesign" after AC-1 answers 409 "This project already exists."
- AC-4: A name of 101 characters answers 400 "Project name must be 100 characters or fewer."
- AC-5: Getting project 9999 answers 404 "Project not found."
- AC-6: Adding a task "Design homepage" with priority high answers 201 with status "todo".
- AC-7: A task with priority "urgent" answers 400 "Priority must be low, medium or high."
- AC-8: A task for project 9999 answers 404 "Project not found."
- AC-9: A due date "12/31/2026" answers 400 "Due date must be in YYYY-MM-DD format."
- AC-10: Searching tasks for "DESIGN" finds "Design homepage".
- AC-11: Setting a task's status to "finished" answers 400 "Status must be todo, in_progress or done."
- AC-12: After moving a task to done, /api/stats counts it under by_status.done.
- AC-13: A deleted task answers 404 "Task not found." afterwards.
- AC-14: Data added before a restart is still there after it.
