"""Config files, long-term memory and fact learning"""

import sqlite3

import pytest

from alice_core import ALICE, AIMode, AliceConfig, MemoryManager, extract_facts


def test_config_written_by_setup_loads(write_config):
    write_config("current_mode: Companion\nmodel_name: gpt2\nsomething_new: 1\n")
    config = AliceConfig.load()
    assert config.current_mode == "companion" and config.model_name == "gpt2"


def test_config_from_old_versions_loads(write_config):
    write_config("current_mode: !!python/object/apply:alice_core.AIMode\n- storyteller\n")
    assert AliceConfig.load().current_mode == "storyteller"


def test_save_and_reload(alice):
    alice.switch_mode(AIMode.STORYTELLER)
    alice.process_input("/save")
    assert AliceConfig.load().current_mode == "storyteller"


def test_unknown_mode_in_config_falls_back(write_config, make_alice):
    write_config("current_mode: pirate\n")
    assert make_alice().current_mode == "assistant"


def test_facts_update_instead_of_duplicating():
    memory = MemoryManager("test.db")
    memory.store_user_fact("sam", "profile", "name", "Sam")
    memory.store_user_fact("sam", "profile", "name", "Samuel")
    assert [f["value"] for f in memory.get_user_facts("sam")] == ["Samuel"]
    assert memory.get_user_facts("jo") == []


def test_old_database_is_upgraded():
    db = sqlite3.connect("alice_memory.db")
    db.execute("CREATE TABLE user_facts (id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT, "
               "key TEXT, value TEXT, confidence REAL, last_updated TEXT)")
    db.executemany("INSERT INTO user_facts (category, key, value, confidence, last_updated) "
                   "VALUES ('profile', 'name', ?, 1, '')", [("Old",), ("New",)])
    db.commit()
    db.close()
    memory = MemoryManager("alice_memory.db")
    assert [f["value"] for f in memory.get_user_facts("default")] == ["New"]


def test_old_conversations_are_cleaned_up():
    memory = MemoryManager("test.db")
    memory.save_conversation("sam", "assistant", "recent", "reply")
    with sqlite3.connect("test.db") as db:
        db.execute("UPDATE conversations SET timestamp = '2020-01-01T00:00:00'")
    memory.save_conversation("sam", "assistant", "today", "reply")
    assert memory.cleanup_old_conversations(30) == 1
    assert memory.cleanup_old_conversations(0) == 0  # 0 = keep forever
    assert [c["user"] for c in memory.recent_conversations("sam", "assistant")] == ["today"]


@pytest.mark.parametrize("text, expected", [
    ("Hi, my name is sam and I live in Leeds.", [("profile", "name", "Sam"),
                                                 ("profile", "location", "Leeds")]),
    ("I'm 34 years old", [("profile", "age", "34")]),
    ("my favorite color is green!", [("preferences", "favorite_color", "green")]),
    ("My name is not important", []),
    ("I work as a nurse", [("profile", "job", "nurse")]),
    ("What's the weather like?", []),
])
def test_fact_extraction(text, expected):
    assert extract_facts(text) == expected


def test_learned_facts_reach_the_model(alice):
    session, _ = alice.create_account("Sam", "secret1")
    alice.process_input("my favorite food is pizza", session)
    alice.process_input("what should I eat?", session)
    assert "favorite food: pizza" in alice.model.calls[-1]["system_prompt"]


def test_guests_are_not_remembered(alice):
    guest = alice.new_session(can_control_system=False)
    alice.process_input("my name is Sam", guest)
    assert alice.memory.get_user_facts(guest.user_id) == []
    assert "guest" in alice.process_input("/remember pet: cat", guest)


def test_remember_and_forget_commands(alice):
    assert "remember your dog's name is Rex" in alice.process_input("/remember dog's name: Rex")
    assert "dog's name: Rex" in alice.process_input("/facts")
    assert "forgotten" in alice.process_input("/forget dog's name")
    assert "don't know anything" in alice.process_input("/facts")


def test_model_errors_are_not_remembered(alice):
    alice.model.generate_response = lambda *a, **k: "Error generating response: out of memory"
    alice.process_input("hello")
    assert alice.session.short_term == []
    assert alice.memory.recent_conversations("default", "assistant") == []
