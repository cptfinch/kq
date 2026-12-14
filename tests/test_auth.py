"""Login selection, without touching Azure."""

import pytest
from azure.identity import EnvironmentCredential

from kq import auth

AZ = ["AZURE_CLIENT_ID", "AZURE_TENANT_ID", "AZURE_CLIENT_SECRET", "AZURE_CLIENT_CERTIFICATE_PATH"]


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    for v in AZ + ["KQ_NO_PROMPT"]:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(auth, "AUTH_RECORD_PATH", tmp_path / "auth_record.json")
    monkeypatch.setattr(auth.shutil, "which", lambda name: None)  # no az CLI


def test_service_principal_from_env(monkeypatch):
    monkeypatch.setenv("AZURE_CLIENT_ID", "id")
    monkeypatch.setenv("AZURE_TENANT_ID", "tenant")
    monkeypatch.setenv("AZURE_CLIENT_SECRET", "s")
    assert isinstance(auth.get_credential(quiet=True), EnvironmentCredential)


def test_certificate_counts_as_service_principal(monkeypatch):
    monkeypatch.setenv("AZURE_CLIENT_ID", "id")
    monkeypatch.setenv("AZURE_TENANT_ID", "tenant")
    monkeypatch.setenv("AZURE_CLIENT_CERTIFICATE_PATH", "/x.pem")
    assert auth.service_principal_configured()


def test_partial_env_is_not_a_service_principal(monkeypatch):
    monkeypatch.setenv("AZURE_CLIENT_ID", "id")
    assert not auth.service_principal_configured()


def test_unattended_without_login_fails_fast(monkeypatch):
    monkeypatch.setenv("KQ_NO_PROMPT", "1")
    with pytest.raises(auth.AuthRequired, match="kq auth login"):
        auth.get_credential(quiet=True)
