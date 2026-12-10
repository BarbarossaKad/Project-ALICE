"""The Raspberry Pi hardware profile and the old Pi edition's files"""

import sqlite3

import pytest

import alice_core
from alice_core import ALICE, AliceConfig, resolve_profile
from alice_pi_optimized import PI_FILES


@pytest.fixture
def on_a_pi(monkeypatch):
    monkeypatch.setattr(alice_core, "is_raspberry_pi", lambda: True)


def test_auto_profile_depends_on_hardware(monkeypatch):
    monkeypatch.setattr(alice_core, "is_raspberry_pi", lambda: False)
    assert resolve_profile("auto") == "standard"
    monkeypatch.setattr(alice_core, "is_raspberry_pi", lambda: True)
    assert resolve_profile("auto") == "pi"
    assert resolve_profile("standard") == "standard"
    assert resolve_profile("nonsense") == "standard"


def test_pi_defaults_apply_on_a_pi(on_a_pi):
    config = AliceConfig.load()
    assert config.profile == "pi"
    assert (config.max_context_length, config.max_tokens, config.history_turns) == (512, 80, 2)


def test_config_file_settings_beat_the_profile(on_a_pi, write_config):
    write_config("max_tokens: 150\n")
    config = AliceConfig.load()
    assert config.max_tokens == 150
    assert config.history_turns == 2  # Still from the profile


def test_profile_can_be_forced_off_on_a_pi(on_a_pi, write_config):
    write_config("hardware_profile: standard\n")
    assert AliceConfig.load().max_tokens == 200


def test_pi_launcher_upgrades_the_old_pi_database(make_alice, write_config):
    # The old Pi edition's schema: no context_data or user_id columns
    db = sqlite3.connect(PI_FILES["db_path"])
    db.execute("CREATE TABLE conversations (id INTEGER PRIMARY KEY AUTOINCREMENT, "
               "timestamp TEXT, mode TEXT, user_input TEXT, alice_response TEXT)")
    db.execute("INSERT INTO conversations (timestamp, mode, user_input, alice_response) "
               "VALUES (datetime('now', 'localtime'), 'companion', 'hi from the pi', 'hello')")
    db.commit()
    db.close()
    write_config("current_mode: companion\nmodel_name: distilgpt2\n", PI_FILES["config_path"])

    alice = make_alice(hardware_profile="pi", **PI_FILES)
    assert alice.config.profile == "pi" and alice.current_mode == "companion"
    assert [e["user_input"] for e in alice.session.short_term] == ["hi from the pi"]
    alice.process_input("new message")  # Writing works with the upgraded table
    assert "Hardware profile: pi" in alice.process_input("/status")

    assert "alice_config_pi.yaml" in alice.process_input("/save")
    assert "hardware_profile: pi" in open(PI_FILES["config_path"]).read()


def test_short_term_memory_is_smaller_on_the_pi(make_alice):
    alice = make_alice(hardware_profile="pi")
    for i in range(8):
        alice.process_input(f"message {i}")
    assert len(alice.session.short_term) == 5
    # Only the last 2 exchanges are sent to the model
    assert len(alice.model.calls[-1]["history"]) == 2


def test_cleanup_is_console_only(alice):
    assert "Removed 0" in alice.process_input("/cleanup")
    guest = alice.new_session(can_control_system=False)
    assert "only available from the console" in alice.process_input("/cleanup", guest)
