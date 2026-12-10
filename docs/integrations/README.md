# Integrations: SMS, payment, suppliers, storage

TravelNet ships with **development defaults** for every external integration so the whole
platform runs end to end without contracts. Each default is labelled as such in the API, the
admin console (**Admin → یکپارچه‌سازی‌ها**) and the UI, and the API **refuses to start in
`APP_ENV=production`** while any of them is still active.

To go live you replace the defaults with real values in `.env` (or your secret manager). No
code change is needed for SMS, e-mail, payment, storage, tax settings and the credential key:
each has a configuration-driven adapter. Only live supplier inventory needs one adapter class
per supplier, because every supplier API is different (see below).

| Integration          | Default (development)                        | Real configuration                                                   | Code needed?                        |
| -------------------- | -------------------------------------------- | -------------------------------------------------------------------- | ----------------------------------- |
| SMS (OTP + messages) | `SMS_PROVIDER=console` (written to log)      | `SMS_PROVIDER=http` + `SMS_HTTP_*`                                   | No (generic HTTP adapter)           |
| E-mail               | `EMAIL_PROVIDER=console` (written to log)    | `EMAIL_PROVIDER=smtp` + `SMTP_*`, `EMAIL_FROM`                       | No                                  |
| Payment              | `PAYMENT_GATEWAY=sandbox` (simulated page)   | `PAYMENT_GATEWAY=http` + `PAYMENT_HTTP_*` from your PSP's API docs   | No (generic PSP adapter)            |
| Notifications        | In-app + SMS/e-mail through the dev adapters | `NOTIFY_*` switches, kinds and texts                                 | No                                  |
| VAT / e-invoices     | VAT 0, e-invoice hand-off off                | `VAT_RATE_BPS`, `EINVOICE_MODE=export`, `SELLER_*`                   | No (direct portal API: see 8)       |
| Supplier APIs        | `sandbox_demo` adapter, `[DEMO]` offers      | Adapter per supplier + credentials entered by the supplier in the UI | Yes: one adapter class per supplier |
| Credential vault     | Dev key built in                             | `CREDENTIALS_KEK` (`openssl rand -base64 32`)                        | No                                  |
| Document storage     | Local Docker volume                          | `STORAGE_BACKEND=s3` + `S3_*` (any S3-compatible service)            | No                                  |

Configured is not the same as verified. An adapter counts as working only after its test in
**Admin → یکپارچه‌سازی‌ها** succeeds with your real account (for payment: a real verify round
trip). Until then TravelNet does not claim the integration is operational.

After changing values, restart the API and check **Admin → یکپارچه‌سازی‌ها**: each card shows
whether it is a development default or production-ready, and has a test button.

## 1. SMS (OTP and notification messages)

`SMS_PROVIDER=http` uses `HttpSmsProvider`, a configuration-driven adapter that works with any
provider that accepts an HTTPS request with an API key. Fill these from your provider's API
documentation:

| Variable                 | Meaning                                                                                                                  |
| ------------------------ | ------------------------------------------------------------------------------------------------------------------------ |
| `SMS_HTTP_URL`           | Send endpoint (HTTPS)                                                                                                    |
| `SMS_HTTP_METHOD`        | `POST` (JSON body) or `GET` (query string)                                                                               |
| `SMS_HTTP_API_KEY`       | API key / token                                                                                                          |
| `SMS_HTTP_AUTH_HEADER`   | Header carrying the key, e.g. `Authorization`, `X-API-KEY`, `apikey`                                                     |
| `SMS_HTTP_AUTH_SCHEME`   | Prefix before the key, e.g. `Bearer`, `AccessKey`; empty sends the raw key                                               |
| `SMS_HTTP_SENDER`        | Your approved sender line number                                                                                         |
| `SMS_HTTP_OTP_TEMPLATE`  | Template name/id if your provider uses approved OTP templates                                                            |
| `SMS_HTTP_BODY_TEMPLATE` | JSON body/query; placeholders `{mobile}` (+98…), `{mobile_local}` (09…), `{code}`, `{sender}`, `{template}`, `{message}` |
| `SMS_OTP_MESSAGE`        | Message text; `{code}` is replaced (default `کد ورود تراول‌نت: {code}`)                                                  |

Two illustrative shapes (check your provider's docs for the exact field names):

```bash
# Plain message sending
SMS_HTTP_METHOD=POST
SMS_HTTP_BODY_TEMPLATE={"to": "{mobile_local}", "from": "{sender}", "text": "{message}"}

# Template/verification endpoint
SMS_HTTP_METHOD=GET
SMS_HTTP_BODY_TEMPLATE={"receptor": "{mobile_local}", "token": "{code}", "template": "{template}"}
```

Placeholders are substituted inside the parsed JSON values only, so user-controlled values
cannot change the request structure. A non-2xx response or a network error makes the OTP
request fail with `503 sms_unavailable` (the user is told to retry; nothing is silently lost).

Plain messages (notifications) use the same request unless your provider has a separate
endpoint for them: then set `SMS_HTTP_TEXT_URL` and `SMS_HTTP_TEXT_BODY_TEMPLATE` (`{message}`
holds the text).

Verify: `docker compose exec api python -m app.cli sms-test --mobile 09xxxxxxxxx`, or the
**آزمایش پیامک** button in the admin console.

## 2. Payment gateway

`PAYMENT_GATEWAY=sandbox` shows a hosted test page (`/api/v1/integrations/sandbox-payment/…`)
where a tester chooses _success / failure / cancel_. It never moves money and is disabled in
production.

`PAYMENT_GATEWAY=http` uses `HttpPaymentGateway`, a configuration-driven adapter for the usual
three-step flow of Shaparak-connected PSPs:

1. **Request**: TravelNet's server posts amount, order id and callback URL to
   `PAYMENT_HTTP_REQUEST_URL` (body `PAYMENT_HTTP_REQUEST_BODY`) and reads the token at
   `PAYMENT_HTTP_TOKEN_PATH`. `PAYMENT_HTTP_REQUEST_OK_PATH` / `_OK_VALUES` say which response
   code means success.
2. **Start**: the payer's browser goes to `PAYMENT_HTTP_START_URL` (`{token}` is replaced). For
   banks that need a form POST set `PAYMENT_HTTP_START_METHOD=POST` and
   `PAYMENT_HTTP_START_FIELDS`; TravelNet serves an auto-submitting page.
3. **Verify**: the PSP returns the payer to `/api/v1/payments/callback` (GET or form POST) with
   the token in one of `PAYMENT_HTTP_CALLBACK_PARAMS`. TravelNet then calls
   `PAYMENT_HTTP_VERIFY_URL` server-to-server. Optional `PAYMENT_HTTP_VERIFY_AMOUNT_PATH` adds
   an amount check; `PAYMENT_HTTP_TRACKING_PATH` reads the bank reference (RRN).

Placeholders: `{merchant_id}` `{terminal_id}` `{api_key}` `{amount}` `{order_ref}`
`{callback_url}` `{description}` `{token}`. A JSON value that is exactly one placeholder keeps
its type, so `"{amount}"` is sent as a number. `PAYMENT_HTTP_AMOUNT_UNIT=IRT` converts rials to
tomans. Bodies are JSON by default, or `PAYMENT_HTTP_BODY_FORMAT=form`. Values from the payer or
the PSP never change the request structure.

Illustrative shape only (copy the real URLs, field names and success codes from your PSP's
documentation; the names below are placeholders):

```bash
PAYMENT_GATEWAY=http
PAYMENT_HTTP_NAME=mypsp
PAYMENT_MERCHANT_ID=...from your PSP...
PAYMENT_HTTP_AMOUNT_UNIT=IRR
PAYMENT_HTTP_REQUEST_URL=https://psp.example/api/request
PAYMENT_HTTP_REQUEST_BODY={"merchant": "{merchant_id}", "amount": "{amount}", "order": "{order_ref}", "callback": "{callback_url}"}
PAYMENT_HTTP_REQUEST_OK_PATH=status
PAYMENT_HTTP_REQUEST_OK_VALUES=100
PAYMENT_HTTP_TOKEN_PATH=data.token
PAYMENT_HTTP_START_URL=https://psp.example/pay/{token}
PAYMENT_HTTP_CALLBACK_PARAMS=token
PAYMENT_HTTP_VERIFY_URL=https://psp.example/api/verify
PAYMENT_HTTP_VERIFY_BODY={"merchant": "{merchant_id}", "token": "{token}", "amount": "{amount}"}
PAYMENT_HTTP_VERIFY_OK_PATH=status
PAYMENT_HTTP_VERIFY_OK_VALUES=100,101
PAYMENT_HTTP_TRACKING_PATH=data.rrn
```

Then press **آزمایش درگاه** in the admin console. With a real PSP this is a real 1,000-toman
payment; the result page shows the verified status and bank reference. PSPs whose API is SOAP
or needs request signing cannot be configured this way and need a small adapter class
implementing `PaymentGateway` in `apps/api/app/integrations/payments/`.

Rules the finance core enforces regardless of adapter: a payment counts only after a
server-side verify with a matching amount; the PSP's status field in the callback is ignored;
success never confirms a reservation by itself; card data never touches TravelNet; the
production config refuses non-https PSP URLs.

Refunds: B2B refunds always go to the agency wallet. B2C refunds are queued and executed by
`process-refunds` (scheduler) through `PAYMENT_HTTP_REFUND_*`. Without a refund API, the refund
fails visibly and finance staff pay it by bank transfer and record it. Settlements from the PSP
to the bank are recorded by finance staff from the bank statement.

**What we need from you:** the PSP you contract with, the merchant ID / terminal / API key, and
their API documentation and test environment.

## 3. Supplier connections (flights, trains, buses, hotels)

Suppliers (hotels, airlines, rail, bus operators, tour operators, transfer companies, or an
agency acting as a supplier) can sell in two ways:

1. **Manual catalogue** (works today): products, capacity and prices entered in the supplier
   portal (`/supplier` in the agency panel), reviewed and published by TravelNet staff. Requires a
   verified supplier with an active contract.
2. **API connection**: the supplier stores its API credentials under **اتصال API**. Credentials
   are encrypted with AES-256-GCM (bound to the connection row), never returned by the API and
   never logged. A connection can be enabled only after a successful health check.

Each supplier API needs an adapter class (subclass `TravelProvider` in
`apps/api/app/integrations/travel/`, declare `required_credentials`, capabilities and services,
register with `@register`). Calls go through a shared circuit breaker; only idempotent
operations (search, availability, price check, status) are retried automatically.

The built-in `sandbox_demo` adapter produces deterministic offers titled `[DEMO]` and is
refused unless `ALLOW_SANDBOX_PROVIDERS=true` and the connection is marked sandbox.

**What we need from you:** for each supplier you sign with, the API documentation, test
credentials and any certification steps they require.

## 4. Credential encryption key

`CREDENTIALS_KEK` encrypts supplier API credentials. Generate with `openssl rand -base64 32`,
store it in your secret manager, and back it up separately from database backups: without it,
stored supplier credentials cannot be decrypted. The API refuses to start with a missing or
malformed key, and refuses the built-in development key in production.

## 5. Document storage

Uploaded agency/supplier documents (PDF, PNG, JPEG, max 10 MB; type detected from file content)
are stored privately and only downloadable through the API after a permission check.

- Development: `STORAGE_BACKEND=local` (Docker volume `uploads`).
- Production: `STORAGE_BACKEND=s3` with `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY`,
  `S3_SECRET_KEY`, `S3_REGION` for any S3-compatible service. Keep the bucket private.

## 6. E-mail

`EMAIL_PROVIDER=console` writes messages to the API log. For real delivery set
`EMAIL_PROVIDER=smtp`, `EMAIL_FROM` (e.g. `TravelNet <no-reply@your-domain.ir>`), `SMTP_HOST`,
`SMTP_PORT`, `SMTP_SECURITY` (`starttls`, `ssl` or `none`), `SMTP_USERNAME`, `SMTP_PASSWORD`.
Any mail server or transactional e-mail relay with SMTP works. Test with **آزمایش ایمیل**.
Set SPF/DKIM for the sending domain so messages are not marked as spam.

## 7. Notifications over SMS and e-mail

Every in-app notification whose kind matches `NOTIFY_OUTBOUND_KINDS` (default: bookings,
disputes, subscriptions, support replies, payouts, partnership and key RFQ events) is also
queued for SMS and e-mail in the same database transaction. The scheduler sends the queue every
minute, outside any transaction, with retries (1, 5, 30, 120 … minutes, up to
`NOTIFY_MAX_ATTEMPTS`). Recipients are resolved at send time: the customer for their own
bookings, tickets and disputes; the owner of the agency or supplier for tenant events. A
recipient without an e-mail address is marked _skipped_. Only masked addresses are stored.

Switches: `NOTIFY_SMS_ENABLED`, `NOTIFY_EMAIL_ENABLED`. Custom texts per kind with
`NOTIFY_TEMPLATES` (JSON; placeholders `{title}` `{body}` `{link}`). The admin console shows the
queue counts.

## 8. VAT and electronic invoices (سامانه مودیان)

These defaults wait for your accountant (BLOCKERS B-07):

- `VAT_RATE_BPS=0`. When set (1000 = 10%), VAT is added to TravelNet's own invoices
  (subscriptions), fixed on each invoice when issued, and posted to the ledger account
  «مالیات بر ارزش افزوده پرداختنی». Plan prices are net of VAT.
- `SELLER_*`: legal name, national ID, economic code, postal code, address, phone.
- `EINVOICE_MODE=export`: each paid invoice is queued and the scheduler (or
  `python -m app.cli export-einvoices --out DIR`) writes it once as JSON
  (`travelnet-einvoice-v1`, TravelNet's own format) for the accountant's Moodian software.
  Direct submission to the tax portal needs the company's memory ID, signing key and the
  portal's current API rules; it becomes an adapter once those are available.

VAT on booking commissions and agency resale is not applied yet: the rules depend on how each
service is invoiced and need the accountant's decision.

## 9. Scheduler

`docker compose` runs a `scheduler` service (`python -m app.cli scheduler`) that performs the
periodic jobs: notification queue (1 min), booking hold expiry (5 min), refunds (10 min),
subscription renewals (hourly), e-invoice export (hourly, when enabled). Each job takes a Redis
lock, so running more than one scheduler is safe. Each job is also a CLI command for manual
runs or an external cron.
