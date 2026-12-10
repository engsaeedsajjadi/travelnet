# Integrations: SMS, payment, suppliers, storage

TravelNet ships with **development defaults** for every external integration so the whole
platform runs end to end without contracts. Each default is labelled as such in the API, the
admin console (**Admin → یکپارچه‌سازی‌ها**) and the UI, and the API **refuses to start in
`APP_ENV=production`** while any of them is still active.

To go live you replace the defaults with real values in `.env` (or your secret manager). No
code change is needed for SMS, storage and the credential key. Payment and live supplier
inventory need one adapter class each, because every Iranian PSP and every supplier API has its
own protocol (see below).

| Integration      | Default (development)                        | Real configuration                                                   | Code needed?                        |
| ---------------- | -------------------------------------------- | -------------------------------------------------------------------- | ----------------------------------- |
| SMS / OTP        | `SMS_PROVIDER=console` (code written to log) | `SMS_PROVIDER=http` + `SMS_HTTP_*`                                   | No (generic HTTP adapter)           |
| Payment          | `PAYMENT_GATEWAY=sandbox` (simulated page)   | PSP adapter + `PAYMENT_*`                                            | Yes: one adapter class per PSP      |
| Supplier APIs    | `sandbox_demo` adapter, `[DEMO]` offers      | Adapter per supplier + credentials entered by the supplier in the UI | Yes: one adapter class per supplier |
| Credential vault | Dev key built in                             | `CREDENTIALS_KEK` (`openssl rand -base64 32`)                        | No                                  |
| Document storage | Local Docker volume                          | `STORAGE_BACKEND=s3` + `S3_*` (any S3-compatible service)            | No                                  |

After changing values, restart the API and check **Admin → یکپارچه‌سازی‌ها**: each card shows
whether it is a development default or production-ready, and has a test button.

## 1. SMS (OTP delivery)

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

Verify: `docker compose exec api python -m app.cli sms-test --mobile 09xxxxxxxxx`, or the
**آزمایش پیامک** button in the admin console.

## 2. Payment gateway

`PAYMENT_GATEWAY=sandbox` shows a hosted test page (`/api/v1/integrations/sandbox-payment/…`)
where a tester chooses _success / failure / cancel_. It never moves money and is disabled in
production. Use **آزمایش درگاه** in the admin console to try the round trip.

Iranian PSPs (Shaparak-connected) each use a different token/verify/reverse protocol, so a real
gateway needs an adapter implementing `PaymentGateway` in
`apps/api/app/integrations/payments/base.py`:

- `initiate(order_ref, amount, currency, callback_url, description)` → token + redirect URL
- `verify(gateway_ref, amount, currency)` → status, verified amount, bank reference (RRN)
- `refund(...)` (or reverse, per PSP capability)

Rules the finance core (Phase 6) enforces regardless of adapter: a payment counts only after a
server-side `verify` with a matching amount; success never confirms a reservation by itself;
card data never touches TravelNet. Until a PSP contract exists, production must run with
`PAYMENT_GATEWAY=disabled`.

Refunds: B2B refunds always go to the agency wallet. B2C refunds are queued and executed with
`refund()` by `python -m app.cli process-refunds` (cron) or the admin finance page; a PSP that
only supports same-day _reverse_ needs its adapter to say so, and failed refunds stay visible
for retry. Settlements from the PSP to the bank are recorded by finance staff from the bank
statement; TravelNet does not read bank accounts.

**What we need from you:** which PSP you will contract with, and from them the merchant/terminal
ID, API key, the API documentation and their test environment. Then we add the adapter and its
tests against the PSP's sandbox.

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
