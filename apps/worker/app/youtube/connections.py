"""Connecting and disconnecting a creator's YouTube channel (Google OAuth).

The web app runs the browser part of the flow (consent redirect, state + PKCE
check) and hands the one-time authorisation code to the worker. The worker
holds the client secret and the encryption key, exchanges the code, verifies
the granted scopes and stores the refresh token encrypted. Tokens never pass
through the web app or the browser.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from app.jobs.deps import Deps
from app.security.token_cipher import TokenCipherError
from app.youtube.google_api import SCOPE_ANALYTICS_READONLY, SCOPE_YOUTUBE_READONLY

REQUIRED_SCOPES = (SCOPE_YOUTUBE_READONLY, SCOPE_ANALYTICS_READONLY)


class ConnectError(Exception):
    """A user-facing problem (wrong account, missing permission). Shown as-is."""


@dataclass(frozen=True, slots=True)
class ConnectedChannel:
    connection_id: str
    channel_id: str
    channel_title: str
    linked_projects: int


def connect_channel(
    deps: Deps,
    *,
    code: str,
    code_verifier: str,
    redirect_uri: str,
    organization_id: str,
    user_id: str,
) -> ConnectedChannel:
    repo = deps.require_repo()
    oauth, cipher = deps.require_oauth()

    tokens = oauth.exchange_code(code, code_verifier, redirect_uri)
    missing = [s for s in REQUIRED_SCOPES if s not in tokens.scopes]
    if missing:
        oauth.revoke(tokens.access_token)
        raise ConnectError(
            "ClipRush needs both 'View your YouTube account' and 'View YouTube Analytics reports'. "
            "Connect again and allow both."
        )
    if not tokens.refresh_token:
        raise ConnectError(
            "Google did not return a long-lived authorisation. Remove ClipRush under "
            "Google Account > Security > Third-party access, then connect again."
        )

    subject = oauth.google_subject(tokens.access_token)
    channel = oauth.my_channel(tokens.access_token)
    if channel is None:
        oauth.revoke(tokens.refresh_token)
        raise ConnectError("This Google account has no YouTube channel. Sign in with the channel's account.")
    channel_id, channel_title = channel

    row: dict[str, Any] = {
        "organization_id": organization_id,
        "connected_by": user_id,
        "google_subject": subject,
        "channel_id": channel_id,
        "channel_title": channel_title,
        "scopes": list(tokens.scopes),
        "status": "active",
        "last_error": None,
    }
    connection_id = repo.upsert_connection(row)
    # Bind the ciphertext to this connection row (associated data).
    repo.upsert_connection_secret(connection_id, cipher.encrypt(tokens.refresh_token, connection_id))
    linked = repo.link_projects_to_connection(organization_id, channel_id, connection_id)
    return ConnectedChannel(connection_id, channel_id, channel_title, linked)


def disconnect_channel(deps: Deps, *, connection_id: str, organization_id: str) -> bool:
    """Revokes the grant at Google (best effort) and deletes the stored token. False if not found."""
    repo = deps.require_repo()
    oauth, cipher = deps.require_oauth()

    connection = repo.get_connection(connection_id)
    if connection is None or connection.get("organization_id") != organization_id:
        return False

    blob = repo.get_refresh_token_ciphertext(connection_id)
    if blob is not None:
        # An unreadable token cannot be revoked, but it is still deleted below.
        with suppress(TokenCipherError):
            oauth.revoke(cipher.decrypt(blob, connection_id))
    repo.delete_connection_secret(connection_id)
    repo.update_connection(connection_id, {"status": "revoked", "last_error": None})
    repo.unlink_projects_from_connection(connection_id)
    return True
