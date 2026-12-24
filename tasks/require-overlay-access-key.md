# Require a private key on the overlay API and the MCP endpoint

## Goal

Nothing reaches the overlay's JSON API (port 8421) without the app's private key.

## Approach

- One gate runs before every API route: loopback `Host`, an `Origin` that is ours (or absent),
  then the key in `X-Todo-Key`. It replaces the guard only the Linear routes had.
- The key is generated on first run into `state/overlay_access_key` (mode 0600, gitignored).
- The server refuses to listen on anything but loopback.

## Decisions

- **Every caller sends the key**, including the browser page, the control script and the health
  check. There is no exempt route, so there is no list of exemptions to get wrong.
- **One lasting key, not one per launch.** A per-launch key would lock out the open browser page
  at each restart, and two overlay processes could never share one.
- **A header, not a cookie.** Cookies are shared between all ports on 127.0.0.1.
- **The browser gets the key in the URL fragment**, which browsers don't send to servers. The page
  moves it to localStorage and clears it from the address bar. The first visit can remain in the
  browser's history; the Host/Origin check still applies to anyone who has the key.
- **The gate splits paths the way the router does.** A prefix check on `/api/` let paths with
  extra slashes through to the to-do routes.

- **The MCP endpoint (port 8422) uses the same key**, so there is one key to replace. Claude Code
  reads it through `headersHelper` when it connects; its config holds no copy.

## Progress log

- 2026-12-23: Built for the overlay API, with tests for every route. The MCP endpoint was left out.
- 2026-12-24: Extended to the MCP endpoint.
