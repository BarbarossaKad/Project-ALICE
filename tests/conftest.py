"""Shared test setup.

Every test runs in its own empty temporary folder, so config files, the
memory database and logs never touch your real ALICE data. ALICE is started
without loading a real AI model (see the `alice` fixture), so the tests run
in seconds and need no internet connection.
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from alice_core import ALICE  # noqa: E402


class FakeModel:
    """Stands in for the AI model: replies with what it was given"""

    loaded_model_name = "fake-model"

    def __init__(self):
        self.calls = []

    def load_model(self):
        pass

    def unload_model(self):
        pass

    def generate_response(self, prompt, system_prompt="", history=None):
        self.calls.append({"prompt": prompt, "system_prompt": system_prompt,
                           "history": list(history or [])})
        return f"reply to: {prompt}"


@pytest.fixture(autouse=True)
def in_temp_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def write_config(in_temp_folder):
    def write(text, name="alice_config.yaml"):
        (in_temp_folder / name).write_text(text)
    return write


@pytest.fixture
def make_alice():
    """Create a started ALICE with the fake model"""
    def make(**kwargs):
        alice = ALICE(**kwargs)
        alice.model = FakeModel()
        alice.config.model_name = "fake-model"
        alice.start()
        return alice
    return make


@pytest.fixture
def alice(make_alice):
    return make_alice()
