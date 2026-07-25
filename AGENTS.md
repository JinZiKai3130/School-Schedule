# AGENTS.md

## Project Overview
A desktop application for Shanghai Jiao Tong University (SJTU) students. A small always-on-top window that stays on the desktop. Import your semester class schedule as a PDF, automatically parse it, display the daily schedule, and send system notifications before each class starts.

## Core Features
1. **PDF Import & Parsing**  
   - Drag-and-drop or click to import a PDF schedule.  
   - Automatically parse the standard SJTU schedule PDF structure (course name, instructor, classroom, weeks, periods, day of week, etc.).  
   - Store parsed data locally; no need to re-import on next launch.

2. **Schedule Display**  
   - Window stays on top, is draggable, semi-transparent, compact design.  
   - Shows "Today's classes" by default; navigate between days with arrows.  
   - Each class shows course name, time (e.g., "Period 1-2, 08:00-09:40"), and location.  
   - Different colors indicate class status: upcoming, in progress, finished.

3. **Class Reminders**  
   - Background timer checks current time against the schedule.  
   - When the time until the next class ≤ user-defined advance (default 10 min), show a system notification.  
   - Notification text: "[Course Name] starts in [X] minutes at [Location]".  
   - Support multiple reminder points (e.g., 10 min, 5 min).

4. **Settings**  
   - Reminder advance time (minutes).  
   - Launch at system startup.  
   - Window opacity, always-on-top toggle.

## Additional Features (P1 – Important Enhancements)

5. **Temporary Events & Schedule Changes**  
   - Insert one-time events (lectures, meetings, etc.) on any date/time slot.  
   - Move an existing course to a different time slot, marking the original slot as "Rescheduled".  
   - Automatic time conflict detection and alert when inserting or moving events.

6. **Themes & Color Customization**  
   - Provide 3–5 preset color schemes (e.g., Morandi, Cyberpunk, Eye-care Green).  
   - Allow users to customize primary color and background color.  
   - Optional follow-system dark/light mode.

7. **Rich Course Information**  
   - Additional fields: instructor, classroom, course material link, notes.  
   - Display these details on hover or click via tooltip or detail panel.

8. **Collapse / Minimize Mode**  
   - Title bar buttons: "Minimize to system tray" and "Collapse to title bar only".  
   - In collapsed mode, show only the app title and a live countdown to the next class.

## Advanced Features (P2 – Optional Differentiators)

9. **Learning Statistics Dashboard**  
   - Weekly/monthly total class hours statistics.  
   - Pie/bar charts visualizing class hour distribution by subject.  
   - Per-course manual attendance tracking.

10. **Import / Export**  
    - Export schedule as JSON or Excel backup file.  
    - Restore schedule from backup.  
    - Generate a shareable weekly schedule image.

11. **Multi-Semester / Multi-Schedule Management**  
    - Create and manage multiple schedules (e.g., different semesters).  
    - One-click switch between active schedules.

12. **Holiday & Make-up Day Handling**  
    - Import official holiday data to automatically mark non-class days.  
    - Support manually added custom holidays or make-up school days.

13. **Assignment / Exam Countdown**  
    - Add assignment deadlines and exam dates for courses.  
    - Display in a separate countdown list with dedicated reminders.

14. **Keyboard Shortcuts**  
    - Global shortcut (e.g., `Ctrl+Shift+S`) to show/hide the main window.  
    - In-app shortcuts for view switching and quick search.

## Tech Stack
- **Desktop Framework**: Electron + HTML/CSS/JavaScript  
- **Frontend UI**: Vanilla JS + simple CSS (or lightweight framework like Preact for smaller bundle)  
- **PDF Parsing**: pdf.js (extract text in renderer process, then structural matching)  
- **Local Storage**: electron-store or plain JSON file  
- **Notifications**: Electron's Notification API  
- **Packaging**: electron-builder  
- **Charts (for stats)**: Chart.js or lightweight alternative (optional)
- **Export**: xlsx library for Excel export, html2canvas for image export (optional)

## Project Structure
    schedule-reminder/
    ├── package.json
    ├── main.js                # Electron main process
    ├── preload.js             # Preload script (expose safe APIs)
    ├── renderer/
    │   ├── index.html         # Main window
    │   ├── style.css          # Styles
    │   ├── renderer.js        # Renderer logic (import, parse, display, reminder trigger)
    │   └── pdf.worker.js      # pdf.js worker (local for offline use)
    ├── assets/
    │   └── icon.png
    └── README.md

## Key Implementation Details

### 1. Window Behavior
- Use `alwaysOnTop: true` to keep window on top.  
- Set `frame: false` and create a custom title bar for a compact UI.  
- Default size: ~320px wide, adaptive height (~400–500px), resizable.  
- Draggable via custom title bar with `-webkit-app-region: drag`.  
- Save and restore window position/size on close/launch.

### 2. PDF Parsing Logic
SJTU schedule PDFs are typically tables with columns:  
`Course Code` `Course Name` `Credits` `Instructor` `Time` `Location` `Remarks`.  
Time format example: "1-16 weeks Mon[1-2] 08:00-09:40".

Parsing steps:
- Use pdf.js to extract text content per page.
- Split into individual course records (may span pages) using regex.
- From the `Time` field, extract:
  - Week range (e.g., 1–16)
  - Day of week (Mon–Sun → 1–7)
  - Period range (e.g., 1–2)
  - Explicit time if present (08:00-09:40); otherwise map period to standard SJTU times.
- Standard SJTU period times:
  - Period 1: 08:00-08:45
  - Period 2: 08:55-09:40
  - … (continue for all periods, typically 1–12)
- Store each course as:

    {
      "name": "Advanced Mathematics",
      "instructor": "Zhang San",
      "location": "Shangyuan 100",
      "weeks": [1,2,3,...,16],
      "dayOfWeek": 1,
      "startPeriod": 1,
      "endPeriod": 2,
      "startTime": "08:00",
      "endTime": "09:40"
    }

### 3. Today's Schedule & Reminder Checks
- Get current date; determine current teaching week and day of week.
- Filter courses that occur today, sort by start time.
- For each course, create a Date object from today's date + startTime.
- Set a timer (e.g., check every minute or schedule smarter):
  - If time until course start ≤ reminder advance AND not yet reminded today, trigger notification.
  - Mark as reminded to avoid repeats.
- Remove reminders after course end time.
- Also handle temporary events inserted by the user.

### 4. Notifications
- Use `new Notification(...)`, ensure main process supports it.
- Clicking the notification can focus the window and highlight the course.

### 5. UI Design
- Semi-transparent background (rgba) with backdrop-filter blur.
- Clean card design: each course a rounded card with a color strip on the left.
- Timeline view for today.
- Top bar shows date and day of week, with left/right arrows to browse other days.
- Settings icon (top right) toggles a settings panel.
- Import area: large drop zone when no data; hidden after import.
- Collapse mode: switch between full view and countdown-only bar.

### 6. Persistence & Settings
- Use `electron-store` to save:
  - `courses` array
  - `temporaryEvents` array
  - `reminderMinutes` (default 10)
  - `windowBounds`
  - `alwaysOnTop` setting
  - `theme` choice
  - `activeScheduleId` (for multi-schedule support)
- On first launch without data, guide user to import PDF.

### 7. Additional Feature Implementation Notes
- **Temporary events & rescheduling**: Store events in a separate array with fields: `id`, `title`, `date`, `startTime`, `endTime`, `location`, `isRescheduledFrom` (optional course id). On display, merge with regular courses, overriding original if rescheduled.
- **Themes**: Define a CSS variables palette; switch by changing a `data-theme` attribute on `<html>`. Persist user's choice.
- **Rich course info**: Expand the course data model with optional fields. Show detail popover on click.
- **Collapse mode**: Two window size states; in collapsed mode, render only a slim bar (height ~40px) with course countdown; clicking expands.
- **Statistics**: Aggregate course durations per week/month; use Chart.js for visual charts.
- **Import/Export**: Implement `exportToJSON`, `exportToExcel` (via xlsx library), `importFromJSON`. For image export, capture the weekly view with html2canvas.
- **Multi-schedule**: Store an array of schedule objects, each with its own courses and events. Add UI to switch.
- **Holidays**: Maintain a holidays array (date + label). Mark days as holiday when filtering classes.
- **Assignments/Exams**: Add a separate data store for deadlines with course association; show countdown widget.
- **Keyboard shortcuts**: Register global shortcuts in main process with `globalShortcut.register`.

## Development Commands (for AI code generation)
1. Initialize project: `npm init -y`, install `electron`, `pdfjs-dist`, `electron-store`.  
2. Write main.js: create window, load renderer/index.html, set always-on-top, etc.  
3. Write preload.js: expose `readPDF` (dialog + parsing), `store` operations, `showNotification`.  
4. Renderer process: implement drag-and-drop import (HTML5 DnD + preload for file path) or use dialog.  
5. Integrate pdf.js for parsing; configure worker path correctly.  
6. Build UI layout and timer logic.  
7. Add theme support, collapse mode, and event handling.  
8. For P2 features, add optional libraries (chart.js, xlsx, html2canvas) and implement as time permits.  
9. Packaging: electron-builder to produce executable.

## Notes
- SJTU schedule PDFs may vary slightly by semester; parser should be tolerant (support "Monday", "Mon", "星期一", etc., ignore line breaks/spaces).
- Handle odd/even week courses (e.g., "1-16 odd weeks") by only including odd weeks in the weeks array.
- Cross-platform considerations: macOS notifications require proper app name; Windows needs Application User Model ID.
- On macOS, `alwaysOnTop` level should avoid covering fullscreen apps.
- No login or cloud sync; fully local application.
- For multi-schedule, consider storing data in separate files or indexed keys.
- When implementing statistics, ensure privacy: no data leaves the device.