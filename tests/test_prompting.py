"""Prompt building, tested with a tiny fake tokenizer (one token per word)"""

from alice_prompting import (build_messages, build_prompt_ids, clean_response,
                             render_prompt, uses_chat_template)


class WordTokenizer:
    """Splits on spaces; no chat template unless one is given"""

    def __init__(self, chat_template=None):
        self.chat_template = chat_template
        self.vocab = {}

    def __call__(self, text, add_special_tokens=False):
        ids = [self.vocab.setdefault(w, len(self.vocab)) for w in text.split(" ")]
        return {"input_ids": ids}

    def decode(self, ids, skip_special_tokens=True):
        words = {i: w for w, i in self.vocab.items()}
        return " ".join(words[i] for i in ids)

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True):
        text = "".join(f"<{m['role']}> {m['content']} " for m in messages)
        return text + ("<assistant>" if add_generation_prompt else "")


def test_messages_keep_turns_separate():
    messages = build_messages("Be nice.", [("hi", "hello")], "how are you?")
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]


def test_plain_format_for_models_without_a_template():
    text = render_prompt(WordTokenizer(), build_messages("Be nice.", [("hi", "hello")], "bye"))
    assert text.endswith("Human: hi\nAI: hello\nHuman: bye\nAI:")


def test_chat_template_is_used_when_available():
    tokenizer = WordTokenizer(chat_template="yes")
    assert uses_chat_template(tokenizer)
    text = render_prompt(tokenizer, build_messages("Be nice.", [], "hi"))
    assert text == "<system> Be nice. <user> hi <assistant>"


def test_oldest_history_is_dropped_first():
    tokenizer = WordTokenizer(chat_template="yes")
    history = [(f"old{i} " * 5, f"reply{i} " * 5) for i in range(5)]
    ids = build_prompt_ids(tokenizer, "Be nice.", history, "newest", max_input_tokens=40)
    text = tokenizer.decode(ids)
    assert len(ids) <= 40
    assert "old0" not in text and "old4" in text and text.endswith("newest <assistant>")


def test_long_message_keeps_system_prompt_and_its_end():
    tokenizer = WordTokenizer(chat_template="yes")
    message = " ".join(f"w{i}" for i in range(500)) + " END"
    ids = build_prompt_ids(tokenizer, "Be nice.", [], message, max_input_tokens=30)
    text = tokenizer.decode(ids)
    assert len(ids) <= 30 and "Be nice." in text and "END" in text


def test_plain_replies_stop_at_the_next_turn():
    assert clean_response(WordTokenizer(), " AI: Sure thing.\nHuman: next") == "Sure thing."
    # Chat models keep paragraphs
    assert clean_response(WordTokenizer("yes"), "one\n\ntwo") == "one\n\ntwo"
