# 🤖 Project ALICE
### Artificial Learning Intelligent Conversational Entity

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)](https://www.python.org/downloads/)
[![Platform](https://img.shields.io/badge/platform-Linux%20%7C%20Windows%20%7C%20macOS-lightgrey)](https://github.com/)

A privacy-focused, locally-hosted AI companion system with multiple personalities that scales from Raspberry Pi to high-end gaming PCs. ALICE offers different interaction modes while keeping all your conversations and data completely local.


### 🎭 Multiple AI Personalities
- **Assistant Mode**: Professional, helpful responses for productivity
- **Companion Mode**: Casual, friendly conversations with empathy  
- **Roleplay Mode**: Creative character interactions and scenarios
- **Dungeon Master Mode**: Interactive storytelling with game mechanics
- **Storyteller Mode**: Narrative-focused creative writing

### 🧠 Intelligent Memory System
- **Short-term memory**: Maintains conversation context
- **Long-term memory**: Learns facts you mention ("my name is...", "I live in...") or tell it with `/remember`
- **Cross-session continuity**: Picks up where you left off in each mode
- **Export/import** (coming soon): Take your ALICE with you when upgrading hardware

### 🏠 Privacy-First Design
- **Completely local**: No data sent to external servers
- **Your hardware**: Runs on everything from Pi 4B to gaming PCs
- **Open source**: Full transparency, modify as needed
- **No tracking**: Conversations stay on your device

### 🎮 Resource Management
- **Gaming mode** (coming soon): Temporarily free GPU/RAM for games
- **Hardware detection**: Automatically selects appropriate AI models
- **Scalable performance**: Same system works on Pi 4B or RTX 4090

### 🌐 Universal Access
- **Web interface**: Modern, responsive UI accessible from any device
- **Mobile friendly**: Bookmark and use like an app on phones/tablets
- **Multi-user accounts**: Each person logs in with their own password and gets their own memory
- **Network access**: Use ALICE from anywhere on your local network

## 🚀 Quick Start

### One-Line Install
```bash
git clone https://github.com/BarbarossaKad/Project-ALICE.git
cd Project-ALICE
python alice_setup.py
```

### Basic Usage
```bash
# Console interface
python start_console.py

# Web interface (then open http://localhost:7860)
python start_web.py

# On a Raspberry Pi the same commands work: ALICE detects the Pi and
# switches to lighter settings automatically (see "Raspberry Pi" below)
```

## 📋 Requirements

### Minimum (Raspberry Pi 4B)
- 4GB RAM
- Python 3.8+
- 16GB storage
- Internet for initial model download

### Recommended (Desktop/Gaming PC)
- 8GB+ RAM
- Modern GPU with 6GB+ VRAM (optional but recommended)
- 50GB+ storage for larger models
- Multi-core CPU

### Supported Platforms
- 🐧 **Linux** (Ubuntu, Debian, Pi OS, etc.)
- 🪟 **Windows** (10/11)
- 🍎 **macOS** (Intel/Apple Silicon)
- 🥧 **Raspberry Pi** (4B with 4GB+ RAM)

## 🎯 Supported AI Models

ALICE uses small **instruction-tuned** models, which follow the personality
prompts far better than older models like GPT-2 or DialoGPT.

| Hardware | Recommended model | Memory needed (approx.) |
|----------|-------------------|-------------------------|
| Pi 4B, or under 8GB RAM | `Qwen/Qwen2.5-0.5B-Instruct` (default) | 2GB RAM |
| Desktop, 8-16GB RAM, CPU only | `Qwen/Qwen2.5-1.5B-Instruct` | 6GB RAM |
| GPU with 8GB+ VRAM | `Qwen/Qwen2.5-3B-Instruct` | 6GB VRAM |
| GPU with 16GB+ VRAM | `Qwen/Qwen2.5-7B-Instruct` | 15GB VRAM |

The setup script detects your hardware and suggests a model. Any Hugging Face
model with a chat template works; older models without one (such as `gpt2`)
still run, using a plain Human/AI transcript format.

## 🛠️ Installation

### Automatic Setup (Recommended)
```bash
git clone https://github.com/BarbarossaKad/Project-ALICE.git
cd Project-ALICE
python alice_setup.py
```

The setup script will:
- Detect your hardware capabilities
- Install appropriate dependencies
- Download recommended AI model
- Create configuration files
- Set up directory structure

### Manual Installation
```bash
# Clone repository
git clone https://github.com/BarbarossaKad/Project-ALICE.git
cd Project-ALICE

# Create virtual environment
python -m venv alice_env
source alice_env/bin/activate  # Linux/Mac
# alice_env\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt

# Run setup
python alice_setup.py
```

## 💬 Usage Examples

### Console Commands
```bash
# Switch personality modes
/mode companion
/mode storyteller
/mode dungeon_master

/modes           # List all modes, including custom ones

# Memory
/facts                       # What ALICE remembers about you
/remember favorite food: pizza
/forget favorite food

# System management  
/memory          # View recent conversation
/status          # System information
/config          # Show current configuration
/save            # Save current configuration (console only)
/cleanup         # Delete conversations older than memory_retention_days (console only)
/help            # Full command list
/quit            # Exit ALICE (console only)

# Web accounts (console only)
/accounts                      # List accounts
/setpassword <name> <password> # Create an account, or reset a forgotten password
/deleteaccount <name>          # Remove an account; its memories are kept
```

### Web Interface
1. Start web interface: `python start_web.py` (options: `--port 8080`, `--host 127.0.0.1`, `--no-browser`)
2. Open browser to `http://localhost:7860`
3. Create an account (name + password) or log in, so ALICE remembers you next time.
   Without one you chat as a temporary guest and nothing is kept.
4. Chat, switch modes, and see what ALICE remembers

Everyone shares the same AI model, but each browser has its own mode and
conversation, and each account only sees its own memory.

### Accounts and Passwords
- Passwords need at least 6 characters and are stored only as salted hashes.
- After 5 wrong passwords, that name is locked for 5 minutes.
- Change your password under **Change password** in the web interface.
- Forgot a password? Reset it from the console: `/setpassword <name> <new password>`.
- If ALICE already has memories for a name from before accounts existed,
  that name can't be claimed from the web; set its password from the console.
- Accounts protect each person's memory from the others. To keep the whole
  interface away from outsiders, also set `web_password` in `alice_config.yaml`,
  which asks for a shared login before the page opens.

### Mobile Access
1. Find your computer's IP address
2. Bookmark `http://192.168.1.xxx:7860` on your phone
3. Add to home screen for app-like experience

## 🔧 Configuration

### Basic Configuration
Edit `alice_config.yaml`:
```yaml
current_mode: companion
model_name: "Qwen/Qwen2.5-0.5B-Instruct"
temperature: 0.7
max_tokens: 200          # Maximum length of each reply, in tokens
max_context_length: 2048 # Prompt + reply limit; lower it to speed up slow hardware
history_turns: 6         # Past exchanges ALICE sees with each message
learn_facts: true        # Pick up facts you mention about yourself
user_name: default       # Whose memory the console uses
memory_retention_days: 30  # Delete older conversations (0 = keep forever)
safety_level: moderate

# Web interface
web_host: 0.0.0.0        # 127.0.0.1 = only this computer can connect
web_interface_port: 7860
web_username: alice
web_password: ""         # Set one to require a login before the page opens

hardware_profile: auto   # auto (detects a Raspberry Pi), pi or standard
```

### Raspberry Pi
There is no separate Pi edition any more: the main code runs on the Pi. With
`hardware_profile: auto` (the default), ALICE detects a Raspberry Pi and uses
lighter settings: shorter prompts (`max_context_length: 512`) and replies
(`max_tokens: 80`), 2 past exchanges per message, 7 days of history, and
low-memory model loading. Anything you set in `alice_config.yaml` overrides
the profile. `/status` shows the CPU temperature and RAM use.

`python alice_pi_optimized.py` still works: it forces the Pi profile and keeps
using the old Pi edition's files (`alice_config_pi.yaml`, `alice_memory_pi.db`),
which are upgraded automatically.

### Custom Personalities
Add new modes, or change the built-in ones, in `personas/custom_personas.json`.
New modes appear in `/modes` and the web interface's mode list. Any field you
leave out keeps its default; for a built-in mode such as `"assistant"`, only
the fields you give are changed.
```json
{
  "teacher": {
    "name": "ALICE Teacher",
    "personality": "Educational, patient, encouraging",
    "style": "Clear explanations with examples",
    "restrictions": ["Keep content age-appropriate", "Focus on learning"],
    "greeting": "Hi! I'm ALICE in Teacher mode. What would you like to learn?"
  }
}
```

### Changing the Model
Set `model_name` in `alice_config.yaml` to any Hugging Face model ID. ALICE
loads it in half precision on a CUDA GPU and in full precision on CPU. The
model is downloaded on first start, so that start needs an internet connection.

## 🏗️ Architecture

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   Web Interface │    │   Core System    │    │  Model Manager  │
│   (Gradio UI)   │◄──►│   (alice_core)   │◄──►│   (AI Models)   │
└─────────────────┘    └──────────────────┘    └─────────────────┘
                              │
                       ┌──────────────────┐
                       │  Memory System   │
                       │   (SQLite DB)    │
                       └──────────────────┘
```

- **Core System**: Main ALICE logic, personality management
- **Memory System**: Conversation storage and user learning  
- **Model Manager**: AI model loading, optimization, scaling
- **Web Interface**: Modern UI accessible from any device
- **Persona System**: Switchable AI personalities and behaviors

## 🤝 Contributing

Contributions are welcome! Whether you're:
- 🐛 Reporting bugs
- 💡 Suggesting features  
- 📖 Improving documentation
- 🔧 Adding new personalities
- ⚡ Optimizing performance

Open an issue or a pull request to get started.

### Running the Tests
```bash
pip install pytest
python -m pytest tests
```
The tests use a stand-in for the AI model and a temporary folder, so they
run in seconds, need no internet connection or GPU, and never touch your data.

## 📊 Project Stats

- **Languages**: Python, JavaScript, HTML/CSS
- **AI Framework**: Hugging Face Transformers, PyTorch
- **UI Framework**: Gradio
- **Database**: SQLite
- **Supported Models**: Any Hugging Face causal language model
- **Platforms**: Cross-platform (Linux, Windows, macOS, Pi OS)

## 🗺️ Roadmap

### Version 2.0 (Planned)
- [ ] Voice input/output support
- [ ] Plugin system for custom extensions
- [ ] Multi-language support
- [ ] Export/import of memory and conversations
- [ ] Advanced memory search and organization
- [ ] Integration with external APIs (optional)

### Future Ideas
- [ ] Mobile apps (iOS/Android)
- [ ] Advanced roleplay scenarios
- [ ] Educational mode for learning
- [ ] Home automation integration
- [ ] Multi-user conversation rooms

## 🏆 Recognition

This project was developed with assistance from AI collaborators:
- **Claude (Anthropic)**: Primary development assistance, system architecture, and technical implementation
- **ChatGPT (OpenAI)**: Initial concept development, technical specifications, and documentation support

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

### What this means:
- ✅ **Commercial use** - Use ALICE in commercial projects
- ✅ **Modification** - Adapt and change the code as needed  
- ✅ **Distribution** - Share with others
- ✅ **Private use** - Use for personal projects
- ⚠️ **Attribution required** - Credit the original project

## 🙏 Acknowledgments

- **Hugging Face** - For the transformers library and model ecosystem
- **Gradio** - For making beautiful web interfaces simple
- **PyTorch** - For the underlying AI framework
- **The open-source community** - For inspiring privacy-focused AI development
- **Teachers and educators** - Who inspired the educational focus and accessibility

## 📞 Support

- **Issues**: [GitHub Issues](https://github.com/BarbarossaKad/Project-ALICE/issues)
- **Discussions**: [GitHub Discussions](https://github.com/BarbarossaKad/Project-ALICE/discussions)
- **Wiki**: [Project Wiki](https://github.com/BarbarossaKad/Project-ALICE/wiki)

## ⭐ Star History

If you find ALICE helpful, please consider giving it a star! ⭐
