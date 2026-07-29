import pytest

from gateway.main import ConfigError, load_config


def test_load_config_uses_defaults_when_only_api_key_is_set():
    config = load_config({"GEMINI_API_KEY": "test-key"})

    assert config["api_key"] == "test-key"
    assert config["host"] == "0.0.0.0"
    assert config["port"] == 8090


def test_load_config_honors_overrides():
    env = {
        "GEMINI_API_KEY": "test-key",
        "GEMINI_MODEL": "gemini-custom-model",
        "GATEWAY_HOST": "127.0.0.1",
        "GATEWAY_PORT": "9999",
    }

    config = load_config(env)

    assert config["model"] == "gemini-custom-model"
    assert config["host"] == "127.0.0.1"
    assert config["port"] == 9999


def test_load_config_requires_api_key():
    with pytest.raises(ConfigError):
        load_config({})
