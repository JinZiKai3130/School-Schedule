# Smart Schedule Desktop – Project Specification

## Project Overview
A desktop schedule application built with Electron. It allows users to upload a PDF timetable, automatically parse and generate a visual schedule, switch between daily/weekly views, receive real‑time countdowns and reminders, and enjoy native desktop integration (system tray, floating window, auto‑start). The goal is to provide a seamless, intelligent timetable management tool for college students.

## Core Objectives
- **Automated PDF import** – upload a PDF and have courses extracted and placed correctly.
- **Desktop‑first experience** – tray icon, floating always‑on‑top window, and boot startup.
- **Smart time awareness** – countdown to next class, configurable pre‑class alerts, and system notifications.
- **Flexible scheduling** – daily/weekly views, temporary event insertion, course rescheduling.
- **Personalisation** – theme colour switching and rich course information fields.

---

## Technology Stack
| Category | Technology |
|----------|------------|
| Desktop Framework | Electron |
| Frontend | HTML5 + CSS3 + JavaScript (ES6+) |
| PDF Parsing | pdf.js or pdfplumber‑wasm |
| Data Storage | electron‑store / localStorage |
| Styling | CSS Variables (for theming) |
| Build Tool | electron‑builder |

---

## Feature Requirements

### P0 – Core Features (Must‑have)

1. **PDF Schedule Import**
   - Drag‑and‑drop or file‑picker upload.
   - Extract text/table data using a PDF library.
   - Use rule‑based or AI‑assisted matching to identify course name, time, venue, instructor.
   - Auto‑fill the schedule grid; provide a manual correction popup if parsing fails.

2. **Schedule Display & View Switching**
   - **Daily view** – list courses for a selected date, sorted by start time.
   - **Weekly view** – standard 7‑column grid with odd/even week support.
   - **Current course highlight** – automatically highlight the ongoing class and show “Time until class ends: XX min”.
   - **Week number indicator** – display the current academic week at the top.

3. **Countdown & Reminders**
   - Real‑time countdown (HH:MM:SS) to the next class.
   - Configurable pre‑class alert (e.g., 5 minutes before) via pop‑up and/or sound.
   - Native system notifications (Electron) that work even when the app is minimised.

4. **Desktop Integration**
   - **System tray** – minimise to tray with a right‑click context menu (Show/Hide/Quit).
   - **Floating window** – switch to a compact, always‑on‑top overlay with adjustable opacity.
   - **Auto‑start** – optional launch on system boot.

5. **Basic Schedule Management**
   - Add, edit, and delete individual courses.
   - All changes persist locally (electron‑store or localStorage) and survive app restarts.

---

### P1 – Important Enhancements

6. **Temporary Events & Rescheduling**
   - Insert one‑time events (lectures, meetings) on any date/time slot.
   - Move an existing course to another time slot; mark the original slot as “Rescheduled”.
   - Automatic conflict detection and warning on overlapping entries.

7. **Theme & Colour Customisation**
   - Provide 3–5 preset colour schemes (e.g., Morandi, Cyberpunk, Eye‑Care Green).
   - Allow users to pick a custom primary colour and background.
   - Optionally follow the system dark/light mode preference.

8. **Rich Course Information**
   - Attach extra fields: instructor, classroom, courseware link, notes.
   - Show these details as a tooltip or in a detail panel when hovering/clicking a course.

9. **Collapse / Minimise Modes**
   - Title‑bar buttons: “Minimise to tray” and “Collapse to title‑bar only”.
   - In collapsed mode, display only the app title and the countdown to the next class.

---

### P2 – Advanced Extensions (Optional Differentiators)

10. **Learning Statistics Dashboard**
    - Count total class hours per week/month.
    - Visualise subject‑wise time distribution using pie/bar charts.
    - Manual attendance tracking per course.

11. **Import / Export**
    - Export schedule as JSON or Excel for backup.
    - Restore from a backup file.
    - Generate a shareable image of the weekly schedule.

12. **Multiple Semesters / Multiple Schedules**
    - Create and manage several schedules (e.g., different semesters).
    - Switch between them with a single click.

13. **Holiday & Adjustment Day Handling**
    - Import national public holiday data to automatically mark no‑class days.
    - Allow manual addition of custom holidays or adjustment days.

14. **Assignment / Exam Countdowns**
    - Add deadlines and exam dates for courses.
    - Display them in a separate countdown list with independent reminders.

15. **Keyboard Shortcuts**
    - Global shortcut (e.g., `Ctrl+Shift+S`) to show/hide the main window.
    - In‑app shortcuts for view switching and quick search.

---

## Project Vision
To free students from the daily question “What’s my next class?” and turn the timetable into an intelligent, proactive assistant for academic life.

---

*Last updated: 2026‑07‑25*