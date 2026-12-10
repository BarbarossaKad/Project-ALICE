"""Modes, custom personas and separate conversations"""

import json
import os

from alice_core import PersonaManager


def write_personas(data):
    os.makedirs("personas", exist_ok=True)
    with open("personas/custom_personas.json", "w") as f:
        json.dump(data, f)


def test_custom_persona_adds_a_mode(make_alice):
    write_personas({"teacher": {"name": "ALICE Teacher", "personality": "Patient"},
                    "broken": "not an object"})
    alice = make_alice()
    assert "teacher" in alice.persona_manager.mode_names()
    assert "broken" not in alice.persona_manager.mode_names()
    assert "Switched to ALICE Teacher" in alice.process_input("/mode teacher")
    alice.process_input("hello")
    assert "You are ALICE Teacher" in alice.model.calls[-1]["system_prompt"]


def test_custom_persona_can_change_part_of_a_built_in_mode():
    write_personas({"assistant": {"greeting": "Custom hello!"}})
    persona = PersonaManager("personas/custom_personas.json").get_persona("assistant")
    assert persona["greeting"] == "Custom hello!"
    assert persona["name"] == "ALICE Assistant"


def test_invalid_personas_file_is_ignored():
    os.makedirs("personas")
    with open("personas/custom_personas.json", "w") as f:
        f.write("{ not json")
    assert "assistant" in PersonaManager("personas/custom_personas.json").mode_names()


def test_history_stays_within_a_mode(alice):
    alice.process_input("assistant question")
    alice.process_input("/mode storyteller")
    alice.process_input("tell me a story")
    assert alice.model.calls[-1]["history"] == []
    alice.process_input("/mode assistant")
    alice.process_input("another question")
    assert alice.model.calls[-1]["history"] == [("assistant question", "reply to: assistant question")]


def test_sessions_are_independent(alice):
    one = alice.new_session(can_control_system=False)
    two = alice.new_session(can_control_system=False)
    alice.switch_mode("storyteller", one)
    alice.process_input("hello from one", one)
    assert two.mode == alice.current_mode == "assistant"
    assert two.short_term == []


def test_conversation_continues_next_time(alice):
    session, _ = alice.create_account("Sam", "secret1")
    alice.process_input("first visit", session)
    later, _ = alice.login("Sam", "secret1")
    assert [e["user_input"] for e in later.short_term] == ["first visit"]
