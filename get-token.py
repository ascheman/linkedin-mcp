#!/usr/bin/env python3
"""
OAuth2 helper to obtain a LinkedIn access token.

Usage:
    python3 get-token.py <client_id> <client_secret> [--port N]

Opens a browser for authorization, captures the callback on a local port,
exchanges the code for an access token, and prints it.

The callback port is a fixed value (default 54321) — no dynamic selection,
since LinkedIn matches the redirect URI exactly. The URI this script uses —
http://localhost:<port>/callback — must be registered EXACTLY under your
app's Auth -> Authorized redirect URLs. Override with --port only to another
port you have registered.

The token is valid for 60 days. Export it as:
    export LINKEDIN_ACCESS_TOKEN="<printed-token>"
"""

import argparse
import errno
import http.server
import sys
import urllib.parse
import webbrowser

import httpx

SCOPES = "openid profile email w_member_social"
AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"


def main():
    parser = argparse.ArgumentParser(
        description="Obtain a LinkedIn OAuth2 access token."
    )
    parser.add_argument("client_id")
    parser.add_argument("client_secret")
    parser.add_argument(
        "--port",
        type=int,
        default=54321,
        help="Fixed local callback port (default: 54321). Must be registered as "
        "http://localhost:<port>/callback in your LinkedIn app (exact match).",
    )
    args = parser.parse_args()

    auth_code = None

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            nonlocal auth_code
            query = urllib.parse.urlparse(self.path).query
            params = urllib.parse.parse_qs(query)

            if "code" in params:
                auth_code = params["code"][0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(
                    b"<h1>Authorization successful!</h1>"
                    b"<p>You can close this tab and return to the terminal.</p>"
                )
            elif "error" in params:
                self.send_response(400)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                error = params.get("error_description", params["error"])
                self.wfile.write(f"<h1>Error: {error}</h1>".encode())
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format, *args):
            pass  # Suppress request logging

    # Require a fixed, concrete port. A dynamic/OS-assigned port is useless
    # here because LinkedIn only accepts a redirect URI it has on file.
    if not 1 <= args.port <= 65535:
        print(
            f"ERROR: --port must be a fixed port in 1..65535 (got {args.port}); "
            f"use the port registered in LinkedIn (default 54321).",
            file=sys.stderr,
        )
        sys.exit(1)

    # One-shot callback server with strict binding (no address reuse) so an
    # occupied port reliably fails instead of being silently reused. Abort
    # cleanly if the chosen port is already in use.
    class _CallbackServer(http.server.HTTPServer):
        allow_reuse_address = False

    try:
        server = _CallbackServer(("localhost", args.port), CallbackHandler)
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            print(
                f"ERROR: port {args.port} is already in use — aborting. "
                f"Free it or choose another registered port with --port.",
                file=sys.stderr,
            )
        else:
            print(f"ERROR: cannot bind port {args.port}: {exc}", file=sys.stderr)
        sys.exit(1)

    redirect_uri = f"http://localhost:{args.port}/callback"

    print("=" * 60)
    print(f"Callback server listening on {redirect_uri}")
    print("Make sure this EXACT redirect URI is registered in your LinkedIn")
    print("app (Auth -> Authorized redirect URLs); LinkedIn matches it exactly.")
    print("=" * 60 + "\n")

    # Step 1: Open browser for user authorization
    auth_params = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": args.client_id,
            "redirect_uri": redirect_uri,
            "scope": SCOPES,
            "state": "claude-code-mcp",
        }
    )
    auth_url = f"{AUTH_URL}?{auth_params}"
    print("Opening browser for LinkedIn authorization...")
    print(f"URL: {auth_url}\n")
    webbrowser.open(auth_url)

    # Step 2: Capture the callback
    print(f"Waiting for callback on {redirect_uri} ...")
    server.handle_request()
    server.server_close()

    if not auth_code:
        print("ERROR: No authorization code received.", file=sys.stderr)
        sys.exit(1)

    print("Authorization code received. Exchanging for access token...\n")

    # Step 3: Exchange code for access token (redirect_uri must match step 1)
    resp = httpx.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "code": auth_code,
            "client_id": args.client_id,
            "client_secret": args.client_secret,
            "redirect_uri": redirect_uri,
        },
    )
    resp.raise_for_status()
    token_data = resp.json()

    access_token = token_data["access_token"]
    expires_in = token_data.get("expires_in", "unknown")

    print("=" * 60)
    print(f"Access token (expires in {expires_in} seconds):\n")
    print(access_token)
    print()
    print("Export it:")
    print(f'export LINKEDIN_ACCESS_TOKEN="{access_token}"')
    print("=" * 60)


if __name__ == "__main__":
    main()
