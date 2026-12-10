"""Web accounts: passwords protect each person's memory"""

import sqlite3

from alice_core import hash_password, verify_password


def test_password_hashes_are_salted_and_verifiable():
    first, second = hash_password("correct horse"), hash_password("correct horse")
    assert first != second  # Different salt each time
    assert "correct horse" not in first
    assert verify_password("correct horse", first)
    assert not verify_password("wrong horse", first)
    assert not verify_password("anything", "not-a-hash")


def test_create_account_and_log_in(alice):
    session, message = alice.create_account("Sam", "secret1")
    assert session is not None and session.user_id == "sam" and session.remember
    assert not session.can_control_system

    session, message = alice.login("  SAM ", "secret1")
    assert session is not None and session.display_name == "Sam"
    assert "Welcome back" in message


def test_password_is_not_stored_in_plain_text(alice):
    alice.create_account("Sam", "secret1")
    stored = sqlite3.connect("alice_memory.db").execute(
        "SELECT password_hash FROM users WHERE user_id = 'sam'").fetchone()[0]
    assert "secret1" not in stored and stored.startswith("pbkdf2_sha256$")


def test_wrong_password_and_unknown_name_give_the_same_answer(alice):
    alice.create_account("Sam", "secret1")
    wrong = alice.login("Sam", "nope123")
    unknown = alice.login("Nobody", "nope123")
    assert wrong[0] is None and unknown[0] is None
    assert wrong[1] == unknown[1] == "Wrong name or password."


def test_lockout_after_repeated_wrong_passwords(alice):
    alice.create_account("Sam", "secret1")
    for _ in range(alice.MAX_LOGIN_FAILURES):
        assert alice.login("Sam", "wrong!!")[0] is None
    session, message = alice.login("Sam", "secret1")
    assert session is None and "Too many wrong passwords" in message
    # The console can clear it by resetting the password
    alice.process_input("/setpassword sam newpass1")
    assert alice.login("Sam", "newpass1")[0] is not None


def test_account_rules(alice):
    assert alice.create_account("Sam", "short")[0] is None  # Too short
    assert alice.create_account("", "secret1")[0] is None
    assert alice.create_account("default", "secret1")[0] is None  # Console's memory
    assert alice.create_account("guest-1234abcd", "secret1")[0] is None
    alice.create_account("Sam", "secret1")
    session, message = alice.create_account("sam", "another1")
    assert session is None and "already has an account" in message


def test_existing_memories_cannot_be_claimed_from_the_web(alice):
    # Memories saved before accounts existed
    alice.memory.store_user_fact("alex", "profile", "name", "Alex")
    session, message = alice.create_account("Alex", "secret1")
    assert session is None and "/setpassword alex" in message
    # The console can give that person a password
    assert "Account created" in alice.process_input("/setpassword Alex secret1")
    session, _ = alice.login("Alex", "secret1")
    assert alice.memory.get_user_facts(session.user_id)[0]["value"] == "Alex"


def test_change_password(alice):
    session, _ = alice.create_account("Sam", "secret1")
    assert alice.change_password(session, "wrong!!", "newpass1") == "Your current password is wrong."
    assert "at least" in alice.change_password(session, "secret1", "new")
    assert alice.change_password(session, "secret1", "newpass1") == "Password changed."
    assert alice.login("Sam", "secret1")[0] is None
    assert alice.login("Sam", "newpass1")[0] is not None
    guest = alice.new_session(can_control_system=False)
    assert "Log in first" in alice.change_password(guest, "x", "newpass1")


def test_account_commands_are_console_only(alice):
    session, _ = alice.create_account("Sam", "secret1")
    for command in ("/accounts", "/setpassword sam hacked1", "/deleteaccount sam",
                    "/save", "/quit"):
        assert "only available from the console" in alice.process_input(command, session)
    assert alice.login("Sam", "secret1")[0] is not None
    assert alice.is_running


def test_console_account_management(alice):
    assert alice.process_input("/accounts") == "No web accounts yet."
    alice.process_input("/setpassword Sam secret1")
    assert "- sam" in alice.process_input("/accounts")
    alice.memory.store_user_fact("sam", "profile", "name", "Sam")
    assert "memories are kept" in alice.process_input("/deleteaccount sam")
    assert alice.login("Sam", "secret1")[0] is None
    assert alice.memory.get_user_facts("sam")  # Memory survives


def test_each_account_sees_only_its_own_memory(alice):
    sam, _ = alice.create_account("Sam", "secret1")
    jo, _ = alice.create_account("Jo", "secret2")
    alice.process_input("my favorite color is green", sam)
    alice.process_input("my favorite color is red", jo)
    assert "green" in alice.process_input("/facts", sam)
    assert "green" not in alice.process_input("/facts", jo)
    again, _ = alice.login("Sam", "secret1")
    assert [e["user_input"] for e in again.short_term] == ["my favorite color is green"]
