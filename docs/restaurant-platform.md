# Customer app and restaurant platform

Table reservations, advance dine-in orders and takeaway, paid online, on the same
FastAPI backend and database as the rest of OpsMind.

## Architecture

| Part | Location |
|---|---|
| Customer app (Expo, React Native, TypeScript) | `mobile/` |
| Customer, staff and payment APIs | `app/api/` (`customer_*`, `desk`, `manage`, `payments`, `restaurant_analytics`) |
| Booking rules | `app/services/dining/` |
| Tables | `app/models/dining.py`, `app/models/commerce.py`, migration `0006_restaurant_platform` |
| Staff pages | `/online-orders`, `/bookings`, `/restaurant-setup`, `/operations-analytics` |

- **Identity.** App customers are platform-wide accounts with their own token type
  (`type=customer`) and rotating refresh tokens. Staff tokens and customer tokens
  are rejected by each other's endpoints.
- **Orders and the sales ledger.** App orders live in `app_orders`. A sale is
  written only when an order is fulfilled, so existing analytics and ML never count
  unpaid or cancelled orders.
- **Money.** The server prices every order. The app never reports payment success;
  a signature-verified webhook or a server-side provider query does.
- **Concurrency.** Booking, capacity and code checks run under a per-restaurant lock
  (in-process lock plus a row update).
- **Background work.** A sweeper expires unpaid holds, processes refunds, marks
  no-shows and sends reminders and push messages.
- **Forecasting.** No new ML model. Operations analytics shows a plain baseline only
  once 28 days of data exist.

## Setup (development)

Backend, from the repository root:

```bash
pip install -r requirements.txt
alembic upgrade head
ENVIRONMENT=development PAYMENT_PROVIDER=sandbox uvicorn app.main:app --port 8000
```

Without `SMTP_HOST`, development mode writes verification codes to the server log.

Staff web: `cd frontend && npm install && npm run dev`.

Customer app:

```bash
cd mobile
npm install
cp .env.example .env      # set EXPO_PUBLIC_API_URL
npx expo start
```

`10.0.2.2` reaches your computer from the Android emulator. A physical phone needs
your computer's LAN address, and `PUBLIC_API_URL` must use the same address so the
checkout page opens. For the web preview add `http://localhost:8081` to `CORS_ORIGINS`.

### Make a restaurant bookable

As owner or manager, open **Restaurant setup**: set opening hours, add tables, fill
in the listing and publish it. Add descriptions, photos, options and preparation
times under **App menu**. Upload only photos you have the right to use.

## Deployment

1. Back up the database, then run `alembic upgrade head`. Migration 0006 only adds
   tables; its downgrade drops them and the data in them.
2. Set the variables below. `docker-compose.yml` passes them through and stores
   uploads in the `uploads_data` volume.
3. Razorpay: add a webhook to `<PUBLIC_API_URL>/api/v1/payments/webhook/razorpay`
   with the same secret as `RAZORPAY_WEBHOOK_SECRET`.
4. App builds: `npx eas build -p android` / `-p ios` (needs an Expo account; iOS
   also needs an Apple developer account). Set `EXPO_PUBLIC_API_URL` to the HTTPS
   API for the build.
5. Push: add the EAS project id to `mobile/app.json` (`extra.eas.projectId`),
   configure FCM/APNs credentials in EAS, set `PUSH_ENABLED=true`.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `PUBLIC_API_URL` | `http://localhost:8000` | Origin used for checkout links |
| `PAYMENT_PROVIDER` | `sandbox` (`none` in compose) | `sandbox`, `razorpay` or `none`; sandbox is refused in production |
| `PAYMENT_CURRENCY` | `INR` | Currency |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | unset | Required for Razorpay (secret) |
| `OTP_ENCRYPTION_KEY` | `SECRET_KEY` | Encrypts pickup codes (secret) |
| `MEDIA_DIR` | `uploads` | Uploaded images |
| `PUSH_ENABLED` | `false` | Expo push delivery |
| `RUN_DINING_SWEEPER`, `DINING_SWEEP_SECONDS` | `true`, `30` | Background sweeper |
| `EXPO_PUBLIC_WEB_URL` (mobile) | `http://localhost:3000` | Web app origin for the privacy policy link |
| `EXPO_PUBLIC_API_URL` (mobile) | emulator/localhost | API base, ending `/api/v1`; public, never put a secret in it |

## API

All paths are under `/api/v1`. Request and response schemas are in the OpenAPI page
(`/docs`) of a running development server.

**Customer accounts** `/app/auth`: `POST register, verify, resend, login, refresh,
logout, forgot, reset`; `GET|PATCH|DELETE me`; `POST delete-request, delete-confirm`;
`POST|DELETE devices`.

**Account deletion.** In the app (Profile, with password) or on the public web page
`/delete-account` (emailed code). It is refused while an order or booking is active.
It erases name, email, phone, preferences, notes, reviews, notifications and device
tokens, including each restaurant's profile of that email; order, payment and sales
records stay without the name. Database backups are not rewritten.

**Before a store release:** fill in the placeholders in
`frontend/app/privacy/page.tsx`, have the text reviewed, remove the draft notice,
and give Google Play the public `/privacy` and `/delete-account` URLs.

**Customer** `/app`:

| Method and path | Purpose |
|---|---|
| `GET restaurants?q&cuisine&city&method` | Published restaurants |
| `GET restaurants/{id}`, `/menu` | Detail and menu |
| `GET restaurants/{id}/availability?day&guests` | Table slots |
| `GET restaurants/{id}/pickup-times?day&prep_minutes` | Pickup times |
| `POST restaurants/{id}/quote`, `/bookings` | Price, then book (needs `idempotency_key`) |
| `GET orders`, `orders/{id}`, `reservations`, `reservations/{id}` | Own records |
| `POST orders/{id}/cancel`, `reservations/{id}/cancel` | Cancel with refund per policy |
| `GET orders/{id}/pickup-code` | Owning customer only, never cached |
| `GET payments/{id}` | Status, reconciled with the provider |
| `POST orders/{id}/rating` | Review a completed order |
| `GET notifications`, `POST notifications/read` | In-app notifications |

**Staff** `/desk`: `GET orders, reservations, floor, activity`;
`POST orders/{id}/action|delay|verify-pickup|recover-pickup` (recover is owner only),
`reservations/{id}/action`, `walk-ins`.

**Managers** `/manage`: `profile`, `hours`, `special-days`, `tables`, `blocks`,
`menu-items/{id}`, `images`.

**Other**: `GET /restaurant-analytics?start&end`; `POST /payments/webhook/{provider}`.

## Pickup codes

Six random digits, created when a takeaway order is marked ready, stored encrypted
with a separate MAC, single use and time limited. Only the owning customer can read
it. Two wrong entries replace the code and notify the customer; staff are never shown
it. Attempts are rate limited and audited. No ordinary staff action completes a
takeaway without it; owner recovery needs a reason and is audited.

## Verification report (22 December 2026)

| Check | Result |
|---|---|
| Backend suite | 357 passed, 1 failed, 2 skipped. The failure, `test_auth_cookie.py::test_refresh_reads_cookie_and_rotates`, also occurred before this work |
| New tests | 24 (bookings 14, pickup 10), included above, all pass |
| Migration | SQLite upgrade, downgrade to 0005, upgrade: succeeded |
| Web | `tsc`, ESLint on new files and `next build` succeeded |
| Mobile | `tsc` passed; Android and iOS JavaScript bundles exported; `expo-doctor` 20/20 |
| Walkthrough | Expo web + staff web against a scratch database: sign in, order, sandbox payment, wrong code rejected, right code completed the order and wrote the sale |

Security properties covered by the automated tests are in
`tests/test_restaurant_bookings.py` and `tests/test_restaurant_pickup.py`. This was
not an independent security audit or a load test.

## Screenshots

Taken from the Expo **web** build with demo data, not from a phone.

| | | |
|---|---|---|
| ![Restaurants](screenshots/app-01-restaurants.png) | ![Sign in](screenshots/app-02-sign-in.png) | ![Menu](screenshots/app-03-restaurant-menu.png) |
| ![Checkout](screenshots/app-04-checkout.png) | ![Payment summary](screenshots/app-05-payment-summary.png) | ![Book a table](screenshots/app-06-book-table.png) |
| ![Orders](screenshots/app-07-orders.png) | ![Pickup code](screenshots/app-08-pickup-code.png) | ![Tracking](screenshots/app-09-order-tracking.png) |
| ![Bookings](screenshots/app-10-bookings.png) | ![Reservation](screenshots/app-11-reservation.png) | ![Notifications](screenshots/app-12-notifications.png) |
| ![Profile](screenshots/app-13-profile.png) | | |

Staff web: [online orders](screenshots/web-01-online-orders.png),
[bookings](screenshots/web-02-bookings.png),
[restaurant setup](screenshots/web-03-restaurant-setup.png),
[operations analytics](screenshots/web-04-operations-analytics.png),
[verify pickup](screenshots/web-05-verify-pickup.png).

## Limitations and unmet dependencies

- Razorpay has not been run against the real service (no keys).
- Not tested on an Android or iOS device or emulator. iOS builds cannot be made on Windows.
- Push needs an Expo project, a device build and `PUSH_ENABLED`; it has not been delivered end to end.
- PostgreSQL migration and concurrency are untested.
- No SMS or phone verification; verification is by email.
- Tracking uses polling, not websockets.
- Large parties cannot combine tables. No discounts or coupons.
- The reservation fee is a separate charge, not credited against food.
- A refund after completion is not reflected in the sales ledger.
- Images are stored on local disk; use one API host or shared storage.
- The older walk-in order flow (`/api/v1/orders`) is separate and unchanged: it prints
  its four-digit code on the staff slip and allows a manager override. It does not
  meet the app-order code rules above.
- `npm install` in `mobile/` reports dependency advisories that have not been triaged.
