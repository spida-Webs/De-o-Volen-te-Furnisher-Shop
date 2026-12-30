# De'o Volen'te backend

## Setup

1. Install Python 3.10+.
2. Run `python -m pip install -r requirements.txt`.
3. Copy `.env.example` to `.env`.
4. Set `SECRET_KEY`, `YOCO_SECRET_KEY`, `YOCO_WEBHOOK_SECRET`, `PUBLIC_URL`, SMTP credentials, shop email, and `ADMIN_EMAIL` / `ADMIN_PASSWORD`.
5. Run `python backend.py`.
6. Open `http://localhost:5000`.

The server creates `deovolente.db` automatically.

The first run with `ADMIN_EMAIL` and `ADMIN_PASSWORD` creates or promotes the administrator account. Open `/admin.html` for the operations console. Customer dashboards are at `/customer.html`.

## Yoco

Use Yoco test keys while testing. Set `YOCO_SECRET_KEY` to the Yoco secret key. Configure a Yoco webhook pointing to:

`https://your-domain/api/yoco/webhook`

Use the Yoco webhook signing secret for `YOCO_WEBHOOK_SECRET`. Configure the Yoco webhook event `payment.succeeded`.

The live Yoco secret and webhook secret must remain server-side. Never place them in `app.js`.

## SMTP

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` and `SHOP_EMAIL`. Gmail requires an app password. Other providers use their SMTP host and credentials.

## Production

Use a production WSGI server, HTTPS, a persistent database volume, backups, and a production Yoco key. `SESSION_COOKIE_SECURE=1` should be enabled behind HTTPS.
