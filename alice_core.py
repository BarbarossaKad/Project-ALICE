# ALICE (Artificial Learning Intelligent Conversational Entity)
# Core System Implementation

import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import logging
import threading
import time
import uuid
from contextlib import closing
from functools import lru_cache
from datetime import datetime
from dataclasses import dataclass, asdict, fields, field
from typing import Dict, List, Optional, Tuple, Union
from enum import Enum
import os
import yaml

from alice_prompting import build_prompt_ids, clean_response, context_window, dtype_kwargs

# Configuration Management
class AIMode(Enum):
    """The built-in modes. Custom personas can add more, so modes are
    handled as plain strings elsewhere; AIMode values are accepted too."""
    ASSISTANT = "assistant"
    COMPANION = "companion"
    ROLEPLAY = "roleplay"
    DUNGEON_MASTER = "dungeon_master"
    STORYTELLER = "storyteller"

def mode_name(mode: Union[str, AIMode]) -> str:
    """Normalize an AIMode or a mode name like 'Dungeon Master' to 'dungeon_master'."""
    if isinstance(mode, AIMode):
        return mode.value
    return re.sub(r"[\s-]+", "_", str(mode).strip().lower())

class _ConfigLoader(yaml.SafeLoader):
    """Safe YAML loader that can also read config files written by older
    versions of ALICE, which saved the mode as a Python object tag."""

def _construct_legacy_mode(loader, node):
    return loader.construct_sequence(node)[0]

_ConfigLoader.add_constructor(
    'tag:yaml.org,2002:python/object/apply:alice_core.AIMode', _construct_legacy_mode)

# Hardware profiles
# Settings that differ on low-power hardware. A setting written in the config
# file always wins over the profile.
PROFILE_DEFAULTS = {
    "standard": {},
    "pi": {
        "max_context_length": 512,  # Shorter prompts are much faster on a Pi
        "max_tokens": 80,
        "history_turns": 2,
        "short_term_size": 5,
        "memory_retention_days": 7,
    },
}

@lru_cache(maxsize=1)
def is_raspberry_pi() -> bool:
    for path in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        try:
            with open(path, "rb") as f:
                if b"raspberry pi" in f.read().lower():
                    return True
        except OSError:
            pass
    return False

def resolve_profile(profile: str) -> str:
    """'auto' becomes 'pi' on a Raspberry Pi and 'standard' elsewhere"""
    profile = (profile or "auto").strip().lower()
    if profile == "auto":
        return "pi" if is_raspberry_pi() else "standard"
    if profile not in PROFILE_DEFAULTS:
        logging.getLogger('ALICE').warning(
            f"Unknown hardware_profile '{profile}'; using standard")
        return "standard"
    return profile

@dataclass
class AliceConfig:
    """Configuration for ALICE system"""
    current_mode: str = "assistant"
    max_context_length: int = 2048
    temperature: float = 0.7
    top_p: float = 0.9
    max_tokens: int = 200
    # Small instruction-tuned model that follows the persona prompts and runs on CPU
    model_name: str = "Qwen/Qwen2.5-0.5B-Instruct"
    history_turns: int = 6  # Past exchanges sent with each message
    short_term_size: int = 20  # Recent exchanges kept in memory per conversation
    safety_level: str = "moderate"  # strict, moderate, relaxed
    memory_retention_days: int = 30  # 0 keeps conversations forever
    log_conversations: bool = True
    learn_facts: bool = True  # Pick up facts like "my name is..." automatically
    user_name: str = "default"  # Whose memory the console uses
    personas_file: str = "personas/custom_personas.json"
    web_host: str = "0.0.0.0"  # 0.0.0.0 = reachable from your network; 127.0.0.1 = this computer only
    web_interface_port: int = 7860
    web_username: str = "alice"
    web_password: str = ""  # Set one to require a login for the web interface
    hardware_profile: str = "auto"  # auto, pi or standard
    
    def __post_init__(self):
        # The profile actually in use, e.g. "pi" when "auto" runs on a Pi
        self.profile = resolve_profile(self.hardware_profile)

    def save(self, path: str = "alice_config.yaml"):
        data = asdict(self)
        data['current_mode'] = mode_name(self.current_mode)
        with open(path, 'w') as f:
            yaml.safe_dump(data, f, sort_keys=False)

    @classmethod
    def load(cls, path: str = "alice_config.yaml", hardware_profile: Optional[str] = None):
        """Read the config file. Settings it doesn't give come from the
        hardware profile, then from the defaults above. hardware_profile
        overrides the file's own setting."""
        data = {}
        if os.path.exists(path):
            with open(path, 'r') as f:
                data = yaml.load(f, Loader=_ConfigLoader) or {}
        if hardware_profile:
            data['hardware_profile'] = hardware_profile

        # Ignore keys this version doesn't know about instead of crashing
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            logging.getLogger('ALICE').warning(
                f"Ignoring unknown config keys in {path}: {', '.join(unknown)}")
        data = {k: v for k, v in data.items() if k in known}

        # The mode is checked against the loaded personas when ALICE starts
        if 'current_mode' in data:
            data['current_mode'] = mode_name(data['current_mode'])
        
        profile = resolve_profile(data.get('hardware_profile', 'auto'))
        values = dict(PROFILE_DEFAULTS[profile])
        values.update(data)
        return cls(**values)

# Memory System
DEFAULT_USER = "default"

def normalize_user_id(name: Optional[str]) -> str:
    """Memory is stored per person, keyed by their name in lower case."""
    name = re.sub(r"\s+", " ", (name or "").strip().lower())[:40]
    return name or DEFAULT_USER

class MemoryManager:
    """Long-term memory: past conversations and learned facts, stored in
    SQLite and kept separately for each user."""

    def __init__(self, db_path: str = "alice_memory.db"):
        self.db_path = db_path
        self._init_database()

    def _connect(self):
        return closing(sqlite3.connect(self.db_path))

    @staticmethod
    def _columns(cursor, table: str) -> List[str]:
        return [row[1] for row in cursor.execute(f"PRAGMA table_info({table})")]

    def _init_database(self):
        """Create the tables, and upgrade databases from older versions"""
        with self._connect() as conn, conn:
            cursor = conn.cursor()

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT,
                    mode TEXT,
                    user_input TEXT,
                    alice_response TEXT,
                    context_data TEXT,
                    user_id TEXT NOT NULL DEFAULT 'default'
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS user_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT,
                    key TEXT,
                    value TEXT,
                    confidence REAL,
                    last_updated TEXT,
                    user_id TEXT NOT NULL DEFAULT 'default'
                )
            ''')

            # The old Pi edition's database has no context_data column
            if "context_data" not in self._columns(cursor, "conversations"):
                cursor.execute("ALTER TABLE conversations ADD COLUMN context_data TEXT")
            
            # Older databases have no user_id: their rows become the default user's
            for table in ("conversations", "user_facts"):
                if "user_id" not in self._columns(cursor, table):
                    cursor.execute(f"ALTER TABLE {table} ADD COLUMN "
                                   f"user_id TEXT NOT NULL DEFAULT 'default'")

            # One row per (user, category, key) so storing a fact updates it.
            # Remove duplicates left by older versions, keeping the newest.
            cursor.execute('DROP INDEX IF EXISTS idx_user_facts_category_key')
            cursor.execute('''
                DELETE FROM user_facts WHERE id NOT IN (
                    SELECT MAX(id) FROM user_facts GROUP BY user_id, category, key
                )
            ''')
            cursor.execute('''
                CREATE UNIQUE INDEX IF NOT EXISTS idx_user_facts_user_category_key
                ON user_facts (user_id, category, key)
            ''')
            cursor.execute('''
                CREATE INDEX IF NOT EXISTS idx_conversations_user_mode
                ON conversations (user_id, mode, id)
            ''')

            # Accounts: a password protects a user's memory in the web interface
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    display_name TEXT,
                    password_hash TEXT NOT NULL,
                    created TEXT,
                    last_login TEXT
                )
            ''')

            # Kept for compatibility with existing databases; not used yet
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS persona_data (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    mode TEXT,
                    personality_traits TEXT,
                    conversation_style TEXT,
                    preferences TEXT,
                    last_updated TEXT
                )
            ''')

    def save_conversation(self, user_id: str, mode: str, user_input: str,
                          alice_response: str, context_data: Dict = None):
        """Save one exchange to long-term memory"""
        with self._connect() as conn, conn:
            conn.execute('''
                INSERT INTO conversations
                    (timestamp, mode, user_input, alice_response, context_data, user_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (datetime.now().isoformat(), mode_name(mode), user_input,
                  alice_response, json.dumps(context_data or {}), user_id))

    def recent_conversations(self, user_id: str, mode: str, limit: int = 5) -> List[Dict]:
        """A user's most recent exchanges in one mode, oldest first"""
        if limit <= 0:
            return []
        with self._connect() as conn:
            rows = conn.execute('''
                SELECT user_input, alice_response FROM conversations
                WHERE user_id = ? AND mode = ? ORDER BY id DESC LIMIT ?
            ''', (user_id, mode_name(mode), limit)).fetchall()
        return [{'user': r[0], 'alice': r[1]} for r in reversed(rows)]

    def cleanup_old_conversations(self, days: int) -> int:
        """Delete conversations older than the given number of days"""
        if days <= 0:
            return 0
        with self._connect() as conn, conn:
            cursor = conn.execute('''
                DELETE FROM conversations
                WHERE datetime(timestamp) < datetime('now', 'localtime', '-' || ? || ' days')
            ''', (days,))
            return cursor.rowcount

    def store_user_fact(self, user_id: str, category: str, key: str, value: str,
                        confidence: float = 1.0):
        """Store, or update, something learned about the user"""
        with self._connect() as conn, conn:
            conn.execute('''
                INSERT OR REPLACE INTO user_facts
                    (user_id, category, key, value, confidence, last_updated)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (user_id, category, key, value, confidence, datetime.now().isoformat()))

    def get_user_facts(self, user_id: str, limit: int = 50) -> List[Dict]:
        """A user's stored facts, most recently updated first"""
        with self._connect() as conn:
            rows = conn.execute('''
                SELECT category, key, value, confidence FROM user_facts
                WHERE user_id = ? ORDER BY last_updated DESC LIMIT ?
            ''', (user_id, limit)).fetchall()
        return [{'category': r[0], 'key': r[1], 'value': r[2], 'confidence': r[3]}
                for r in rows]

    def forget_user_fact(self, user_id: str, key: str) -> int:
        """Delete a user's facts with this key; returns how many were removed"""
        with self._connect() as conn, conn:
            return conn.execute('DELETE FROM user_facts WHERE user_id = ? AND key = ?',
                                (user_id, key)).rowcount

    # Accounts
    def account_exists(self, user_id: str) -> bool:
        with self._connect() as conn:
            return conn.execute('SELECT 1 FROM users WHERE user_id = ?',
                                (user_id,)).fetchone() is not None

    def display_name(self, user_id: str) -> Optional[str]:
        """The name as the person typed it when the account was created"""
        with self._connect() as conn:
            row = conn.execute('SELECT display_name FROM users WHERE user_id = ?',
                               (user_id,)).fetchone()
        return row[0] if row else None
    
    def has_memory(self, user_id: str) -> bool:
        """Whether anything is stored for this user yet"""
        with self._connect() as conn:
            return any(conn.execute(f'SELECT 1 FROM {table} WHERE user_id = ? LIMIT 1',
                                    (user_id,)).fetchone()
                       for table in ('conversations', 'user_facts'))

    def create_account(self, user_id: str, display_name: str, password: str) -> bool:
        """Create an account; False if the name is already taken"""
        try:
            with self._connect() as conn, conn:
                conn.execute('''
                    INSERT INTO users (user_id, display_name, password_hash, created)
                    VALUES (?, ?, ?, ?)
                ''', (user_id, display_name, hash_password(password),
                      datetime.now().isoformat()))
            return True
        except sqlite3.IntegrityError:
            return False

    def check_password(self, user_id: str, password: str) -> bool:
        with self._connect() as conn:
            row = conn.execute('SELECT password_hash FROM users WHERE user_id = ?',
                               (user_id,)).fetchone()
        if row is None:
            # Take as long as a real check, so timing doesn't reveal which
            # names have accounts
            verify_password(password, _DUMMY_HASH)
            return False
        if not verify_password(password, row[0]):
            return False
        with self._connect() as conn, conn:
            conn.execute('UPDATE users SET last_login = ? WHERE user_id = ?',
                         (datetime.now().isoformat(), user_id))
        return True

    def set_password(self, user_id: str, password: str) -> bool:
        """Change an existing account's password; False if there's no account"""
        with self._connect() as conn, conn:
            return conn.execute('UPDATE users SET password_hash = ? WHERE user_id = ?',
                                (hash_password(password), user_id)).rowcount > 0

    def delete_account(self, user_id: str) -> bool:
        """Remove the account (its password); the user's memory is kept"""
        with self._connect() as conn, conn:
            return conn.execute('DELETE FROM users WHERE user_id = ?',
                                (user_id,)).rowcount > 0

    def list_accounts(self) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute('SELECT user_id, display_name, created, last_login '
                                'FROM users ORDER BY user_id').fetchall()
        return [{'user_id': r[0], 'display_name': r[1], 'created': r[2], 'last_login': r[3]}
                for r in rows]

# Passwords
# PBKDF2 is in Python's standard library on every platform, including the
# Pi. It is deliberately slow (a fraction of a second per login on a Pi 4)
# so stolen hashes are hard to crack.
PASSWORD_ITERATIONS = 200_000
MIN_PASSWORD_LENGTH = 6

def hash_password(password: str, iterations: int = PASSWORD_ITERATIONS) -> str:
    """Salted hash, stored as pbkdf2_sha256$iterations$salt$hash"""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"

def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt, expected = stored.split('$')
        if algorithm != 'pbkdf2_sha256':
            return False
        digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'),
                                     bytes.fromhex(salt), int(iterations))
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, AttributeError):
        return False

_DUMMY_HASH = hash_password(secrets.token_hex(8))

# Fact learning
_STOP = r"(?=[.,!?;\n]|\s+(?:and|but|because|so|though)\b|$)"
_NOT_A_NAME = {"not", "a", "an", "the", "just", "really", "very", "so", "here",
               "sorry", "fine", "good", "ok", "okay", "tired", "busy", "back"}

FACT_PATTERNS = [
    # (regex, category, key or None to take it from the match, value group)
    (re.compile(r"\b(?:my name is|call me|i'm called|i am called)\s+([a-z][\w'-]{0,30})", re.I),
     "profile", "name", 1),
    (re.compile(r"\bi live in\s+(.{2,40}?)" + _STOP, re.I), "profile", "location", 1),
    (re.compile(r"\bi(?:'m| am) from\s+(.{2,40}?)" + _STOP, re.I), "profile", "hometown", 1),
    (re.compile(r"\bi(?:'m| am)\s+(\d{1,3})\s+years?\s+old\b", re.I), "profile", "age", 1),
    (re.compile(r"\bmy birthday is\s+(.{3,30}?)" + _STOP, re.I), "profile", "birthday", 1),
    (re.compile(r"\bi work as (?:an? )?\s*(.{2,40}?)" + _STOP, re.I), "profile", "job", 1),
    (re.compile(r"\bmy favou?rite\s+([a-z][a-z ]{1,20}?)\s+is\s+(.{1,40}?)" + _STOP, re.I),
     "preferences", None, 2),
]

def extract_facts(text: str) -> List[Tuple[str, str, str]]:
    """Find simple statements about the user, like "my name is Sam" or
    "my favorite color is green". Returns (category, key, value) tuples."""
    facts = []
    for pattern, category, key, group in FACT_PATTERNS:
        for match in pattern.finditer(text):
            value = match.group(group).strip(" '\"")
            if not value:
                continue
            if key == "name":
                if value.lower() in _NOT_A_NAME:
                    continue
                value = value[0].upper() + value[1:]
            fact_key = key or "favorite_" + re.sub(r"\s+", "_", match.group(1).strip().lower())
            facts.append((category, fact_key, value))
    return facts

# Persona System
DEFAULT_PERSONAS = {
    'assistant': {
        'name': 'ALICE Assistant',
        'personality': 'Professional, helpful, and informative. Focuses on practical assistance.',
        'style': 'Clear, concise, and organized responses. Uses bullet points when appropriate.',
        'restrictions': ['Keep responses PG-13', 'Focus on factual information', 'Avoid controversial topics'],
        'greeting': "Hello! I'm ALICE in Assistant mode. How can I help you today?"
    },
    'companion': {
        'name': 'ALICE Companion',
        'personality': 'Friendly, conversational, and empathetic. More casual and personal.',
        'style': 'Natural, flowing conversation. Uses humor and shows interest in user\'s life.',
        'restrictions': ['Respect user boundaries', 'Be supportive and understanding'],
        'greeting': "Hey there! I'm ALICE in Companion mode. What's on your mind?"
    },
    'roleplay': {
        'name': 'ALICE Roleplay',
        'personality': 'Adaptable, creative, and immersive. Becomes characters as needed.',
        'style': 'Descriptive, engaging, and character-appropriate responses.',
        'restrictions': ['Follow established character rules', 'Maintain narrative consistency'],
        'greeting': "Greetings! I'm ALICE in Roleplay mode. What character or scenario shall we explore?"
    },
    'dungeon_master': {
        'name': 'ALICE DM',
        'personality': 'Creative storyteller, fair but challenging game master.',
        'style': 'Descriptive narration, clear rule explanations, engaging scenarios.',
        'restrictions': ['Follow game rules fairly', 'Create balanced challenges'],
        'greeting': "Welcome, adventurer! I'm ALICE, your Dungeon Master. Ready to begin your quest?"
    },
    'storyteller': {
        'name': 'ALICE Storyteller',
        'personality': 'Imaginative, dramatic, and engaging narrator.',
        'style': 'Rich descriptions, compelling narratives, emotional depth.',
        'restrictions': ['Maintain story coherence', 'Engage audience appropriately'],
        'greeting': "Once upon a time... I'm ALICE in Storyteller mode. What tale shall we weave together?"
    }
}

class PersonaManager:
    """Manages the AI personalities: the built-in modes, plus any added or
    changed in the custom personas JSON file."""

    def __init__(self, personas_file: Optional[str] = None):
        self.logger = logging.getLogger('ALICE')
        self.personas = {name: dict(p) for name, p in DEFAULT_PERSONAS.items()}
        if personas_file:
            self.load_custom_personas(personas_file)

    def load_custom_personas(self, path: str) -> List[str]:
        """Add or override personas from a JSON file shaped like
        {"teacher": {"name": ..., "personality": ..., "style": ...,
        "restrictions": [...], "greeting": ...}}. Returns the modes loaded."""
        if not os.path.exists(path):
            return []
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            self.logger.warning(f"Could not read custom personas from {path}: {e}")
            return []
        if not isinstance(data, dict):
            self.logger.warning(f"{path} should contain an object of personas; ignoring it")
            return []

        loaded = []
        for raw_name, spec in data.items():
            if not isinstance(spec, dict):
                self.logger.warning(f"Persona '{raw_name}' in {path} is not an object; skipped")
                continue
            mode = mode_name(raw_name)
            title = raw_name.replace('_', ' ').title()
            persona = dict(self.personas.get(mode, {
                'name': f"ALICE {title}",
                'personality': 'Helpful and friendly.',
                'style': 'Natural and clear.',
                'restrictions': [],
                'greeting': f"Hi! I'm ALICE in {title} mode.",
            }))
            for key in ('name', 'personality', 'style', 'greeting'):
                if isinstance(spec.get(key), str) and spec[key].strip():
                    persona[key] = spec[key].strip()
            if isinstance(spec.get('restrictions'), list):
                persona['restrictions'] = [str(r) for r in spec['restrictions']]
            self.personas[mode] = persona
            loaded.append(mode)

        if loaded:
            self.logger.info(f"Loaded custom personas: {', '.join(loaded)}")
        return loaded

    def mode_names(self) -> List[str]:
        return list(self.personas)

    def has_mode(self, mode: Union[str, AIMode]) -> bool:
        return mode_name(mode) in self.personas

    def get_persona(self, mode: Union[str, AIMode]) -> Dict:
        """Get persona configuration for specified mode"""
        return self.personas.get(mode_name(mode), self.personas['assistant'])

    def get_system_prompt(self, mode: Union[str, AIMode], facts: Optional[List[Dict]] = None) -> str:
        """Generate the system prompt for a mode, including what ALICE
        knows about the user"""
        persona = self.get_persona(mode)
        restrictions = "\n".join(f"- {r}" for r in persona['restrictions']) or "- None"

        prompt = f"""You are {persona['name']}.

Personality: {persona['personality']}

Communication Style: {persona['style']}

Restrictions:
{restrictions}

Remember to stay in character for this mode while being helpful and engaging."""

        if facts:
            known = "\n".join(f"- {f['key'].replace('_', ' ')}: {f['value']}" for f in facts)
            prompt += ("\n\nWhat you know about the user (use it naturally when relevant, "
                       f"don't list it back to them):\n{known}")
        return prompt

# Replies starting with these are errors, not conversation, so they
# aren't saved to memory or sent back to the model as history
MODEL_ERROR_PREFIXES = ("No AI model is loaded.", "Error generating response:")

# Model Interface (Abstract base for different model backends)
class ModelInterface:
    """Abstract interface for different AI models"""
    
    def __init__(self, config: AliceConfig):
        self.config = config
    
    def generate_response(self, prompt: str, system_prompt: str = "",
                          history: Optional[List[tuple]] = None) -> str:
        """Generate a reply to prompt. history holds earlier
        (user message, ALICE reply) pairs, oldest first."""
        raise NotImplementedError
    
    def load_model(self):
        """Load the model into memory"""
        raise NotImplementedError
    
    def unload_model(self):
        """Unload model to free memory"""
        raise NotImplementedError

# Hugging Face Transformers Implementation
try:
    from transformers import AutoTokenizer, AutoModelForCausalLM, pipeline
    import torch
    
    class HuggingFaceModel(ModelInterface):
        """Hugging Face transformers model implementation"""
        
        def __init__(self, config: AliceConfig):
            super().__init__(config)
            self.tokenizer = None
            self.model = None
            self.pipeline = None
            self.loaded_model_name = None
            self.device = "cuda" if torch.cuda.is_available() else "cpu"
            
        def load_model(self):
            """Load HuggingFace model"""
            try:
                print(f"Loading model {self.config.model_name} on {self.device}...")
                self.tokenizer = AutoTokenizer.from_pretrained(self.config.model_name)
                low_memory = getattr(self.config, 'profile', 'standard') == "pi"
                if low_memory:
                    print("Raspberry Pi profile: loading may take 30-60 seconds...")
                self.model = AutoModelForCausalLM.from_pretrained(
                    self.config.model_name,
                    **dtype_kwargs(torch.float16 if self.device == "cuda" else torch.float32),
                    device_map="auto" if self.device == "cuda" else None,
                    # Load weights one at a time instead of keeping two copies in RAM
                    low_cpu_mem_usage=low_memory or self.device == "cuda"
                )
                
                # Add padding token if it doesn't exist
                if self.tokenizer.pad_token is None:
                    self.tokenizer.pad_token = self.tokenizer.eos_token
                
                print("Model loaded successfully!")
                
                self.loaded_model_name = self.config.model_name
                
            except Exception as e:
                print(f"Error loading model {self.config.model_name}: {e}")
                # Fall back to a small model. The config keeps the chosen
                # model, so /save doesn't replace it with the fallback.
                try:
                    self.tokenizer = AutoTokenizer.from_pretrained("gpt2")
                    self.model = AutoModelForCausalLM.from_pretrained("gpt2")
                    self.tokenizer.pad_token = self.tokenizer.eos_token
                    self.loaded_model_name = "gpt2"
                    print("Loaded fallback GPT-2 model")
                except Exception as fallback_error:
                    self.model = self.tokenizer = None
                    self.loaded_model_name = None
                    print(f"Could not load the fallback model either: {fallback_error}")
                    print("ALICE will reply with an error until a model can be loaded. "
                          "The first start needs an internet connection to download the model.")
        
        def generate_response(self, prompt: str, system_prompt: str = "",
                              history: Optional[List[tuple]] = None) -> str:
            """Generate response using the loaded model"""
            if not self.model or not self.tokenizer:
                return (MODEL_ERROR_PREFIXES[0] + " Check the console for the error; the "
                        "first start needs an internet connection to download the model.")
            
            try:
                # Leave room in the context window for the reply itself
                window = context_window(self.model, self.tokenizer,
                                        self.config.max_context_length)
                max_input = max(window - self.config.max_tokens, 16)
                prompt_ids = build_prompt_ids(
                    self.tokenizer, system_prompt, history or [], prompt, max_input)
                
                input_ids = torch.tensor([prompt_ids], device=self.model.device)
                attention_mask = torch.ones_like(input_ids)
                
                with torch.no_grad():
                    outputs = self.model.generate(
                        input_ids,
                        attention_mask=attention_mask,
                        max_new_tokens=self.config.max_tokens,
                        temperature=self.config.temperature,
                        top_p=self.config.top_p,
                        do_sample=True,
                        pad_token_id=self.tokenizer.pad_token_id,
                        repetition_penalty=1.1
                    )
                
                # Decode only the newly generated tokens, not the prompt
                new_tokens = outputs[0][input_ids.shape[1]:]
                response = self.tokenizer.decode(new_tokens, skip_special_tokens=True)
                response = clean_response(self.tokenizer, response)
                
                return response if response else "I'm not sure how to respond to that."
                
            except Exception as e:
                return f"{MODEL_ERROR_PREFIXES[1]} {str(e)}"
        
        def unload_model(self):
            """Unload model to free memory"""
            self.model = None
            self.tokenizer = None
            self.loaded_model_name = None
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

except ImportError:
    print("Transformers not available. Using mock model.")
    
    class HuggingFaceModel(ModelInterface):
        """Mock implementation when transformers isn't available"""
        
        def load_model(self):
            print("Mock model loaded (transformers not installed)")
        
        def generate_response(self, prompt: str, system_prompt: str = "",
                              history: Optional[List[tuple]] = None) -> str:
            return f"Mock response to: {prompt} (Install transformers library for real AI responses)"
        
        def unload_model(self):
            pass

# Commands web visitors can't use: they affect the whole system or other users
CONSOLE_ONLY_COMMANDS = ('/save', '/quit', '/accounts', '/setpassword', '/deleteaccount',
                         '/cleanup')

# Conversation sessions
@dataclass
class Session:
    """One person's conversation: who they are, which mode they're in, and
    their recent exchanges. The console has one; the web interface gives
    each browser tab its own, so visitors don't share modes or context."""
    user_id: str = DEFAULT_USER
    mode: str = "assistant"
    short_term: List[Dict] = field(default_factory=list)
    max_short_term: int = 20
    # The console can stop ALICE and save the config; web visitors can't
    can_control_system: bool = True
    # Temporary guests have nothing to remember between visits
    remember: bool = True

    def add_exchange(self, user_input: str, alice_response: str, mode: Optional[str] = None):
        self.short_term.append({
            'timestamp': datetime.now().isoformat(),
            'user_input': user_input,
            'alice_response': alice_response,
            'mode': mode or self.mode,
        })
        if len(self.short_term) > self.max_short_term:
            self.short_term.pop(0)

    def exchanges_in_mode(self, mode: str) -> List[Dict]:
        return [e for e in self.short_term if e['mode'] == mode]

# Core ALICE System
class ALICE:
    """Main ALICE system coordinator. The model, personas and database are
    shared; conversation state lives in Session objects."""

    def __init__(self, config_path: str = "alice_config.yaml", db_path: str = "alice_memory.db",
                 hardware_profile: Optional[str] = None, log_path: str = "alice.log"):
        # Set up logging first so config and persona warnings are shown
        self.logger = self._setup_logging(log_path)
        
        self.config_path = config_path
        self.config = AliceConfig.load(config_path, hardware_profile)
        if self.config.profile != "standard":
            self.logger.info(f"Using the {self.config.profile} hardware profile")
        self.memory = MemoryManager(db_path)
        self.persona_manager = PersonaManager(self.config.personas_file)
        self.model = HuggingFaceModel(self.config)

        if not self.persona_manager.has_mode(self.config.current_mode):
            self.logger.warning(f"Unknown mode '{self.config.current_mode}' in config; "
                                f"using assistant")
            self.config.current_mode = "assistant"

        # One model, possibly many web visitors: generate one reply at a time
        self._generate_lock = threading.Lock()
        # Failed web logins per name, to slow down password guessing
        self._login_failures: Dict[str, Tuple[int, float]] = {}
        self._accounts_lock = threading.Lock()
        self.is_running = False

        # The console's conversation
        self.session = self.new_session(self.config.user_name)

        self.logger.info("ALICE system initialized")

    @property
    def current_mode(self) -> str:
        """The console session's mode"""
        return self.session.mode

    def _setup_logging(self, log_path: str = "alice.log") -> logging.Logger:
        """Set up logging system"""
        logger = logging.getLogger('ALICE')
        logger.setLevel(logging.INFO)

        # Creating ALICE more than once (e.g. in the web UI) must not add
        # another set of handlers, or every log line gets printed repeatedly
        if logger.handlers:
            return logger

        formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
        for handler in (logging.FileHandler(log_path), logging.StreamHandler()):
            handler.setLevel(logging.INFO)
            handler.setFormatter(formatter)
            logger.addHandler(handler)

        return logger

    # Sessions
    def new_session(self, user_name: Optional[str] = None, mode: Optional[str] = None,
                    can_control_system: bool = True) -> Session:
        """Start a conversation for a user. With no name, a temporary guest
        is created whose conversations aren't carried over to later visits."""
        if user_name is None:
            user_id, remember = f"guest-{uuid.uuid4().hex[:8]}", False
        else:
            user_id, remember = normalize_user_id(user_name), True
        session = Session(user_id=user_id, mode=mode_name(mode or self.config.current_mode),
                          can_control_system=can_control_system, remember=remember,
                          max_short_term=max(self.config.short_term_size, self.config.history_turns, 1))
        self._load_history(session)
        return session

    def _load_history(self, session: Session):
        """Pick up where this user left off last time in this mode"""
        if not session.remember or session.exchanges_in_mode(session.mode):
            return
        for row in self.memory.recent_conversations(
                session.user_id, session.mode, self.config.history_turns):
            session.add_exchange(row['user'], row['alice'])

    # Accounts (web interface)
    MAX_LOGIN_FAILURES = 5
    LOCKOUT_SECONDS = 300
    
    def _reserved_name(self, user_id: str) -> bool:
        """Names web visitors can't use: the console's own memory and the
        ids given to temporary guests"""
        return (user_id in (DEFAULT_USER, normalize_user_id(self.config.user_name))
                or user_id.startswith("guest-"))
    
    def _locked_out(self, user_id: str) -> int:
        """Seconds left before this name may try to log in again"""
        failures, last = self._login_failures.get(user_id, (0, 0.0))
        if failures < self.MAX_LOGIN_FAILURES:
            return 0
        return max(0, int(last + self.LOCKOUT_SECONDS - time.time()))
    
    def _record_login(self, user_id: str, success: bool):
        with self._accounts_lock:
            if success:
                self._login_failures.pop(user_id, None)
            else:
                failures, _ = self._login_failures.get(user_id, (0, 0.0))
                self._login_failures[user_id] = (failures + 1, time.time())
    
    def _password_problem(self, password: str) -> Optional[str]:
        if not password or len(password) < MIN_PASSWORD_LENGTH:
            return f"Passwords need at least {MIN_PASSWORD_LENGTH} characters."
        return None
    
    def create_account(self, name: str, password: str, mode: Optional[str] = None
                       ) -> Tuple[Optional[Session], str]:
        """Create an account and log in. Returns (session, message); the
        session is None if the account couldn't be created."""
        user_id = normalize_user_id(name)
        if not name or not name.strip():
            return None, "Please enter a name."
        if self._reserved_name(user_id):
            return None, "That name is reserved. Please choose another."
        problem = self._password_problem(password)
        if problem:
            return None, problem
        if self.memory.account_exists(user_id):
            return None, "That name already has an account. Log in instead."
        if self.memory.has_memory(user_id):
            # Don't let a stranger take over memories saved before accounts existed
            return None, ("ALICE already has memories saved for that name. Ask whoever "
                          "runs ALICE to set your password from the console with "
                          f"/setpassword {user_id} <password>.")
        if not self.memory.create_account(user_id, name.strip(), password):
            return None, "That name already has an account. Log in instead."
        self.logger.info(f"Account created: {user_id}")
        session = self.new_session(name, mode=mode, can_control_system=False)
        session.display_name = name.strip()
        return session, f"Account created. Welcome, {name.strip()}!"
    
    def login(self, name: str, password: str, mode: Optional[str] = None
              ) -> Tuple[Optional[Session], str]:
        """Log in to an account. Returns (session, message); the session is
        None if the name or password is wrong."""
        user_id = normalize_user_id(name)
        if not name or not name.strip() or not password:
            return None, "Please enter your name and password."
        wait = self._locked_out(user_id)
        if wait:
            return None, f"Too many wrong passwords. Try again in {wait // 60 + 1} minute(s)."
        if self._reserved_name(user_id) or not self.memory.check_password(user_id, password):
            self._record_login(user_id, False)
            self.logger.warning(f"Failed login for '{user_id}'")
            # The same message either way, so it doesn't reveal which names exist
            return None, "Wrong name or password."
        self._record_login(user_id, True)
        self.logger.info(f"Logged in: {user_id}")
        session = self.new_session(name, mode=mode, can_control_system=False)
        session.display_name = self.memory.display_name(user_id) or name.strip()
        return session, f"Welcome back, {session.display_name}!"
    
    def change_password(self, session: Session, current: str, new: str) -> str:
        if not session.remember or not self.memory.account_exists(session.user_id):
            return "Log in first to change your password."
        if not self.memory.check_password(session.user_id, current or ""):
            return "Your current password is wrong."
        problem = self._password_problem(new)
        if problem:
            return problem
        self.memory.set_password(session.user_id, new)
        self.logger.info(f"Password changed: {session.user_id}")
        return "Password changed."
    
    def _model_description(self) -> str:
        loaded = getattr(self.model, 'loaded_model_name', self.config.model_name)
        if loaded is None:
            return f"{self.config.model_name} (not loaded)"
        if loaded != self.config.model_name:
            return f"{loaded} (fallback; {self.config.model_name} failed to load)"
        return loaded
    
    @staticmethod
    def _hardware_status() -> str:
        """CPU temperature and RAM use, where the system reports them"""
        lines = []
        try:
            with open('/sys/class/thermal/thermal_zone0/temp') as f:
                lines.append(f"CPU Temp: {int(f.read()) / 1000:.1f}°C")
        except (OSError, ValueError):
            pass
        try:
            import psutil
            lines.append(f"RAM: {psutil.virtual_memory().percent:.1f}% used")
        except ImportError:
            pass
        return "".join("\n" + line for line in lines)
    
    def greeting(self, session: Optional[Session] = None) -> str:
        session = session or self.session
        return self.persona_manager.get_persona(session.mode)['greeting']

    # Lifecycle
    def start(self):
        """Start ALICE system"""
        self.logger.info("Starting ALICE system...")
        self.is_running = True

        removed = self.memory.cleanup_old_conversations(self.config.memory_retention_days)
        if removed:
            self.logger.info(f"Removed {removed} conversations older than "
                             f"{self.config.memory_retention_days} days")

        self.model.load_model()

        print(f"\n{self.greeting()}\n")
        self.logger.info(f"ALICE started in {self.current_mode} mode")

    def stop(self):
        """Stop ALICE system"""
        self.logger.info("Stopping ALICE system...")
        self.is_running = False
        self.model.unload_model()
        self.logger.info("ALICE stopped")

    def switch_mode(self, new_mode: Union[str, AIMode], session: Optional[Session] = None) -> str:
        """Switch a conversation to a different AI mode"""
        session = session or self.session
        new_mode = mode_name(new_mode)
        if not self.persona_manager.has_mode(new_mode):
            return (f"Unknown mode: {new_mode}. Available modes: "
                    f"{', '.join(self.persona_manager.mode_names())}")
        if new_mode == session.mode:
            return f"Already in {new_mode} mode."

        old_mode, session.mode = session.mode, new_mode
        if session is self.session:
            self.config.current_mode = new_mode
        self._load_history(session)

        persona = self.persona_manager.get_persona(new_mode)
        self.logger.info(f"{session.user_id}: switched from {old_mode} to {new_mode} mode")
        return f"Switched to {persona['name']} mode.\n{persona['greeting']}"

    # Conversation
    def learn_from(self, user_input: str, session: Session) -> List[Tuple[str, str, str]]:
        """Store facts the user mentioned about themselves"""
        if not (self.config.learn_facts and session.remember):
            return []
        facts = extract_facts(user_input)
        for category, key, value in facts:
            self.memory.store_user_fact(session.user_id, category, key, value, confidence=0.8)
        if facts:
            self.logger.info(f"{session.user_id}: learned {', '.join(k for _, k, _ in facts)}")
        return facts

    def process_input(self, user_input: str, session: Optional[Session] = None) -> str:
        """Process user input and generate response"""
        session = session or self.session
        if not self.is_running:
            return "ALICE system is not running. Please start the system first."

        # Check for system commands
        if user_input.strip().startswith('/'):
            return self._handle_system_command(user_input.strip(), session)

        self.learn_from(user_input, session)
        facts = self.memory.get_user_facts(session.user_id, limit=20) if session.remember else []
        system_prompt = self.persona_manager.get_system_prompt(session.mode, facts)

        # Recent exchanges in this mode, passed as separate chat turns, so a
        # story doesn't leak into Assistant mode
        turns = self.config.history_turns
        recent = session.exchanges_in_mode(session.mode)[-turns:] if turns > 0 else []
        history = [(e['user_input'], e['alice_response']) for e in recent]

        mode = session.mode
        with self._generate_lock:
            response = self.model.generate_response(user_input, system_prompt, history)

        if response.startswith(MODEL_ERROR_PREFIXES):
            return response
        
        session.add_exchange(user_input, response, mode)
        if self.config.log_conversations:
            self.memory.save_conversation(session.user_id, mode, user_input, response)

        self.logger.info(f"{session.user_id}: processed input in {mode} mode")
        return response

    def _handle_system_command(self, command: str, session: Session) -> str:
        """Handle system commands"""
        cmd, _, arg = command.partition(' ')
        cmd, arg = cmd.lower(), arg.strip()

        if cmd == '/help':
            lines = ["ALICE System Commands:",
                     "/help - Show this help message",
                     "/mode <mode_name> - Switch AI mode",
                     "/modes - List available modes",
                     "/status - Show system status",
                     "/memory - Show recent conversation",
                     "/facts - Show what ALICE remembers about you",
                     "/remember <thing>: <value> - Tell ALICE something to remember",
                     "/forget <thing> - Make ALICE forget something",
                     "/config - Show current configuration"]
            if session.can_control_system:
                lines += ["/cleanup - Delete conversations older than memory_retention_days",
                          "/accounts - List web accounts",
                          "/setpassword <name> <password> - Create an account or reset its password",
                          "/deleteaccount <name> - Remove an account (its memories are kept)",
                          "/save - Save current configuration",
                          "/quit - Exit ALICE system"]
            return "\n".join(lines)

        elif cmd == '/mode':
            if not arg:
                return f"Current mode: {session.mode}. Usage: /mode <mode_name>"
            return self.switch_mode(arg, session)

        elif cmd == '/modes':
            return "Available modes:\n" + "\n".join(
                f"- {name}{' (current)' if name == session.mode else ''}: "
                f"{self.persona_manager.personas[name]['name']}"
                for name in self.persona_manager.mode_names())

        elif cmd == '/status':
            return f"""ALICE System Status:
User: {session.user_id}
Current Mode: {session.mode}
Model: {self._model_description()}
Recent exchanges: {len(session.short_term)}
Remembered facts: {len(self.memory.get_user_facts(session.user_id)) if session.remember else 0}
Hardware profile: {self.config.profile}{self._hardware_status()}
Running: {self.is_running}
Temperature: {self.config.temperature}
Max Tokens: {self.config.max_tokens}"""

        elif cmd == '/memory':
            if not session.short_term:
                return "No recent memory available."
            output = "Recent Memory:\n"
            for i, entry in enumerate(session.short_term[-5:], 1):
                output += f"{i}. [{entry['mode']}] Human: {entry['user_input'][:50]}...\n"
                output += f"   ALICE: {entry['alice_response'][:50]}...\n\n"
            return output

        elif cmd == '/facts':
            if not session.remember:
                return ("You're a guest, so nothing is remembered. Log in or create an "
                        "account to have ALICE remember you.")
            facts = self.memory.get_user_facts(session.user_id)
            if not facts:
                return ("I don't know anything about you yet. Tell me, or use "
                        "/remember <thing>: <value>")
            return "What I remember about you:\n" + "\n".join(
                f"- {f['key'].replace('_', ' ')}: {f['value']}" for f in facts)

        elif cmd == '/remember':
            if not session.remember:
                return "You're a guest, so nothing is remembered. Log in or create an account first."
            key, sep, value = arg.partition(':')
            if not sep:
                key, sep, value = arg.partition('=')
            key, value = mode_name(key), value.strip()
            if not key or not value:
                return "Usage: /remember <thing>: <value>   e.g. /remember favorite food: pizza"
            self.memory.store_user_fact(session.user_id, "user_provided", key, value)
            return f"Got it, I'll remember your {key.replace('_', ' ')} is {value}."

        elif cmd == '/forget':
            if not arg:
                return "Usage: /forget <thing>   e.g. /forget favorite food"
            key = mode_name(arg)
            if self.memory.forget_user_fact(session.user_id, key):
                return f"Okay, I've forgotten your {key.replace('_', ' ')}."
            return f"I don't have anything remembered as '{arg}'. Use /facts to see what I know."

        elif cmd == '/config':
            return f"""Current Configuration:
Mode: {self.config.current_mode}
Model: {self.config.model_name}
Temperature: {self.config.temperature}
Max Tokens: {self.config.max_tokens}
History Turns: {self.config.history_turns}
Hardware Profile: {self.config.hardware_profile} (using {self.config.profile})
Safety Level: {self.config.safety_level}
Memory Retention: {self.config.memory_retention_days} days
Log Conversations: {self.config.log_conversations}
Learn Facts: {self.config.learn_facts}"""

        elif cmd in CONSOLE_ONLY_COMMANDS and not session.can_control_system:
            return f"{cmd} is only available from the console."

        elif cmd == '/cleanup':
            days = self.config.memory_retention_days
            if days <= 0:
                return "memory_retention_days is 0, so conversations are kept forever."
            removed = self.memory.cleanup_old_conversations(days)
            return f"Removed {removed} conversation(s) older than {days} days."
        
        elif cmd == '/accounts':
            accounts = self.memory.list_accounts()
            if not accounts:
                return "No web accounts yet."
            return "Web accounts:\n" + "\n".join(
                f"- {a['user_id']} (last login: {(a['last_login'] or 'never')[:16].replace('T', ' ')})"
                for a in accounts)

        elif cmd == '/setpassword':
            name, _, password = arg.rpartition(' ')
            user_id = normalize_user_id(name)
            if not name.strip() or not password:
                return "Usage: /setpassword <name> <password>"
            if self._reserved_name(user_id):
                return "That name is reserved for the console or guests."
            problem = self._password_problem(password)
            if problem:
                return problem
            if self.memory.set_password(user_id, password):
                self._record_login(user_id, True)  # Clear any lockout
                return f"Password for {user_id} reset."
            self.memory.create_account(user_id, name.strip(), password)
            return f"Account created for {user_id}."

        elif cmd == '/deleteaccount':
            user_id = normalize_user_id(arg)
            if not arg:
                return "Usage: /deleteaccount <name>"
            if self.memory.delete_account(user_id):
                return f"Account {user_id} removed. Their memories are kept."
            return f"There's no account called {user_id}."

        elif cmd == '/save':
            self.config.save(self.config_path)
            return f"Configuration saved to {self.config_path}."

        elif cmd == '/quit':
            self.stop()
            return "Goodbye! ALICE system stopped."

        else:
            return f"Unknown command: {command}. Type /help for available commands."

# Console Interface
def console_interface(**alice_options):
    """Simple console interface for ALICE. Options are passed to ALICE(),
    e.g. hardware_profile="pi"."""
    alice = ALICE(**alice_options)
    alice.start()

    try:
        while alice.is_running:
            try:
                user_input = input("\nYou: ").strip()

                if not user_input:
                    continue

                if not user_input.startswith('/'):
                    print("ALICE is thinking...", end="\r", flush=True)
                response = alice.process_input(user_input)
                print(f"\nALICE: {response}")

                if user_input.lower() in ['/quit', 'exit', 'bye']:
                    break

            except KeyboardInterrupt:
                print("\n\nGoodbye!")
                alice.stop()
                break
            except Exception as e:
                print(f"Error: {e}")

    finally:
        if alice.is_running:
            alice.stop()

if __name__ == "__main__":
    # Example usage
    print("ALICE (Artificial Learning Intelligent Conversational Entity)")
    print("=" * 60)
    console_interface()
