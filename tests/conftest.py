import os
import uuid

import pytest
from sqlalchemy import create_engine, text


@pytest.fixture
def email_outbox(monkeypatch):
    from service.email_auth import SMTPConfig

    monkeypatch.setenv("AUTH_SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("AUTH_SMTP_USERNAME", "service@example.com")
    monkeypatch.setenv("AUTH_SMTP_PASSWORD", "test-smtp-password")
    monkeypatch.setenv("AUTH_SMTP_SECURITY", "ssl")
    monkeypatch.setenv("AUTH_SMTP_PORT", "465")
    monkeypatch.setenv("AUTH_SMTP_FROM", "service@example.com")
    sent = []
    monkeypatch.setattr(SMTPConfig, "send", lambda self, recipient, code: sent.append((recipient, code)))
    return sent


@pytest.fixture
def acknowledge_release():
    def close_notice(page):
        page.locator("#release-notice").get_by_role("button", name="我知道了", exact=True).click()
    return close_notice


@pytest.fixture
def test_database_url(tmp_path):
    base=os.getenv("TEST_DATABASE_URL")
    if not base:
        yield "sqlite:///"+str(tmp_path/"test.sqlite")
        return
    # Each test owns a separate schema in the disposable test database.
    engine=create_engine(base)
    schema="test_"+uuid.uuid4().hex
    with engine.begin() as c:
        c.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        yield engine.url.update_query_dict({"options":f"-csearch_path={schema}"}).render_as_string(hide_password=False)
    finally:
        with engine.begin() as c:
            c.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        engine.dispose()
