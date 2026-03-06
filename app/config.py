import yaml
from pathlib import Path
from app.models import BackupConfig


class ConfigManager:
    def __init__(self, config_path: str = "config/backup_config.yaml"):
        self.config_path = Path(config_path)
        self.config: BackupConfig = self.load_config()

    def load_config(self) -> BackupConfig:
        """Loads configuration from YAML file"""
        if not self.config_path.exists():
            raise FileNotFoundError(f"Configuration file does not exist: {self.config_path}")

        with open(self.config_path, 'r', encoding='utf-8') as f:
            config_data = yaml.safe_load(f)

        return BackupConfig(**config_data)

    def save_config(self, config: BackupConfig):
        """Saves configuration to YAML file"""
        with open(self.config_path, 'w', encoding='utf-8') as f:
            yaml.dump(config.model_dump(), f, default_flow_style=False, allow_unicode=True)

        self.config = config

    def reload_config(self):
        """Reloads configuration"""
        self.config = self.load_config()


config_manager = ConfigManager()
