#!/bin/bash
set -e

echo "=== Backup system - Docker startup ==="

# Create required directories if they don't exist
mkdir -p /app/logs
mkdir -p /app/backups
mkdir -p /app/config

# Check if configuration file exists
if [ ! -f /app/config/backup_config.yaml ]; then
    echo "Configuration file not found, creating default configuration..."
    cat > /app/config/backup_config.yaml <<'EOF'
# Backup configuration

# Target backup server (FreeBSD)
backup_server:
  host: "192.168.1.155"  # Backup server IP address
  port: 22
  username: "backup_user"
  password: "change_me"  # Change to your password
  backup_dir: "/mnt/backups"  # Where backups are stored on the remote server
  mac_address: "E0:D5:5E:3B:18:35"  # MAC address for Wake-on-LAN

# Files to back up (local and remote)
file_backups:
  # Local files (ssh_host = null or not specified)
  - name: "photoalbum-01"
    source_path: "/mnt/data/media/photoalbum-01"
    enabled: false

  - name: "video-manager"
    source_path: "/mnt/data/media/video-manager"
    enabled: false

  # Remote files (on another computer in the network)
  - name: "remote-documents"
    source_path: "/home/user/documents"
    ssh_host: "192.168.1.100"  # IP of the computer where the files are
    ssh_port: 22
    ssh_username: "remote_user"
    ssh_password: "change_me"
    mac_address: "AA:BB:CC:DD:EE:FF"  # MAC address for Wake-on-LAN
    enabled: false  # Disabled as an example

# Databases to back up
databases:
  - name: "mydb"
    type: "postgresql"
    host: "192.168.1.188"  # IP of the computer with the database
    port: 5432
    username: "db_user"
    password: "change_me"
    database_name: "mydb"
    ssh_host: "192.168.1.188"  # For remote connection via SSH
    ssh_port: 22
    ssh_username: "server_user"
    ssh_password: "change_me"
    mac_address: "00:1E:06:51:06:07"  # MAC address for Wake-on-LAN
    enabled: false

# General settings
settings:
  compression: false  # Compression only for databases
  timestamp_format: "%Y%m%d_%H%M%S"  # Timestamp only for databases
EOF
    echo "Default configuration created: /app/config/backup_config.yaml"
    echo "WARNING: Please modify the configuration according to your needs!"
fi

# Create SSH directory for SSH known hosts
mkdir -p /root/.ssh
chmod 700 /root/.ssh

# Set SSH to not verify host keys (for Docker environment)
if [ ! -f /root/.ssh/config ]; then
    cat > /root/.ssh/config <<EOF
Host *
    StrictHostKeyChecking no
    UserKnownHostsFile=/dev/null
EOF
    chmod 600 /root/.ssh/config
fi

echo "Starting application..."
echo "Web interface will be available at: http://localhost:8301"
echo ""

# Run the original command (CMD from Dockerfile)
exec "$@"
