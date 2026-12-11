# Student Course Registration — Software Requirements Specification

## 1. Purpose and Scope
A web application for a small school office to register students, publish courses with a limited number of places and enroll students in courses. It prevents double enrollment and over-full courses and shows simple statistics. It is one web app with a REST API and a SQLite database. Recommended stack: Python, FastAPI, SQLite, plain HTML/CSS/JavaScript. There is no login; the office staff are the only users.

Out of scope: grades, timetables, prerequisites, payments, student logins.

## 2. Users
- Office staff: adds students and courses, enrolls students and removes enrollments.

## 3. Functional Requirements
- FR-1: A student has a full name and an email address.
- FR-2: The full name is trimmed, cannot be empty and must be 100 characters or fewer.
- FR-3: The email is trimmed and stored in lower case. It must contain one "@" with text before it and a "." in the part after it. Two students cannot have the same email.
- FR-4: The student list is sorted by full name and can be searched by name or email (ignoring case, any part); with no search, all students are returned.
- FR-5: Opening a student shows the courses the student is enrolled in.
- FR-6: A course has a code, a title and a capacity. The code is two to four capital letters followed by three digits (for example CS101). Codes are unique.
- FR-7: The course title is trimmed, cannot be empty and must be 150 characters or fewer. The capacity is a whole number between 1 and 300.
- FR-8: The course list is sorted by code and shows the number of enrolled students and the places left. It can be searched by code or title (ignoring case, any part).
- FR-9: A course's title and capacity can be changed; the capacity cannot be set lower than the current number of enrolled students.
- FR-10: A student can be enrolled in a course. The same student cannot be enrolled twice in the same course, and a course cannot take more students than its capacity.
- FR-11: An enrollment can be removed; the place becomes free again.
- FR-12: The statistics show the number of students, courses and enrollments, and the code of the fullest course (highest enrolled/capacity ratio; null when there are no enrollments).

## 4. Non-Functional Requirements
- NFR-1: Data is stored in SQLite and survives a restart.
- NFR-2: Every API error answers with a JSON body {"error": "message"}.
- NFR-3: Two enrollments arriving at the same moment must not together exceed the capacity.
- NFR-4: User text is displayed as text, never as HTML.

## 5. API Contract
All bodies are JSON. created_at is an ISO 8601 timestamp set by the server.

### 5.1 GET /api/students
Query (optional): search. 200: {"count": n, "students": [{"id", "full_name", "email", "created_at"}]} sorted by full_name.

### 5.2 POST /api/students
Body: {"full_name": "Ada Lovelace", "email": "Ada@Example.com"}
201: {"id", "full_name", "email", "created_at"} (email in lower case)
Errors:
- 400 {"error": "Full name cannot be empty."}
- 400 {"error": "Full name must be 100 characters or fewer."}
- 400 {"error": "A valid email address is required."}
- 409 {"error": "A student with this email already exists."}

### 5.3 GET /api/students/{id}
200: {"id", "full_name", "email", "created_at", "courses": [{"enrollment_id", "course_id", "code", "title"}]}
404 {"error": "Student not found."}

### 5.4 GET /api/courses
Query (optional): search. 200: {"count": n, "courses": [{"id", "code", "title", "capacity", "enrolled", "seats_left", "created_at"}]} sorted by code.

### 5.5 POST /api/courses
Body: {"code": "CS101", "title": "Intro to Programming", "capacity": 2}
201: {"id", "code", "title", "capacity", "enrolled": 0, "seats_left", "created_at"}
Errors:
- 400 {"error": "Course code must look like CS101."}
- 400 {"error": "Course title cannot be empty."}
- 400 {"error": "Course title must be 150 characters or fewer."}
- 400 {"error": "Capacity must be between 1 and 300."}
- 409 {"error": "This course code already exists."}

### 5.6 PUT /api/courses/{id}
Body: any of title, capacity; fields not sent stay as they are.
200: the updated course. Errors: the title and capacity errors of 5.5, 404 {"error": "Course not found."}, and
- 409 {"error": "Capacity cannot be lower than current enrollment."}

### 5.7 POST /api/enrollments
Body: {"student_id": 1, "course_id": 1}
201: {"id", "student_id", "course_id", "created_at"}
Errors (checked in this order):
- 404 {"error": "Student not found."}
- 404 {"error": "Course not found."}
- 409 {"error": "Student is already enrolled in this course."}
- 409 {"error": "Course is full."}

### 5.8 DELETE /api/enrollments/{id}
200: {"id": id, "deleted": true}. 404 {"error": "Enrollment not found."}

### 5.9 GET /api/stats
200: {"students": a, "courses": b, "enrollments": c, "fullest_course": "CS101" or null}

## 6. Pages
- P-1 Students (index.html): a form to add a student, a searchable table of students; clicking a row opens P-2.
- P-2 Student detail (student.html?id=n): the student's courses with a "Remove" button per course and a dropdown of courses with places left plus an "Enroll" button. API errors are shown above the form.
- P-3 Courses (courses.html): a form to add a course, a searchable table with code, title, enrolled/capacity and a progress bar; inline editing of title and capacity.
- P-4 Dashboard (stats.html): four tiles with the statistics.
All pages share a header with the school name "Registration Office" and links to P-1, P-3 and P-4.

## 7. Design
- Color palette (academic): primary #1E3A8A (navy), primary light #3B82F6, accent #CA8A04 (gold), background #F9FAFB, surface #FFFFFF, text #111827, muted text #6B7280, border #D1D5DB, success #15803D, danger #B91C1C, full-course badge #B91C1C.
- Fonts: headings "Libre Baskerville" (serif), body "Lato", falling back to Georgia and sans-serif; base size 15px.
- Layout: navy header bar with gold underline; content max width 1080px; tables with sticky headers; the capacity progress bar is blue under 80% full, gold from 80%, red when full.

## 8. Acceptance Criteria
- AC-1: Adding student "Ada Lovelace" with "Ada@Example.com" answers 201 and stores "ada@example.com".
- AC-2: Adding another student with "ADA@example.com" answers 409 "A student with this email already exists."
- AC-3: Email "ada.example.com" answers 400 "A valid email address is required."
- AC-4: Course code "cs101" or "C1" answers 400 "Course code must look like CS101."
- AC-5: Capacity 301 answers 400 "Capacity must be between 1 and 300."
- AC-6: Creating CS101 twice answers 409 "This course code already exists."
- AC-7: Enrolling a student answers 201 and the course shows enrolled 1.
- AC-8: Enrolling the same student again answers 409 "Student is already enrolled in this course."
- AC-9: Enrolling a third student in a course of capacity 2 answers 409 "Course is full."
- AC-10: Lowering the capacity below the enrollment answers 409.
- AC-11: Enrolling student 9999 answers 404 "Student not found."
- AC-12: Removing an enrollment frees the place.
- AC-13: /api/stats shows the right totals and the fullest course.
