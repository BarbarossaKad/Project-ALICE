"""
ALICE prompt building

Turns a system prompt, recent conversation history and the new message into
the token ids a model should see, in the format that model was trained on,
and keeps the whole prompt inside the model's context window.

Shared by alice_core.py and alice_pi_optimized.py. It only needs a Hugging
Face tokenizer, not torch.
"""

from typing import Dict, List, Optional, Sequence, Tuple

# Plain transcript format for models without a chat template (GPT-2,
# DistilGPT-2, DialoGPT...). Generation is cut at the first of these.
PLAIN_USER_LABEL = "Human"
PLAIN_AI_LABEL = "AI"
PLAIN_STOP_STRINGS = ["\nHuman:", "Human:", "\n\n"]

# Some tokenizers report a huge placeholder instead of a real limit
_UNKNOWN_LENGTH = 1_000_000
_FALLBACK_CONTEXT = 1024


def build_messages(system_prompt: str,
                   history: Sequence[Tuple[str, str]],
                   user_input: str) -> List[Dict[str, str]]:
    """Build a chat message list: system, then past (user, assistant) turns,
    then the new user message."""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    for user_text, alice_text in history:
        messages.append({"role": "user", "content": user_text})
        messages.append({"role": "assistant", "content": alice_text})
    messages.append({"role": "user", "content": user_input})
    return messages


def uses_chat_template(tokenizer) -> bool:
    """True if the tokenizer has a chat template (instruction-tuned models)."""
    return bool(getattr(tokenizer, "chat_template", None))


def render_prompt(tokenizer, messages: List[Dict[str, str]]) -> str:
    """Render messages as prompt text in the model's own chat format, or as a
    plain Human/AI transcript for models without one."""
    if uses_chat_template(tokenizer):
        try:
            return tokenizer.apply_chat_template(
                messages, tokenize=False, add_generation_prompt=True)
        except Exception:
            # Some templates reject a system message: fold it into the
            # first user message instead
            if messages and messages[0]["role"] == "system":
                system, rest = messages[0]["content"], [dict(m) for m in messages[1:]]
                rest[0]["content"] = f"{system}\n\n{rest[0]['content']}"
                return tokenizer.apply_chat_template(
                    rest, tokenize=False, add_generation_prompt=True)
            raise

    lines = []
    for message in messages:
        if message["role"] == "system":
            lines.append(message["content"] + "\n")
        elif message["role"] == "user":
            lines.append(f"{PLAIN_USER_LABEL}: {message['content']}")
        else:
            lines.append(f"{PLAIN_AI_LABEL}: {message['content']}")
    lines.append(f"{PLAIN_AI_LABEL}:")
    return "\n".join(lines)


def _encode(tokenizer, text: str) -> List[int]:
    # Chat templates already contain any special tokens the model needs
    return tokenizer(text, add_special_tokens=False)["input_ids"]


def context_window(model, tokenizer, configured_limit: Optional[int] = None) -> int:
    """The number of tokens the model can attend to, capped by the config."""
    limits = []
    model_config = getattr(model, "config", None)
    for name in ("max_position_embeddings", "n_positions", "max_sequence_length"):
        value = getattr(model_config, name, None)
        if isinstance(value, int) and value > 0:
            limits.append(value)
            break
    tokenizer_limit = getattr(tokenizer, "model_max_length", None)
    if isinstance(tokenizer_limit, int) and 0 < tokenizer_limit < _UNKNOWN_LENGTH:
        limits.append(tokenizer_limit)
    if configured_limit:
        limits.append(configured_limit)
    return min(limits) if limits else _FALLBACK_CONTEXT


def build_prompt_ids(tokenizer,
                     system_prompt: str,
                     history: Sequence[Tuple[str, str]],
                     user_input: str,
                     max_input_tokens: int) -> List[int]:
    """Token ids for the prompt, at most max_input_tokens long.

    The oldest exchanges are dropped first. If the system prompt and the new
    message alone are still too long, the start of the new message is cut so
    the system prompt and the end of the message are kept.
    """
    history = list(history)
    while True:
        ids = _encode(tokenizer, render_prompt(
            tokenizer, build_messages(system_prompt, history, user_input)))
        if len(ids) <= max_input_tokens or not history:
            break
        history.pop(0)

    if len(ids) <= max_input_tokens:
        return ids

    # Shorten the new message to whatever room the rest of the prompt leaves
    overhead = len(_encode(tokenizer, render_prompt(
        tokenizer, build_messages(system_prompt, [], "")))) + 1
    room = max(max_input_tokens - overhead, 1)
    user_ids = _encode(tokenizer, user_input)
    trimmed = tokenizer.decode(user_ids[-room:], skip_special_tokens=True)
    ids = _encode(tokenizer, render_prompt(
        tokenizer, build_messages(system_prompt, [], trimmed)))
    # Token boundaries can shift slightly when re-encoding: as a last resort
    # keep the end of the prompt, which holds the message and reply cue
    return ids[-max_input_tokens:]


def clean_response(tokenizer, text: str) -> str:
    """Tidy generated text. Plain-format models keep writing the next
    'Human:' turn, so cut at the first stop string for those."""
    text = text.strip()
    if not uses_chat_template(tokenizer):
        if text.startswith(f"{PLAIN_AI_LABEL}:"):
            text = text[len(PLAIN_AI_LABEL) + 1:].strip()
        for stop in PLAIN_STOP_STRINGS:
            if stop in text:
                text = text.split(stop)[0]
    return text.strip()


def dtype_kwargs(dtype) -> Dict:
    """from_pretrained() argument for the weight type: transformers 4.56+
    calls it `dtype` and warns about the older `torch_dtype` name."""
    try:
        import transformers
        major, minor = (int(p) for p in transformers.__version__.split(".")[:2])
        if (major, minor) >= (4, 56):
            return {"dtype": dtype}
    except (ImportError, ValueError):
        pass
    return {"torch_dtype": dtype}
