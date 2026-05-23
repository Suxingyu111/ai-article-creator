def test_mysql_sha2_auth_dependency_is_available() -> None:
    """MySQL 8 caching_sha2_password requires cryptography in asyncmy."""
    import cryptography

    assert cryptography.__version__


def test_database_id_prefixes_fit_declared_columns() -> None:
    from app.core.identifiers import new_prefixed_id
    from app.models.assets import AssetRevision

    string_40_prefixes = [
        "aglog",
        "article",
        "asset",
        "audit",
        "ent",
        "etok",
        "evt",
        "qtxn",
        "quota",
        "rtok",
        "run",
        "sec_evt",
        "session",
        "sub",
        "user",
        "version",
    ]

    assert all(len(new_prefixed_id(prefix)) <= 40 for prefix in string_40_prefixes)
    assert len(new_prefixed_id("assetrev")) <= AssetRevision.__table__.c.id.type.length


def test_open_source_security_defaults_are_conservative(monkeypatch) -> None:
    from app.core.config import Settings

    monkeypatch.delenv("ADMIN_MEMBERSHIP_BYPASS_ENABLED", raising=False)
    monkeypatch.delenv("AGENT_EXECUTION_LOG_PAYLOAD_ENABLED", raising=False)
    monkeypatch.delenv("AGENT_EXECUTION_LOG_PROMPT_ENABLED", raising=False)

    settings = Settings(_env_file=None)

    assert settings.admin_membership_bypass_enabled is False
    assert settings.agent_execution_log_payload_enabled is False
    assert settings.agent_execution_log_prompt_enabled is False
