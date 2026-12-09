# Bug Tracker

A simple web app for reporting, tracking and managing software and hardware bugs. Team members can report issues with attachments, assign them to people, update their status, discuss them in comments and export everything to CSV.

![All Bugs page](all-bugs.png)

## Table of Contents

- [Introduction](#introduction)
- [Features](#features)
- [System Architecture](#system-architecture)
- [Installation and Setup](#installation-and-setup)
- [Usage](#usage)
- [Technologies Used](#technologies-used)
- [Acknowledgments](#acknowledgments)
- [Demo](#demo)

## Introduction

Bug Tracker is a lightweight issue tracking website built with Flask and Jinja templates. It gives a team one place to log bugs, see how many are open, in progress or closed, and find any bug quickly with search and filters.

## Features

- **Dashboard:** Total, open, in progress and closed bug counts, a category distribution chart and a list of recent bugs.
- **Report a bug:** Submit a title, description, category and severity, with an optional screenshot or log file attachment.
- **All Bugs list:** A table of every bug with ID, title, category, severity, status, assignee and date reported.
- **Search and filter:** Search by title or description, and filter by category, severity, status and assignee.
- **Bug details:** A full view of a single bug with its description and attachment.
- **Assignment:** Assign a bug to a team member.
- **Status updates:** Move a bug between Open, In Progress and Closed.
- **Comments:** Team members can comment on a bug and delete comments.
- **Delete bugs:** Remove a bug, with a confirmation prompt.
- **CSV export:** Download all bugs as a CSV file from the dashboard.
- **Color-coded badges:** Severity and status are shown as colored badges so important bugs stand out.

## System Architecture

The app follows the usual Flask pattern: Python routes handle requests and data, and Jinja templates render the pages. All pages extend a shared `base.html` layout with the navigation bar.

**Templates**

| File | Purpose |
|---|---|
| `base.html` | Shared layout and navigation (Dashboard, Report Bug, All Bugs) |
| `dashboard.html` | Stats, category chart, recent bugs and CSV export button |
| `report_bug.html` | Form for submitting a new bug |
| `all_bug.html` | Searchable, filterable table of all bugs |
| `bug_detail.html` | Single bug view with assignment, status, delete and comments |

**Routes**

| Route | Method | Action |
|---|---|---|
| `/` | GET | Dashboard |
| `/report` | GET, POST | Show and submit the bug report form |
| `/bugs` | GET | List bugs with search and filters |
| `/bug/<id>` | GET | View one bug |
| `/bug/<id>/assign` | POST | Assign the bug to a user |
| `/bug/<id>/status` | POST | Update the bug status |
| `/bug/<id>/delete` | POST | Delete the bug |
| `/bug/<id>/comment` | POST | Add a comment |
| `/comment/<id>/delete` | POST | Delete a comment |
| `/export/csv` | GET | Download all bugs as CSV |

**Project structure**

```
bug-tracker/
├── app.py
├── requirements.txt
├── templates/
│   ├── base.html
│   ├── dashboard.html
│   ├── report_bug.html
│   ├── all_bug.html
│   └── bug_detail.html
└── static/
    └── style.css
```

## Installation and Setup

### Prerequisites

- Python 3.10 or newer
- Git

### Build and run

1. Clone the repository:

```bash
git clone https://github.com/<your-username>/<your-repo-name>.git
cd <your-repo-name>
```

2. Create and activate a virtual environment:

```bash
python -m venv venv
venv\Scripts\activate        # Windows
source venv/bin/activate     # macOS / Linux
```

3. Install the dependencies:

```bash
pip install -r requirements.txt
```

4. Start the app:

```bash
python app.py
```

5. Open `http://localhost:5000` in your browser.

## Usage

1. Open the **Dashboard** to see the current bug counts and recent bugs.
2. Click **Report Bug**, fill in the form and optionally attach a screenshot or log file.
3. Open **All Bugs** to browse everything, or use **Search & Filter** to narrow the list.
4. Click **View** on a bug to open it.
5. On the bug page you can assign it to a team member, change its status, add comments or delete it.
6. Click **Export to CSV** on the dashboard to download all bugs.

### Severity levels

| Severity | Meaning |
|---|---|
| Critical | System is down or data is at risk |
| High | Major feature broken, no easy workaround |
| Medium | Feature partly broken, workaround exists |
| Low | Minor or cosmetic issue |

## Technologies Used

- **Language:** Python 3
- **Web framework:** Flask
- **Templating:** Jinja2
- **Frontend:** HTML and CSS
- **Version control:** Git and GitHub

## Acknowledgments

Developed by <your name / team>.

## Demo

All Bugs

![All Bugs page](screenshots/all-bugs.png)

Dashboard

![Dashboard](screenshots/dashboard.png)

Report a Bug

![Report a Bug](screenshots/report-bug.png)
