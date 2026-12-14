"""Authentication for Azure Data Explorer."""

import logging
import os
import shutil
import sys
from datetime import datetime

# Suppress noisy azure-identity credential chain warnings
logging.getLogger("azure.identity").setLevel(logging.ERROR)

from azure.identity import (  # noqa: E402  (imported after logger is quieted)
    AuthenticationRecord,
    AzureCliCredential,
    DeviceCodeCredential,
    EnvironmentCredential,
    TokenCachePersistenceOptions,
)

from .config import CONFIG_DIR  # noqa: E402

# Kusto scope
KUSTO_SCOPE = "https://kusto.kusto.windows.net/.default"

# Persistent auth record path — allows silent token refresh without re-prompting
AUTH_RECORD_PATH = CONFIG_DIR / "auth_record.json"


class AuthRequired(RuntimeError):
    """No usable login and no one at a terminal to do a device-code login."""


def service_principal_configured() -> bool:
    """AZURE_CLIENT_ID + AZURE_TENANT_ID with a secret or a certificate."""
    return bool(os.getenv("AZURE_CLIENT_ID") and os.getenv("AZURE_TENANT_ID") and (
        os.getenv("AZURE_CLIENT_SECRET") or os.getenv("AZURE_CLIENT_CERTIFICATE_PATH")))


def interactive() -> bool:
    """Can we show a device code to a person? Not under cron, CI or KQ_NO_PROMPT."""
    if os.getenv("KQ_NO_PROMPT"):
        return False
    try:
        return sys.stdin.isatty() and sys.stderr.isatty()
    except (AttributeError, ValueError):
        return False


def get_persistent_cache():
    """Get token cache for 90-day refresh token persistence."""
    return TokenCachePersistenceOptions(
        name="kq-cache",
        allow_unencrypted_storage=True  # Required on Linux without keyring
    )


def _load_auth_record():
    """Load saved authentication record if it exists."""
    if AUTH_RECORD_PATH.exists():
        try:
            return AuthenticationRecord.deserialize(AUTH_RECORD_PATH.read_text())
        except Exception:
            pass
    return None


def _save_auth_record(record):
    """Save authentication record for future silent auth."""
    AUTH_RECORD_PATH.parent.mkdir(parents=True, exist_ok=True)
    AUTH_RECORD_PATH.write_text(record.serialize())


def get_credential(use_device_code=False, quiet=False):
    """
    Get Azure credential in priority order:
    1. Service principal from the environment (scheduled jobs, CI): AZURE_CLIENT_ID,
       AZURE_TENANT_ID and AZURE_CLIENT_SECRET or AZURE_CLIENT_CERTIFICATE_PATH
    2. Azure CLI (for users who ran 'az login')
    3. Device code with cached auth record (for WSL/headless)

    With no saved login and nobody at a terminal, raises AuthRequired instead of
    waiting for a device code no one will see.
    """
    # 1. Service principal (automation)
    if service_principal_configured():
        if not quiet:
            print("Using service principal authentication", file=sys.stderr)
        return EnvironmentCredential()

    # 2. Azure CLI (skip entirely if az not on PATH)
    if not use_device_code:
        if shutil.which("az"):
            try:
                cred = AzureCliCredential()
                cred.get_token(KUSTO_SCOPE)
                if not quiet:
                    print("Using Azure CLI authentication", file=sys.stderr)
                return cred
            except Exception:
                pass

    # 3. Device code with persistent cache and auth record
    cache = get_persistent_cache()
    auth_record = _load_auth_record()

    if auth_record:
        # Have a saved auth record — create credential that can silently refresh
        if not quiet:
            print("Using cached authentication", file=sys.stderr)
        return DeviceCodeCredential(
            authentication_record=auth_record,
            cache_persistence_options=cache,
            disable_automatic_authentication=True,
        )
    else:
        if not interactive():
            raise AuthRequired(
                "No saved login and no terminal for a device code. Run `kq auth login` once, "
                "or set AZURE_CLIENT_ID, AZURE_TENANT_ID and AZURE_CLIENT_SECRET "
                "(or AZURE_CLIENT_CERTIFICATE_PATH) for a service principal."
            )

        # No auth record — need interactive device code flow
        def prompt_callback(url, code, expires_on):
            print(f"\n  To sign in, open: {url}")
            print(f"  Enter the code:   {code}")
            print(f"  (expires: {expires_on})\n", flush=True)

        if not quiet:
            print("Device code authentication required", file=sys.stderr)

        return DeviceCodeCredential(
            cache_persistence_options=cache,
            prompt_callback=prompt_callback,
        )


def login(cluster_url: str, device_code=False):
    """Authenticate to ADX and cache tokens."""
    print(f"Authenticating to {cluster_url}...")

    def prompt_callback(url, code, expires_on):
        print(f"\n  To sign in, open: {url}")
        print(f"  Enter the code:   {code}")
        print(f"  (expires: {expires_on})\n", flush=True)

    cache = get_persistent_cache()
    credential = DeviceCodeCredential(
        cache_persistence_options=cache,
        prompt_callback=prompt_callback,
    )

    try:
        record = credential.authenticate(scopes=[KUSTO_SCOPE])
        _save_auth_record(record)

        token = credential.get_token(KUSTO_SCOPE)

        if hasattr(token.expires_on, "isoformat"):
            expires = token.expires_on.isoformat()
        elif isinstance(token.expires_on, int):
            expires = datetime.fromtimestamp(token.expires_on).isoformat()
        else:
            expires = str(token.expires_on)

        print("\nAuthentication successful!")
        print(f"  Expires: {expires}")
        print(f"  Auth record saved to {AUTH_RECORD_PATH}")
        print("  Subsequent queries will authenticate silently")
        return True
    except Exception as e:
        print(f"Authentication failed: {e}", file=sys.stderr)
        return False


def status(cluster_url: str = None):
    """Check authentication status."""
    if cluster_url:
        print(f"Cluster: {cluster_url}")

    auth_record = _load_auth_record()
    if service_principal_configured():
        print(f"Login: service principal {os.getenv('AZURE_CLIENT_ID')} (from environment)")
    elif auth_record:
        print(f"Auth record: {AUTH_RECORD_PATH}")
        print(f"  Username: {auth_record.username}")
    else:
        print("No auth record found. Run: kq auth login")
        return False

    try:
        credential = get_credential(quiet=True)
        credential.get_token(KUSTO_SCOPE)
        print("Status: Authenticated (token valid)")
        return True
    except Exception as e:
        if service_principal_configured():
            print(f"Status: service principal login failed: {e}")
        else:
            print("Status: Token expired. Run: kq auth login")
        return False
