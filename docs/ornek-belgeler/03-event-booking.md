# Event Booking — Software Requirements Specification

## 1. Purpose and Scope
A web application where an organizer publishes events with a limited number of seats and visitors book seats. The system prevents overbooking, prevents the same email from booking the same event twice and shows how many seats are left. It is one web app with a REST API and a SQLite database. Recommended stack: Python, FastAPI, SQLite, plain HTML/CSS/JavaScript. There is no login.

Out of scope: payments, user accounts, emails, waiting lists, seat maps.

## 2. Users
- Organizer: creates, edits and deletes events and sees the bookings of an event.
- Visitor: books seats for an event and cancels a booking.

## 3. Functional Requirements
- FR-1: An event has a title, a venue, a date (YYYY-MM-DD) and a capacity (number of seats).
- FR-2: The title and venue are trimmed. The title cannot be empty and must be 150 characters or fewer. The venue cannot be empty.
- FR-3: The capacity is a whole number between 1 and 10000 (inclusive).
- FR-4: The event list is sorted by date, earliest first; events on the same date are sorted by title. Each event shows seats_booked and seats_left.
- FR-5: The event list can be searched by title (ignoring case, any part) and filtered by venue (ignoring case, exact match). Filters can be combined; with none, all events are returned.
- FR-6: The organizer can edit an event. The capacity cannot be set lower than the seats already booked.
- FR-7: The organizer can delete an event; its bookings are deleted with it.
- FR-8: A booking has an attendee name, an attendee email and a number of seats between 1 and 10 (inclusive).
- FR-9: The attendee name is trimmed and cannot be empty. The email must contain one "@" with text before it and a "." in the part after it.
- FR-10: A booking is refused when it asks for more seats than are left.
- FR-11: The same email (ignoring case) cannot book the same event twice.
- FR-12: The bookings of one event can be listed, oldest first.
- FR-13: A booking can be cancelled (deleted); its seats become free again.
- FR-14: The statistics show the number of events, the number of bookings and the total number of booked seats.

## 4. Non-Functional Requirements
- NFR-1: Data is stored in SQLite and survives a restart.
- NFR-2: Every API error answers with a JSON body {"error": "message"}.
- NFR-3: Two bookings arriving at the same moment must not together exceed the capacity.
- NFR-4: User text is displayed as text, never as HTML.

## 5. API Contract
All bodies are JSON. created_at is an ISO 8601 timestamp set by the server.

### 5.1 GET /api/events
Query parameters (optional): search, venue.
200: {"count": n, "events": [{"id", "title", "venue", "event_date", "capacity", "seats_booked", "seats_left", "created_at"}]}

### 5.2 POST /api/events
Body: {"title": "Jazz Night", "venue": "Blue Hall", "event_date": "2027-03-14", "capacity": 50}
201: {"id", "title", "venue", "event_date", "capacity", "seats_booked": 0, "seats_left", "created_at"}
Errors:
- 400 {"error": "Event title cannot be empty."}
- 400 {"error": "Event title must be 150 characters or fewer."}
- 400 {"error": "Venue cannot be empty."}
- 400 {"error": "Event date must be in YYYY-MM-DD format."}
- 400 {"error": "Capacity must be between 1 and 10000."}

### 5.3 GET /api/events/{id}
200: the event object of 5.1. 404 {"error": "Event not found."}

### 5.4 PUT /api/events/{id}
Body: any of title, venue, event_date, capacity; fields not sent stay as they are.
200: the updated event. Errors: those of 5.2, 404 {"error": "Event not found."}, and
- 409 {"error": "Capacity cannot be lower than seats already booked."}

### 5.5 DELETE /api/events/{id}
200: {"id": id, "deleted": true}. 404 {"error": "Event not found."}

### 5.6 POST /api/events/{id}/bookings
Body: {"attendee_name": "Ada Lovelace", "attendee_email": "ada@example.com", "seats": 2}
201: {"id", "event_id", "attendee_name", "attendee_email", "seats", "created_at"}
Errors (checked in this order):
- 404 {"error": "Event not found."}
- 400 {"error": "Attendee name cannot be empty."}
- 400 {"error": "A valid email address is required."}
- 400 {"error": "Seats must be between 1 and 10."}
- 409 {"error": "This email already has a booking for this event."}
- 409 {"error": "Not enough seats left."}

### 5.7 GET /api/events/{id}/bookings
200: {"count": n, "bookings": [booking objects]} oldest first. 404 {"error": "Event not found."}

### 5.8 DELETE /api/bookings/{id}
200: {"id": id, "deleted": true}. 404 {"error": "Booking not found."}

### 5.9 GET /api/stats
200: {"total_events": a, "total_bookings": b, "total_seats_booked": c}

## 6. Pages
- P-1 Events (index.html): event cards sorted by date with title, venue, date and a "seats left" bar; a search box and a venue filter; a "Book" button on each card. Sold-out events show a "Sold out" badge and no Book button.
- P-2 Book (book.html?event_id=n): event summary and a booking form (name, email, seats). Success shows a confirmation; API errors are shown above the form.
- P-3 Organizer (admin.html): a form to create an event, a table of events with edit and delete buttons, and per event a link to its bookings with a cancel button per booking.
- P-4 Statistics (stats.html): the three totals as large numbers.
All pages share a top bar with the app name and links to P-1, P-3 and P-4.

## 7. Design
- Color palette (evening theme): primary #7C3AED (violet), primary dark #5B21B6, accent #F472B6 (pink), background #0F0B1E (near black), surface #1C1633, text #F5F3FF, muted text #A78BFA, border #2E2650, success #22C55E, danger #F87171, sold-out badge #EF4444.
- Fonts: headings "Poppins" 600, body "Inter", falling back to sans-serif; base size 15px.
- Layout: dark background, cards with 14px rounded corners and a subtle violet glow on hover; grid of 3 cards on desktop, 1 on phone; the seats-left bar turns from green to red as the event fills up.

## 8. Acceptance Criteria
- AC-1: Creating "Jazz Night" with capacity 3 answers 201 with seats_left 3.
- AC-2: Capacity 0 answers 400 "Capacity must be between 1 and 10000."
- AC-3: Date "14-03-2027" answers 400 "Event date must be in YYYY-MM-DD format."
- AC-4: A booking of 2 seats answers 201 and seats_left becomes 1.
- AC-5: The same email (other case) booking again answers 409 "This email already has a booking for this event."
- AC-6: Booking 2 seats when 1 is left answers 409 "Not enough seats left."
- AC-7: Email "ada-at-example" answers 400 "A valid email address is required."
- AC-8: Seats 11 answers 400 "Seats must be between 1 and 10."
- AC-9: Lowering the capacity below booked seats answers 409.
- AC-10: Booking for event 9999 answers 404 "Event not found."
- AC-11: Cancelling a booking frees its seats.
- AC-12: Search "jazz" finds "Jazz Night".
- AC-13: /api/stats shows the right totals.
