# Manual test: Course reviews (Thumbs Up / Thumbs Down)

| | |
|---|---|
| **Epic** | E8 (doc 01): US-801, US-802, US-803 |
| **Picks** | L-04 (database), U3-17 (service), U1-22 (UI) |
| **Branch** | `feature/user-reviews` |
| **Needs** | Migration `0035_course_reviews.sql` applied to the **DEV** project, demo accounts and sample orders loaded ([apply-database.md](../deployment/apply-database.md)) |

Tick each box as you go. Write the result (Pass / Fail + a short note) next to any box that fails, and take a screenshot.

## Before you start

- [ ] `streamlit run app/streamlit_app.py` opens with no "not configured" error.
- [ ] You know the demo passwords (from the trainer, never from the repo).

Accounts used below (from [demo-accounts.md](../deployment/demo-accounts.md) and `seed/02_sample_orders.sql`):

| Who | Account | Owns (confirmed orders) |
|---|---|---|
| **Guest** | not signed in | nothing |
| **Buyer** | Demo Learner (`customer@skillforge.example`) | Python for Data Beginners, SQL for Analysts, Prompt Engineering Fundamentals |
| **Non-buyer** | Second Learner (`learner2@skillforge.example`) | only Intro to Machine Learning |
| **Staff** | Demo Staff (`staff@skillforge.example`) | nothing (staff can't vote unless they bought the course) |

The test course is **Python for Data Beginners** (the buyer owns it, the non-buyer doesn't).

## 1. Guest (not signed in)

- [ ] **US-802 AC1:** Home and Courses: every course card shows a ratings line under the price ("N up · N down" or "No ratings yet").
- [ ] **US-802 AC3:** A course with no votes says "No ratings yet", not "0 up · 0 down".
- [ ] **US-802 AC1:** Open Python for Data Beginners. The side column has a **Learner ratings** box with the counts.
- [ ] **US-801 AC5:** The box shows **no thumb buttons**, only the counts and the note "Sign in and purchase this course to rate it."
- [ ] **US-802 AC1:** "Related courses" cards at the bottom also show the ratings line.

## 2. Non-buyer (Second Learner)

- [ ] Sign in as Second Learner and open Python for Data Beginners.
- [ ] **US-801 AC5:** Read-only counts and the note "Purchase this course to rate it." No thumb buttons.
- [ ] Open Intro to Machine Learning (which this user owns): thumb buttons **are** shown.
- [ ] Sign in as **Demo Staff**, open Python for Data Beginners: read-only counts and "Purchase this course to rate it." (staff don't get extra voting rights).

## 3. Buyer (Demo Learner)

Write down the counts on Python for Data Beginners before you start: up = ___, down = ___.

- [ ] **US-801 AC1:** Two buttons: **Thumbs Up · N** and **Thumbs Down · N**, with the caption "You bought this course. Was it worth it? Choose a thumb."
- [ ] **US-801 AC6:** Click **Thumbs Up**. A toast says "Thanks! You gave this course a Thumbs Up." The Thumbs Up count goes up by 1 straight away.
- [ ] **US-801 AC4:** Thumbs Up is now the filled (indigo, primary) button, **and** the caption says "You gave this course a Thumbs Up. Click it again to remove your rating." (the choice is in words, not only color).
- [ ] **US-801 AC3:** Click **Thumbs Down**. Toast "You changed your rating to Thumbs Down." Up goes back down by 1, down goes up by 1, and Thumbs Down is now the filled button.
- [ ] **US-801 AC2:** Counts changed by exactly 1 each time: there is still only one vote from you.
- [ ] **US-801 AC3:** Click **Thumbs Down** again. Toast "Your rating was removed." Both counts are back to what you wrote down, and neither button is filled.
- [ ] Refresh the browser (F5) after voting: your choice is still shown (it is saved in the database, not only the page).
- [ ] Vote Thumbs Up, open **Courses**: the card for Python for Data Beginners shows the new count. (Other people's browsers may take up to 60 seconds, US-802 AC5.)
- [ ] Click a thumb twice very fast: no error appears, and the result is still a single vote.

## 4. Privacy and safety (US-803)

- [ ] **US-803 AC1:** There is no text box anywhere for writing a review or comment.
- [ ] **US-803 AC2:** Nowhere in the app shows who voted, or how a specific person voted, only totals.
- [ ] **US-803 AC3:** No "top reviewers" list, reviewer names or avatars.
- [ ] **US-801 AC8:** Voting doesn't change XP in the header or award a badge.
- [ ] **US-802 AC2:** (Staff, optional) Cancel the buyer's order containing the course (Admin > Orders). Reload the course page: that buyer's vote no longer counts, and the buyer now sees read-only counts with "Purchase this course to rate it." Place a new order to restore it.

## 5. Security rules in the database (Lead, optional)

Run in the Supabase **SQL editor** of the DEV project. Each block ends with `rollback`, so nothing is kept.

- [ ] A guest can read totals but not rows:
  ```sql
  begin;
  set local role anon;
  select * from public.course_review_counts(array(select id from public.courses));  -- works
  select * from public.course_reviews;  -- ERROR: permission denied
  rollback;
  ```
- [ ] Automated version: `python -m pytest tests/integration/test_reviews_integration.py -q` with the `SUPABASE_TEST_*` variables set (a **test** project, see the file's docstring). Expect 8 passed.

## 6. Mobile width (390 px)

Open browser dev tools (F12) and use the device toolbar at **390 px** wide (for example "iPhone 12/13/14").

- [ ] Course cards stack one per row; the ratings line fits on one line and doesn't overflow.
- [ ] On the course page, the Learner ratings box appears under the buy box (columns stack).
- [ ] The two thumb buttons are side by side, easy to tap (at least about 44 px tall), and their labels aren't cut off. If they wrap onto two lines, that's fine as long as nothing is hidden.
- [ ] The toast is readable and doesn't cover the buttons permanently.
- [ ] There is no sideways scrolling on the page.

## 7. Accessibility (NFR-UX)

- [ ] Tab through the course page with the keyboard: both thumb buttons get a visible focus ring and work with Enter / Space.
- [ ] Counts are written with words ("12 up · 3 down", "Thumbs Up · 12"), never a bare number.
- [ ] The selected thumb is named in the caption, so it doesn't depend on color alone.

## Result

| Tester | Date | Browser | Pass / Fail | Notes |
|---|---|---|---|---|
| | | | | |
