# Employee Leave Management System

This is a basic employee leave management system (auth + leave requests + HR approvals + leave balances + approved-leave calendar).

It uses:
- Django for the backend (HTML + JSON API + session-based authentication)
- MySQL (optional via environment variables)
- Plain HTML/CSS/JavaScript for the UI (uses `fetch` + async/await)

## Setup (SQLite for quick start)

1. Activate your virtual environment:
   - `.\leave_env\Scripts\Activate.ps1`
2. Run migrations:
   - `python manage.py migrate`
3. Seed demo data (leave types + users + balances):
   - `python manage.py seed_demo_data`
4. Start the server:
   - `python manage.py runserver`

Open: `http://127.0.0.1:8000/login/`
After login:
- Client Portal (employees): `/client-dashboard/`
- Admin Portal (HR): `/admin-dashboard/`

## Demo login

After seeding, you get:
- HR Admin: `admin1` / `Password123!`
- Employees: `emp1`, `emp2`, ... / `Password123!`

## Using MySQL

Set these environment variables before running migrations/server:
- `MYSQL_DB_NAME`
- `MYSQL_USER`
- `MYSQL_PASSWORD`
- `MYSQL_HOST` (default: `127.0.0.1`)
- `MYSQL_PORT` (default: `3306`)

Example (PowerShell):
- `$env:MYSQL_DB_NAME="leave_db"`
- `$env:MYSQL_USER="root"`
- `$env:MYSQL_PASSWORD="your_password"`

Then:
- `python manage.py makemigrations accounts leaves`
- `python manage.py migrate`
- `python manage.py seed_demo_data --reset-balances`

## Features implemented

1. Authentication with custom roles: `employee` and `admin`
2. Client Portal for employees to submit leave requests
3. Admin Portal for HR to approve/reject with comments
4. Leave balances update on approval (includes monthly accrual)
5. Calendar view showing approved leave ranges (client: my leave, admin: all)

