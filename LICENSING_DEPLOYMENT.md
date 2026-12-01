# GHANDOUR Licensing Deployment

## Local development

1. Start the license server:
   `py -3.14 licensing_server.py`
2. Open `http://127.0.0.1:8095`.
3. Set these desktop settings:
   - API: `http://127.0.0.1:8095/api/v1`
   - Website: `http://127.0.0.1:8095`

The desktop application only accepts HTTP for loopback addresses. Production configurations must use HTTPS.

## Environment variables

- `GHANDOUR_HOST`: listen host (default `127.0.0.1`)
- `GHANDOUR_PORT`: listen port (default `8095`)
- `GHANDOUR_ADMIN_USERNAME`: administrator username identifier
- `GHANDOUR_ADMIN_PASSWORD`: required administrator password
- `GHANDOUR_ADMIN_SESSION_SECRET`: signing/session secret
- `GHANDOUR_LICENSE_API_URL`: desktop API fallback
- `GHANDOUR_LICENSE_WEBSITE_URL`: desktop Get Key fallback

Set a strong random `GHANDOUR_ADMIN_PASSWORD` and never place it in the desktop EXE or frontend source.

## API

### Validate

`POST /api/v1/licenses/validate`

```json
{
  "username": "GHANDOUR",
  "key": "XXXX-XXXX-XXXX-XXXX-XXXX-XXXX",
  "application_version": "1.2"
}
```

Possible responses:

- `200 active`
- `404 invalid`
- `410 expired`
- `403 revoked`

### Lifetime developer license

The owner/developer license is issued from a trusted server-side Python console
and stored in the backend database, not embedded in the EXE. Call
`licensing_server.issue_lifetime_developer_license()` locally to generate or
retrieve the same active developer license. It remains valid until an
administrator revokes it; the backend must remain available for validation.

### Verify reward

`POST /api/v1/rewards/verified`

```json
{"transaction_id":"provider-signed-transaction-id"}
```

This endpoint is for an authenticated, server-verified reward provider callback. No provider is hardcoded and no browser redirect is accepted as proof.

### Admin login

`POST /api/v1/admin/login`

```json
{"password":"..."}
```

## HTTPS deployment

Use an HTTPS reverse proxy or hosted platform with a TLS certificate. Point:

- Website and API to the same domain or separate public HTTPS origins.
- Desktop License API URL to `https://domain/api/v1`.
- Desktop Website URL to `https://domain`.

The SQLite database is suitable for initial free-tier/single-instance deployment. Move to managed PostgreSQL/MySQL for horizontal scaling or hosted production.

## Cloudflare Pages, Functions, and D1

The portal can be hosted without buying a domain. Cloudflare Pages supplies a
public `*.pages.dev` address. The static portal is served by Pages, the API is
implemented as Pages Functions, and D1 stores licenses and audit records.

From `licensing_website`:

1. Install Node.js LTS and Wrangler, then authorize Wrangler with
   `npx wrangler login`.
2. Create the D1 database with
   `npx wrangler d1 create ghandour-licensing`, then put its returned ID in
   `database_id` in `wrangler.toml`.
3. Apply the schema with
   `npx wrangler d1 migrations apply ghandour-licensing --remote`.
4. Deploy a clean copy of the site and API with
   `npx wrangler pages deploy <clean-deploy-folder> --project-name ghandour-licensing-portal --branch main`.
   Include the static pages, `functions`, `_redirects`, `_routes.json`, and
   `wrangler.toml`; exclude the local `.wrangler` state directory.
5. Set the admin password before using the admin screen:
   `npx wrangler pages secret put GHANDOUR_ADMIN_PASSWORD --project-name ghandour-licensing-portal`.
   Set `GHANDOUR_REWARD_CALLBACK_SECRET` only when a compliant provider is
   configured to send verified callbacks.

The deployed website is https://ghandour-licensing-portal.pages.dev. Set the
desktop API setting to `https://ghandour-licensing-portal.pages.dev/api/v1`
and the website setting to `https://ghandour-licensing-portal.pages.dev` to
connect the desktop app to this deployment.

Deployment creates a new, empty D1 database; local SQLite license records and
developer keys are not uploaded. Existing licenses must be migrated through a
separately reviewed, secure process before they can validate against the
Cloudflare backend. No reward provider is configured by default, so the public
site will not issue activation keys until a compliant provider is integrated.

## Reward provider

No advertisement is configured. Ordinary ads do not qualify. Configure only a provider that supports authorized rewarded advertisements and server-side transaction verification.
