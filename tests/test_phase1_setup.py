from src.core.config import Settings


def test_settings_have_safe_defaults() -> None:
    config = Settings()
    assert config.app_name == "yubi-safety-framework"
    assert config.job_max_attempts > 0
    assert config.job_lease_seconds > 0
    assert config.outbox_batch_size > 0


def test_settings_can_be_overridden() -> None:
    config = Settings(app_env="test", job_max_attempts=2)
    assert config.app_env == "test"
    assert config.job_max_attempts == 2
