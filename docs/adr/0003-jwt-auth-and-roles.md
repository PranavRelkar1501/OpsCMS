# 0003. Short-lived JWTs, user reloaded on every request, four roles

Status: accepted, 2026-12-18

## Decision

- **Login:** OAuth2 password flow (`POST /api/v1/auth/token`) returns a signed
  JWT (HS256) holding only the user id and an expiry (30 min by default).
- **Every request reloads the user** from the database. The token says *who*
  you are; the database says what you're allowed to do *right now*. A
  deactivated user or a changed role takes effect immediately.
- **Passwords:** Argon2id (memory-hard, so GPU guessing is slow). A login for
  an unknown email still runs one hash, so response time doesn't reveal which
  emails exist, and every failure returns the same message.
- **Roles:** viewer < author < editor < admin. Authors write and submit their
  own drafts; editors review, publish and archive; admins manage users and
  spaces. There's no self sign-up and no default password: the first admin is
  created with `python -m cms.cli create-admin`.

## Options considered

| Option | Trade-off |
|---|---|
| Server-side sessions (cookie + session table) | Easy to revoke, but every service needs the session store; awkward for machine clients like OpsAgent. |
| Role inside the JWT, no DB lookup | Saves one query, but a demoted user keeps their power until the token expires. One primary-key lookup is cheap. |
| RS256 (public/private key) | Needed when *other* services verify tokens themselves. Here only the CMS verifies, so a shared secret is enough. Switch when DocuMind or OpsAgent start verifying CMS tokens. |
| An identity provider (Keycloak, Auth0, Cognito) | The production answer for SSO and MFA; too heavy for this scope. |
| bcrypt | Fine too; Argon2id is the current OWASP first choice. |

## Not done yet (say so if asked)

No refresh tokens, no login rate limiting, no API keys for services. Next
steps: rate-limit `/auth/token` and add scoped API keys for DocuMind and
OpsAgent.
