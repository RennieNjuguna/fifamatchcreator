# FIFA Match Creator — Zero-Error cPanel Shared Hosting Deployment Guide

**Target Domain:** `https://fifa.zaharaflowers.com`  
**Platform:** cPanel Shared Hosting (LiteSpeed Web Server + Phusion Passenger)  
**Database:** SQLite 3 (Isolated outside Git for Zero Data Loss)  
**Dataset:** EA Sports FC 27 (838 teams across clubs and national sides)

---

## 1. Architecture Design & Safety Principles

To ensure high security, seamless Git updates, and zero database loss on shared hosting, always enforce this directory layout under `/home/zaharaf1/`:

- **Keep Code Private:** Clone the repository outside `public_html` at `/home/zaharaf1/fifamatchcreator/`. Python source files, `.env` secrets, and `manage.py` must never live in a publicly browsable folder.
- **Isolate Database:** Store the SQLite database in `/home/zaharaf1/fifamatchcreator_db/db.sqlite3`. Pulling updates via Git will never overwrite or reset user match history or exclusion lists.
- **Symlink Assets:** The subdomain document root (`/home/zaharaf1/fifa.zaharaflowers.com/`) must contain only `.htaccess` and a `static` symlink pointing to `/home/zaharaf1/fifamatchcreator/staticfiles`.

---

## 2. Zero-Error Deployment Checklist

### Phase A: Local Code Adjustments (Already Configured)

The repository is already configured for cPanel deployment:

1. **`config/settings.py`** loads `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `DATABASE_PATH` via `python-decouple`, sets `STATIC_ROOT = BASE_DIR / 'staticfiles'`, and configures `SECURE_PROXY_SSL_HEADER` for HTTPS behind LiteSpeed.
2. **`passenger_wsgi.py`** and **`deploy_helper.py`** sit at the repository root alongside `manage.py`.
3. **`.gitignore`** ignores `db.sqlite3`, `.env`, `node_modules/`, and `staticfiles/` while keeping compiled `static/css/styles.css`, `static/img/logo.svg`, `static/img/stadium-bg.jpg`, `static/js/*.js`, and `generator/fixtures/teams_fc27.json` tracked in Git.
4. **`requirements.txt`** pins `Django==3.2.18`, `python-decouple==3.8`, `pytz==2025.2`, `asgiref==3.7.2`, and `sqlparse==0.4.4`.

Push your repository to GitHub before starting Phase B:

```bash
git init
git add .
git commit -m "Prepare EA FC 27 FIFA Match Creator for cPanel deployment"
git branch -M main
git remote add origin https://github.com/RennieNjuguna/fifamatchcreator.git
git push -u origin main
```

---

### Phase B: cPanel Subdomain & SSL Settings

1. **Create Subdomain:** In cPanel → **Domains**, create `fifa.zaharaflowers.com` with Document Root `/home/zaharaf1/fifa.zaharaflowers.com` (uncheck "Share document root").
2. **Install SSL:** Go to cPanel → **SSL/TLS Status** and run **AutoSSL** (Let's Encrypt) on `fifa.zaharaflowers.com` so HTTPS and secure cookies work cleanly.

---

### Phase C: Directory Structure & Database Isolation

1. Open cPanel → **File Manager** and navigate to `/home/zaharaf1/`.
2. Create the isolated database folder: `/home/zaharaf1/fifamatchcreator_db/` (permissions `755`).
3. *(Optional if keeping local match history)* Upload your local `db.sqlite3` into `/home/zaharaf1/fifamatchcreator_db/db.sqlite3` (permissions `644`). Otherwise, `deploy_helper.py` in Phase H will automatically create, migrate, and seed all 838 FC 27 teams into `/home/zaharaf1/fifamatchcreator_db/db.sqlite3`.

---

### Phase D: Git Cloning (Private Repository)

cPanel Git tools block URLs containing interactive logins. If your repository is private, use a classic GitHub Personal Access Token (PAT):

1. Create a **GitHub Personal Access Token (classic)** with `repo` scope.
2. Under cPanel → **Git Version Control** → click **Create**.
3. Set **Clone URL** (if private, use a classic PAT with no username prefix before the token; if public, omit the token):
   ```text
   https://ghp_YOUR_PERSONAL_ACCESS_TOKEN@github.com/RennieNjuguna/fifamatchcreator.git
   ```
   *(If public, use `https://github.com/RennieNjuguna/fifamatchcreator.git`.)*
4. Set **Repository Path** to `/home/zaharaf1/fifamatchcreator` and click **Create**.
5. **CRITICAL LITESPEED STEP:** In File Manager, right-click `/home/zaharaf1/fifamatchcreator` → **Change Permissions** → set to **`755`**. If left at `700`, LiteSpeed cannot read files and disables the Python app.

---

### Phase E: Initialize the Python Application

1. Go to cPanel → **Setup Python App** and click **Create Application**.
2. Configure the exact parameters:
   - **Python Version:** `3.10.x` (compatible with `Django 3.2.18`)
   - **Application Root:** `fifamatchcreator` *(points directly to the folder containing `manage.py`)*
   - **Application URL:** `fifa.zaharaflowers.com`
   - **Application Startup File:** `passenger_wsgi.py`
   - **Application Entry Point:** `application`
3. Click **Create**, then note the exact virtualenv Python path shown at the top of the page (typically `/home/zaharaf1/virtualenv/fifamatchcreator/3.10/bin/python`).

---

### Phase F: Environment Variables & Pip Dependencies

1. In File Manager, open `/home/zaharaf1/fifamatchcreator/` and create a file named **`.env`** containing:

```env
SECRET_KEY=replace-with-a-long-random-50-char-secret-key
DEBUG=False
ALLOWED_HOSTS=fifa.zaharaflowers.com,www.fifa.zaharaflowers.com
CSRF_TRUSTED_ORIGINS=https://fifa.zaharaflowers.com
DATABASE_PATH=/home/zaharaf1/fifamatchcreator_db/db.sqlite3
CPANEL_SUBDOMAIN_ROOT=/home/zaharaf1/fifa.zaharaflowers.com
```

2. In cPanel → **Setup Python App** (editing your `fifamatchcreator` app):
   - Under **Configuration files**, type `requirements.txt` and click **Add**.
   - Click **Run Pip Install** and wait for `Django`, `python-decouple`, and `pytz` to finish installing.

---

### Phase G: Configure LiteSpeed Rewrite Rules

LiteSpeed ignores Passenger directives unless forced via `.htaccess` rewrites:

1. In File Manager, open `/home/zaharaf1/fifa.zaharaflowers.com/.htaccess` (enable **Show Hidden Files** in Settings if invisible).
2. Replace its contents with:

```apache
PassengerEnabled On
PassengerAppRoot "/home/zaharaf1/fifamatchcreator"
PassengerBaseURI "/"
PassengerPython "/home/zaharaf1/virtualenv/fifamatchcreator/3.10/bin/python"

RewriteEngine On
RewriteCond %{REQUEST_URI} !^/static/
RewriteCond %{REQUEST_FILENAME} !-f
RewriteRule ^(.*)$ passenger_wsgi.py [QSA,L]
```

*(Confirm `PassengerPython` matches the exact virtualenv path shown in Setup Python App.)*

---

### Phase H: Migrate, Seed FC 27 Teams, Collect Static & Symlink

1. In File Manager, open `/home/zaharaf1/fifamatchcreator/passenger_wsgi.py` and **temporarily** replace its contents with:

```python
from deploy_helper import application
```

2. Click **Restart** on the app in cPanel → **Setup Python App**.
3. Open `https://fifa.zaharaflowers.com` in your browser. Wait for the terminal-style page showing green `✔` checks for:
   - `1. Running Migrations` (`migrate --noinput`)
   - `2. Seeding / Refreshing EA FC 27 Teams` (`seed_teams --refresh` → 838 teams)
   - `3. Collecting Static Files` (`collectstatic --noinput`)
   - `4. Checking Subdomain Static Symlink` (`/home/zaharaf1/fifa.zaharaflowers.com/static` → `/home/zaharaf1/fifamatchcreator/staticfiles`)
4. **Immediately restore** `/home/zaharaf1/fifamatchcreator/passenger_wsgi.py` back to the production WSGI loader:

```python
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
```

5. Click **Restart** in cPanel → **Setup Python App**. Visit **`https://fifa.zaharaflowers.com`** — your EA Sports FC 27 Match Creator is now live!

---

## 3. Deploying Future Updates Safely

1. Push local changes to GitHub (`git push origin main`).
2. In cPanel → **Git Version Control** → **Manage** on `fifamatchcreator` → **Pull or Deploy** → click **Update from Remote**.
3. If static files, migrations, or `teams_fc27.json` changed, run the `deploy_helper` toggle in Phase H; otherwise simply click **Restart** in **Setup Python App**. Your SQLite database in `/home/zaharaf1/fifamatchcreator_db/db.sqlite3` stays untouched.
