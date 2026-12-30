"""Garmin Connect authentication client using garminconnect >= 0.3.5.

Supports cached token reuse (local disk or Google Drive in Colab),
environment variables, and interactive credential + MFA fallback.
"""

from __future__ import annotations

import getpass
import os
from collections.abc import Callable
from pathlib import Path

from garminconnect import (
    Garmin,
    GarminConnectAuthenticationError,
    GarminConnectConnectionError,
    GarminConnectTooManyRequestsError,
)

DEFAULT_TOKEN_DIR = os.getenv("GARMINTOKENS", "~/.garminconnect")


def _default_mfa_prompt() -> str:
    return input("Garmin MFA Code: ").strip()


def get_client(
    token_dir: str | Path = DEFAULT_TOKEN_DIR,
    email: str | None = None,
    password: str | None = None,
    prompt_mfa: Callable[[], str] | None = None,
    verbose: bool = True,
) -> Garmin:
    """Authenticate and return an initialized Garmin Connect client.

    1. Attempts to reuse saved tokens from ``token_dir`` without prompting.
    2. If tokens are missing or expired, logs in with credentials from
       arguments, environment variables (``GARMIN_EMAIL`` / ``GARMIN_PASSWORD``),
       or interactive prompts, then persists tokens into ``token_dir``.
    """
    token_path = Path(token_dir).expanduser()
    token_path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(token_path, 0o700)
    except OSError:
        pass

    # 1. Try reusing cached session tokens
    if any(token_path.iterdir()):
        if verbose:
            print(f"Loading saved session tokens from {token_path}...")
        try:
            client = Garmin()
            client.login(str(token_path))
            if verbose:
                print("Logged in using saved session tokens.")
            return client
        except GarminConnectTooManyRequestsError:
            raise
        except (
            GarminConnectAuthenticationError,
            GarminConnectConnectionError,
            FileNotFoundError,
            OSError,
            ValueError,
        ) as exc:
            if verbose:
                print(f"Saved session unavailable ({exc}). Re-authenticating...")

    # 2. Fresh login (explicit args -> env vars -> interactive prompt)
    resolved_email = email or os.getenv("GARMIN_EMAIL") or input("Garmin Email: ").strip()
    resolved_password = password or os.getenv("GARMIN_PASSWORD") or getpass.getpass("Garmin Password: ")
    mfa_callback = prompt_mfa or _default_mfa_prompt

    if verbose:
        print("Starting fresh Garmin Connect login...")

    client = Garmin(
        email=resolved_email,
        password=resolved_password,
        prompt_mfa=mfa_callback,
    )
    resolved_password = None  # Drop password reference from local scope immediately

    # Saves garmin_tokens.json into token_path automatically on garminconnect >= 0.3.x
    client.login(str(token_path))

    token_file = token_path / "garmin_tokens.json"
    if token_file.exists():
        try:
            os.chmod(token_file, 0o600)
        except OSError:
            pass

    if verbose:
        print(f"Session tokens saved to {token_path}.")

    return client
