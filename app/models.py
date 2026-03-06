from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime


class BackupServer(BaseModel):
    host: str
    port: int = 22
    username: str
    password: str
    backup_dir: str
    mac_address: str


class FileBackup(BaseModel):
    name: str
    source_path: str
    ssh_host: Optional[str] = None  # None = local file
    ssh_port: int = 22
    ssh_username: Optional[str] = None
    ssh_password: Optional[str] = None
    mac_address: Optional[str] = None  # For Wake-on-LAN
    enabled: bool = True
    backup_mode: str = "sync"  # "sync" = rsync --update (overwrites old), "incremental" = snapshots with hardlinks
    selected_for_backup: bool = False  # Whether selected for backup
    description: str = ""  # Description of what this backup is for


class Database(BaseModel):
    name: str
    type: str
    host: str
    port: int
    username: str
    password: str
    database_name: str
    ssh_host: Optional[str] = None  # None = local database (no SSH)
    ssh_port: int = 22
    ssh_username: Optional[str] = None
    ssh_password: Optional[str] = None
    mac_address: Optional[str] = None  # For Wake-on-LAN
    enabled: bool = True
    selected_for_backup: bool = False  # Whether selected for backup
    description: str = ""  # Description of what this backup is for


class Gitea(BaseModel):
    name: str  # Identifier (e.g. "main-gitea", "dev-gitea")
    ssh_host: str  # Server where Gitea runs
    ssh_port: int = 22
    ssh_username: str
    ssh_password: str  # SSH password (RECOMMENDED - simple)
    sudo_password: str  # Sudo password for gitea dump and chmod
    ssh_key_path: Optional[str] = None  # SSH key (optional, if you don't want password)
    gitea_user: str = "git"  # User under which Gitea runs
    gitea_path: str = "/usr/local/bin/gitea"  # Path to gitea binary
    config_path: str = "/etc/gitea/app.ini"  # Path to configuration
    backup_temp_dir: str = "/tmp/gitea-backups"  # Temporary directory on Gitea server
    mac_address: Optional[str] = None  # For Wake-on-LAN
    enabled: bool = True
    selected_for_backup: bool = False  # Whether selected for backup
    description: str = ""  # Description of what this backup is for


class Settings(BaseModel):
    compression: bool = False
    timestamp_format: str = "%Y%m%d_%H%M%S"


class BackupConfig(BaseModel):
    backup_server: BackupServer
    file_backups: List[FileBackup]
    databases: List[Database]
    giteas: List[Gitea] = []  # Gitea instances
    settings: Settings


class BackupResult(BaseModel):
    success: bool
    backup_type: str
    name: str
    timestamp: datetime
    message: str
    log: Optional[str] = None
    bytes_transferred: Optional[int] = None  # Number of transferred bytes
    files_count: Optional[int] = None  # Number of transferred files
    destination: Optional[str] = None  # Destination path
