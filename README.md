# Vitrigo

A small, server-rendered social network built with Django and SQLite. It includes account registration and login, editable profiles, searchable user discovery, text and image posts that can be edited or deleted, emoji insertion, a paginated personalized feed, follows, likes, and comments. The 30/60/90-day analytics dashboard reports views, likes, comments, and unique non-follower reach, both overall and per post. Browser authentication uses short-lived JWT access cookies with rotating refresh cookies; Djoser exposes JWT and user-management API endpoints under `/auth/`. Users receive follow notifications with follow-back actions and can start private direct-message conversations with users who follow them back.

## Run locally

Requires Python 3.9 or newer.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000/. Create an account to use the feed. To manage the database through Django admin, create an administrator with `python manage.py createsuperuser` and visit `/admin/`.

JWT API endpoints are available through Djoser under `/auth/`. Obtain access/refresh tokens with `POST /auth/jwt/create/`, refresh with `POST /auth/jwt/refresh/`, verify with `POST /auth/jwt/verify/`, and send API access tokens as `Authorization: Bearer <access>`. The browser login form uses the same JWT flow with HttpOnly cookies.

## Tests

```powershell
python manage.py test
```

## Stack and security

- Django templates, responsive CSS, and small vanilla JavaScript enhancements for scroll reveals, emoji insertion, and unread badge polling; no separate frontend build step.
- Django password hashing, CSRF middleware, HttpOnly JWT cookies for browser authentication, and Djoser/SimpleJWT bearer-token API authentication.
- SQLite for a simple local setup; normalized relational models with uniqueness constraints and indexes.
- Post images are limited to JPEG, PNG, or WebP and 5 MB. User-submitted post and comment text is rendered with Django template autoescaping.
- Follow notifications are persisted and marked read when opened. Direct-message threads and sending are available only while both participants follow each other.
- Unread message and follow badges refresh every 30 seconds while the page is visible.
- Feed/profile posts and discovered users are paginated.

## Production configuration

Set these environment variables in the deployment platform (never commit real secrets):

```text
DJANGO_DEBUG=0
DJANGO_SECRET_KEY=<a long, randomly generated secret>
DJANGO_ALLOWED_HOSTS=your-domain.example
DJANGO_MEDIA_ROOT=<persistent writable upload directory>
```

In PowerShell, generate a key with `python -c "import secrets; print(secrets.token_urlsafe(50))"`. Collect static files with `python manage.py collectstatic --noinput`. WhiteNoise serves compressed static assets; configure the host or object storage to serve uploaded media from `DJANGO_MEDIA_ROOT`. If the app is behind a trusted TLS-terminating proxy, set `DJANGO_TRUST_X_FORWARDED_PROTO=1` only when that proxy overwrites the forwarded-protocol header. HTTPS redirects, secure session/CSRF cookies, and HSTS are enabled when `DJANGO_DEBUG=0`. HSTS subdomain and preload options are intentionally off by default; enable `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=1` or `DJANGO_SECURE_HSTS_PRELOAD=1` only after confirming every affected hostname is HTTPS-only.

SQLite is convenient for local/demo use. For multiple production instances, use a managed database and shared persistent media storage.
