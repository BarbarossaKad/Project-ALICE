#!/usr/bin/env python3
"""
ALICE Setup and Installation Script
Creates the complete directory structure and installs dependencies
"""

import os
import sys
import subprocess
import platform
from pathlib import Path

class ALICESetup:
    """Setup utility for ALICE system"""
    
    def __init__(self):
        self.system = platform.system().lower()
        self.python_executable = sys.executable
        self.base_dir = Path.cwd()
        
    def print_banner(self):
        """Print setup banner"""
        print("""
╔══════════════════════════════════════════════════════════════╗
║                    ALICE SYSTEM SETUP                       ║
║          Artificial Learning Intelligent                    ║
║             Conversational Entity                           ║
╚══════════════════════════════════════════════════════════════╝

Setting up your local AI companion system...
""")
    
    def check_python_version(self):
        """Check if Python version is compatible"""
        print("🐍 Checking Python version...")
        
        version = sys.version_info
        if version.major < 3 or (version.major == 3 and version.minor < 8):
            print("❌ Python 3.8+ required. Current version:", sys.version)
            return False
        
        print(f"✅ Python {version.major}.{version.minor}.{version.micro} detected")
        return True
    
    def create_directory_structure(self):
        """Create necessary directories"""
        print("\n📁 Creating directory structure...")
        
        directories = [
            "data",
            "models", 
            "logs",
            "configs",
            "exports",
            "backups",
            "personas",
            "plugins"
        ]
        
        for directory in directories:
            dir_path = self.base_dir / directory
            dir_path.mkdir(exist_ok=True)
            print(f"   ✅ Created: {directory}/")
        
        print("✅ Directory structure created")
    
    def install_dependencies(self, gpu_support=True, dev_mode=False):
        """Install required Python packages from requirements.txt"""
        print("\n📦 Installing dependencies...")
        
        requirements = self.base_dir / "requirements.txt"
        if not requirements.exists():
            print("   ❌ requirements.txt not found - run setup from the ALICE folder")
            return False
        
        if gpu_support:
            # pip's default PyTorch build is CPU-only on Windows and may not
            # match your CUDA version elsewhere, so point users to the right one
            print("   ℹ️  For GPU support, install the PyTorch build for your CUDA version")
            print("      first: https://pytorch.org/get-started/locally/")
        
        try:
            subprocess.run([
                self.python_executable, "-m", "pip", "install", "-r", str(requirements)
            ], check=True)
            print("   ✅ Core dependencies installed")
        except subprocess.CalledProcessError:
            print("   ❌ Failed to install dependencies (see the pip output above)")
            return False
        
        if dev_mode:
            dev_packages = ["pytest", "black", "flake8"]
            try:
                subprocess.run([
                    self.python_executable, "-m", "pip", "install", *dev_packages
                ], check=True)
                print("   ✅ Development packages installed")
            except subprocess.CalledProcessError:
                print("   ⚠️  Warning: failed to install development packages")
        
        return True
    
    def create_default_config(self):
        """Create default configuration files"""
        print("\n⚙️  Creating default configuration...")
        
        # Default ALICE config
        config_content = """# ALICE Configuration File
current_mode: assistant
max_context_length: 2048
temperature: 0.7
top_p: 0.9
max_tokens: 200
model_name: "Qwen/Qwen2.5-0.5B-Instruct"  # Small, follows instructions, runs on CPU
history_turns: 6
safety_level: moderate
memory_retention_days: 30  # 0 keeps conversations forever
log_conversations: true
learn_facts: true  # Pick up facts like "my name is..." automatically
user_name: default  # Whose memory the console uses
personas_file: personas/custom_personas.json

# Web interface
web_host: 0.0.0.0  # 127.0.0.1 = only this computer can connect
web_interface_port: 7860
web_username: alice
web_password: ""  # Set one to require a login before the page opens

# auto = lighter settings when running on a Raspberry Pi; or pi / standard
hardware_profile: auto

# Model suggestions by hardware (instruction-tuned models follow the
# personality prompts much better than GPT-2 or DialoGPT):
# Pi 4B / under 8GB RAM:  "Qwen/Qwen2.5-0.5B-Instruct"
# 8-16GB RAM, CPU only:   "Qwen/Qwen2.5-1.5B-Instruct"
# GPU with 8GB+ VRAM:     "Qwen/Qwen2.5-3B-Instruct"
# GPU with 16GB+ VRAM:    "Qwen/Qwen2.5-7B-Instruct"
"""
        
        config_path = self.base_dir / "alice_config.yaml"
        if config_path.exists():
            print("   ⏭️  alice_config.yaml already exists - keeping your settings")
        else:
            with open(config_path, 'w') as f:
                f.write(config_content)
        
        # Persona customization template
        # An example custom mode; see README.md for the format
        persona_template = """{
    "teacher": {
        "name": "ALICE Teacher",
        "personality": "Educational, patient, encouraging",
        "style": "Clear explanations with examples",
        "restrictions": ["Keep content age-appropriate", "Focus on learning"],
        "greeting": "Hi! I'm ALICE in Teacher mode. What would you like to learn?"
    }
}
"""
        
        persona_path = self.base_dir / "personas" / "custom_personas.json"
        if persona_path.exists():
            print("   ⏭️  personas/custom_personas.json already exists - keeping it")
        else:
            with open(persona_path, 'w') as f:
                f.write(persona_template)
        
        print("✅ Configuration files created")
    
    def create_startup_scripts(self):
        """Create convenient startup scripts.
        
        start_console.py and start_web.py ship with the repository, so they
        are left alone; this only adds double-clickable .bat files on Windows.
        """
        print("\n🚀 Creating startup scripts...")
        
        if self.system != "windows":
            for script in ("start_console.py", "start_web.py"):
                path = self.base_dir / script
                if path.exists():
                    os.chmod(path, 0o755)
        else:
            for name, target in (("start_console.bat", "start_console.py"),
                                 ("start_web.bat", "start_web.py")):
                with open(self.base_dir / name, 'w') as f:
                    f.write(f'@echo off\ncd /d "%~dp0"\npython {target}\npause\n')
        
        print("✅ Startup scripts ready")
    
    def detect_hardware(self):
        """Detect hardware capabilities and suggest optimal settings"""
        print("\n🖥️  Detecting hardware capabilities...")
        
        # Check for CUDA
        cuda_available = False
        gpu_memory = 0
        try:
            import torch
            cuda_available = torch.cuda.is_available()
            if cuda_available:
                gpu_name = torch.cuda.get_device_name(0)
                gpu_memory = torch.cuda.get_device_properties(0).total_memory / 1024**3
                print(f"✅ CUDA GPU detected: {gpu_name} ({gpu_memory:.1f}GB)")
            else:
                print("⚠️  No CUDA GPU detected - will use CPU")
        except ImportError:
            print("⚠️  PyTorch not installed - cannot detect GPU")
        
        # Check RAM
        try:
            import psutil
            ram_gb = psutil.virtual_memory().total / 1024**3
            print(f"💾 RAM: {ram_gb:.1f}GB")
            
            # Suggest models based on available resources
            if cuda_available and gpu_memory >= 16:
                recommended = "Qwen/Qwen2.5-7B-Instruct"
            elif cuda_available and gpu_memory >= 8:
                recommended = "Qwen/Qwen2.5-3B-Instruct"
            elif ram_gb >= 8:
                recommended = "Qwen/Qwen2.5-1.5B-Instruct"
            else:
                recommended = "Qwen/Qwen2.5-0.5B-Instruct"
            print(f"🎯 Recommended model: {recommended}")
            from alice_core import is_raspberry_pi
            if is_raspberry_pi():
                print("🥧 Raspberry Pi detected: ALICE will use its lighter Pi settings")
            print("   Set it as model_name in alice_config.yaml to use it")
                
        except ImportError:
            print("⚠️  Cannot detect RAM - install psutil for hardware detection")
        
    def run_setup(self, interactive=True):
        """Run the complete setup process"""
        self.print_banner()
        
        if not self.check_python_version():
            return False
        
        self.create_directory_structure()
        
        # Ask user about installation preferences
        if interactive:
            print("\n🔧 Installation Options:")
            gpu_support = input("Enable GPU support? (Y/n): ").lower() != 'n'
            dev_mode = input("Install development packages? (y/N): ").lower().startswith('y')
        else:
            gpu_support, dev_mode = True, False
        
        if not self.install_dependencies(gpu_support, dev_mode):
            print("\n❌ Setup stopped: dependencies could not be installed.")
            return False
        self.create_default_config()
        self.create_startup_scripts()
        self.detect_hardware()
        
        print("\n" + "="*60)
        print("🎉 ALICE SETUP COMPLETE!")
        print("="*60)
        print("\n🚀 Quick Start:")
        print("   Console: python start_console.py")
        print("   Web UI:  python start_web.py")
        print("\n📚 Read README.md for detailed instructions")
        print("⚙️  Edit alice_config.yaml to customize settings")
        print("\n🤖 Welcome to ALICE - your local AI companion!")
        
        return True

def main():
    """Main setup entry point"""
    setup = ALICESetup()
    
    if len(sys.argv) > 1 and sys.argv[1] == "--auto":
        # Automated setup with defaults
        print("Running automated setup...")
        setup.run_setup(interactive=False)
    else:
        # Interactive setup
        print("Starting interactive setup...")
        confirm = input("This will set up ALICE in the current directory. Continue? (y/N): ")
        if confirm.lower().startswith('y'):
            setup.run_setup()
        else:
            print("Setup cancelled.")

if __name__ == "__main__":
    main()