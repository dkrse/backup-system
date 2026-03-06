# Backup System

**Author:** krse
**License:** MIT

This project is licensed under the MIT License - see below for details.

A web application for automatic file and database backup with Wake-on-LAN support.

## Features

- **File Backup** (local and remote)
  - **Two backup modes:**
    - **Incremental** - snapshots with timestamp, preserves change history, uses hardlinks for unchanged files
    - **Sync** - overwrites older files, saves space
  - **Selective backup** - mark only the items you want to back up
  - **Description field** - add notes to individual backups for better orientation
  - Low I/O priority (ionice/nice) - does not strain the disk
  - Optimized rsync with `--info=progress2` (low CPU load)
  - Real-time progress with elapsed time updated every second
  - Transfer speed (MB/s) and ETA for file downloads
  - **Cancel backup** - option to stop a running backup
  - **Multi-backup progress** - visual progress indicator when backing up multiple items at once

- **Backup Restoration**
  - **File restoration** - select snapshot (incremental) or current version (sync)
  - **Database restoration** - select a specific SQL dump
  - **Temporary restore target change** - option to change the target path/database for the current restore only
    - Temporary path is automatically cleared after restoration
    - Visual highlighting of temporary settings (blue color)
    - Modal window for easy entry of new path
  - **Real-time progress tracking** with visual indicators
    - Green progress bar on successful completion
    - Red progress bar only on errors
    - WebSocket communication for live updates
    - Automatic hiding of progress bar after completion

- **Database Backup** (PostgreSQL)
  - Local (Docker containers) and remote databases
  - pg_dump with timestamp
  - Optional compression
  - Real-time progress updates

- **Gitea Backup** (Git server)
  - Comprehensive backup using `gitea dump` (database, repositories, configuration, attachments, LFS)
  - **SIMPLE SOLUTION**: Only SSH and sudo passwords - NO configuration on servers!
  - NO SSH keys, NO sudoers changes, NO permissions
  - Works everywhere immediately after adding passwords to YAML
  - Support for multiple Gitea instances
  - Real-time progress tracking with elapsed time, download speed, and ETA

- **Wake-on-LAN**
  - Automatic waking of powered-off servers
  - Server status detection (nmap)

- **Statistics and Audit**
  - Dedicated statistics page (backup success graphs)
  - Backup history with details
  - Audit log with information about transferred bytes
  - **Export audit log to CSV** - export records for analysis in Excel
  - File sizes displayed in bytes (not MB/GB) for precision

- **Real-time Progress**
  - WebSocket backup progress updates (every second)
  - **Elapsed time** - displayed from the start of backup (e.g., "5s", "1m 23s", "10m 5s")
  - **Transfer speed** - MB/s displayed during file downloads
  - **ETA (Estimated Time)** - estimated completion time for Gitea downloads
  - Progress bar with precise percentage progress (0-100%)
  - Option to cancel a running backup with a red button
  - Threading optimizations for continuous updates without blocking
  - **Isolated progress bars** - backup and restore pages display only their own progress updates

- **Offline Support**
  - All libraries are local (Bootstrap, Chart.js, icons)
  - Works without internet connection

- **Authentication and User Management**
  - Requires login for application access
  - Support for multiple users
  - Admin permissions for user management
  - Password change option for each user
  - Session-based authentication with secure password hashing
  - PostgreSQL database for users

- **Backup History**
  - Automatic recording of each backup to PostgreSQL database
  - Tracking success/failure, duration, size
  - Long-term monitoring and reporting
  - API endpoints for history and statistics
  - Record of who initiated the backup

- **Notification System**
  - **Email notifications** (SMTP)
    - Configurable SMTP server
    - TLS/SSL support
    - Multiple recipients
  - **Webhook notifications**
    - Custom HTTP endpoints
    - Configurable HTTP methods and headers
  - **Slack** and **Discord** integration
    - Formatted messages with colors
    - Rich embeds for Discord
  - **Notification filtering**
    - By backup type (files/database/gitea)
    - By backup name
    - On success/failure
  - **Admin management** of notifications via web UI

## Quick Start with Docker (RECOMMENDED)

### 0. Database and .env File Preparation

**Database for users:**

The application requires a PostgreSQL database for user management. Create the database:

```sql
-- Log in to PostgreSQL
psql -U postgres -h 192.168.1.189

-- Create database and user
CREATE DATABASE backup;
CREATE USER backup WITH PASSWORD 'your_secure_password';
GRANT ALL PRIVILEGES ON DATABASE backup TO backup;
```

**Configuring the .env file:**

Create a `.env` file in the project root directory (copy from `.env.example`):

```bash
# PostgreSQL database for users
DATABASE_URL=postgresql://backup:your_password@192.168.1.189/backup

# Secret key for session management (generate a random key!)
SECRET_KEY=your-secret-key-change-this-in-production-min-32-chars-long

# Session configuration
SESSION_COOKIE_NAME=backup_session
SESSION_MAX_AGE=86400
```

**Important:**
- Change `your_password` to the actual database password
- Generate a secure `SECRET_KEY` (min. 32 characters):
  ```bash
  python -c "import secrets; print(secrets.token_urlsafe(32))"
  ```

### 1. Starting the Application

```bash
# Clone or extract the project
cd /opt/apps/zalohovanie

# Start using docker-compose
docker-compose up -d

# Or using Docker run
docker run -d \
  --name backup-system \
  --network host \
  -v $(pwd)/config:/app/config \
  -v $(pwd)/logs:/app/logs \
  -v $(pwd)/backups:/app/backups \
  -e TZ=Europe/Bratislava \
  backup-system:latest
```

### 2. Accessing the Web Interface

Open in browser:
```
http://localhost:8301
```

**First login:**

On first launch, a default admin user is automatically created:
- **Username:** `admin`
- **Password:** `admin`

**IMPORTANT:** Change the password immediately after the first login!

**Changing password:**
1. Click on your name in the left menu (admin)
2. Select "Change password"
3. Enter current and new password

**User management (admins only):**
1. In the left menu, click on "Users"
2. You can add new users
3. Set admin permissions
4. Reset user passwords
5. Delete users

### 3. Configuration

On first launch, a default configuration is created in `config/backup_config.yaml`.

Edit the configuration according to your needs:

```bash
nano config/backup_config.yaml
```

After editing the configuration, restart the container:

```bash
docker-compose restart
```

Or use the "Reload" button in the Configuration section of the web interface.

## Installation without Docker (alternative)

1. **Install system tools:**
```bash
sudo apt update
sudo apt install nmap sshpass rsync postgresql-client
```

2. **Create and activate virtual environment:**
```bash
python3 -m venv venv
source venv/bin/activate
```

3. **Install Python dependencies:**
```bash
pip install -r requirements.txt
```

4. **Edit configuration** in `config/backup_config.yaml`

5. **Start the application:**
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8301
```

## Configuration

Edit the file `config/backup_config.yaml`:

```yaml
# Backup server (FreeBSD)
backup_server:
  host: "192.168.1.155"
  port: 22
  username: "backup_user"
  password: "your_password"
  backup_dir: "/mnt/backups"
  mac_address: "E0:D5:5E:3B:18:35"  # For Wake-on-LAN

# Files to back up
file_backups:
  # backup_mode:
  #   "sync" = rsync --update (overwrites old files, saves space)
  #   "incremental" = snapshots with timestamp (preserves history, more space)
  - name: "photoalbum-01"
    source_path: "/mnt/data/media/photoalbum-01"
    backup_mode: "incremental"  # Preserves change history
    enabled: true
  - name: "video-manager"
    source_path: "/mnt/data/media/video-manager"
    backup_mode: "sync"  # Overwrites old files (saves space)
    enabled: true

# Databases to back up
databases:
  # Local database (Docker container)
  - name: "local-db"  # No spaces! Used as directory name
    type: "postgresql"
    host: "localhost"  # or Docker container name
    port: 5432
    username: "postgres"
    password: "db_password"
    database_name: "mydb"  # Actual database name in PostgreSQL
    # ssh_host not specified = local database (without SSH)
    enabled: true

  # Remote database (on another server)
  - name: "remote-db"  # No spaces! Used as directory name
    type: "postgresql"
    host: "192.168.1.188"
    port: 5432
    username: "db_user"
    password: "db_password"
    database_name: "mydb"  # Actual database name in PostgreSQL
    ssh_host: "192.168.1.188"  # SSH access to the server with database
    ssh_port: 22
    ssh_username: "server_user"
    ssh_password: "server_password"
    mac_address: "00:1E:06:51:06:07"  # For Wake-on-LAN
    enabled: true

# IMPORTANT notes about databases:
# - "name" - Any name for GUI, NO SPACES (used as directory name)
# - "database_name" - Actual database name in PostgreSQL
# - During restore: Database MUST exist! Restore will overwrite it, but won't create a new one.
#   Example of creating an empty database: CREATE DATABASE mydb;

# Gitea instances to back up
# SIMPLE SOLUTION - just passwords, NO configuration on the server!
giteas:
  - name: "main-gitea"  # NO SPACES! Identifier
    ssh_host: "192.168.1.188"  # Server where Gitea runs
    ssh_port: 22
    ssh_username: "iot"  # SSH user
    ssh_password: "server_password"  # SSH password (SIMPLE!)
    sudo_password: "sudo_password"  # Sudo password (NO sudoers!)
    gitea_user: "git"  # User under which Gitea runs (usually "git")
    gitea_path: "/usr/local/bin/gitea"  # Path to gitea binary
    config_path: "/etc/gitea/app.ini"  # Path to configuration file
    backup_temp_dir: "/tmp/gitea-backups"  # Temporary directory for dump files
    mac_address: "00:1E:06:51:06:07"  # For Wake-on-LAN (optional)
    enabled: true

# General settings
settings:
  compression: false  # Compression only for databases
  timestamp_format: "%Y%m%d_%H%M%S"  # Timestamp only for databases
```

## Running

```bash
python -m app.main
```

Or using uvicorn:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8301
```

The application will be available at: `http://localhost:8301`

## Mapping Local Files (Docker)

If you want to back up files from the host system, map them into the container.

Edit `docker-compose.yml`:

```yaml
volumes:
  - ./config:/app/config
  - ./logs:/app/logs
  - ./backups:/app/backups
  - /mnt/data:/mnt/data:ro  # Mapping /mnt/data (read-only)
  - /home:/home:rw  # Mapping /home directories (read-write for restore)
```

**Note:** For file restoration, `:rw` (read-write) permission is required.

Then restart:

```bash
docker-compose down
docker-compose up -d
```

## Docker Commands

```bash
# Start
docker-compose up -d

# Stop
docker-compose down

# Restart
docker-compose restart

# Logs
docker-compose logs -f

# Status
docker-compose ps

# Rebuild after code changes
docker-compose up -d --build
```

## Usage

### Dashboard (Main Page)

1. Open a web browser and navigate to `http://localhost:8301`

2. **Files to back up:**
   - **Info** - Shows file count, directories, total size, newest file, and date of last successful backup
   - **Backup** - Starts backup according to the selected mode (sync/incremental)
   - **Visual marking** - Items selected for backup have a green background color
   - Real-time progress displays (updated every second):
     - Progress bar with percentage (0-100%)
     - **Time:** Elapsed time from the start (e.g., "5s", "1m 23s", "10m 5s")
     - **Speed:** Current transfer speed (e.g., "12.5 MB/s") or "calculating..."
     - **ETA:** Estimated completion time (only for Gitea downloads)
     - Red **Cancel** button to stop the backup

3. **Databases:**
   - **Backup** - Creates a database dump with timestamp and compression
   - **Info** - Shows database information and date of last successful backup

4. **Backup selected** (red button):
   - Backs up only items that are marked as selected in the configuration
   - Shows a confirmation dialog with the number of selected items
   - **Multi-backup progress modal** - visual progress indicator:
     - Progress bar with overall percentage progress
     - List of all backup items
     - Color-coded status for each item:
       - Gray - waiting to start
       - Blue - currently backing up
       - Green - successfully completed
       - Red - error
   - Items are backed up sequentially (one after another)

5. **Backup history:**
   - All performed backups with details
   - **Note:** The page does not auto-refresh - use the "Refresh" button for updates

### Configuration

1. Go to the **Configuration** section

2. **Backup server:**
   - **Detect status** - Checks whether the server is online using nmap
   - **Wake server** - Sends a Wake-on-LAN packet to wake the server

3. **Files and databases:**
   - **Select for backup** - Checkbox next to each item
     - Mark items you want to back up with the "Backup selected" button
     - Selection is saved to the configuration file (persists after restart)
   - **Description** - The "Description" button opens a dialog window
     - Add notes about the backup purpose (e.g., "photo album - all photos, important!")
     - Description is displayed in the card and saved to the configuration file
   - **Remote sources** (ssh_host specified):
     - Have **Detect status** and **Wake server** buttons
     - After waking, the status is automatically checked after 5 seconds
   - **Local sources** (ssh_host: null or not specified):
     - Buttons are not displayed - SSH and Wake-on-LAN are not needed
     - An info message is shown that it runs locally on this computer

4. **Gitea servers:**
   - Always remote (have ssh_host)
   - **Detect status** button verifies SSH connection + gitea binary + configuration
   - **Wake server** button (if MAC address is configured)
   - **Selection and description** - same as for files and databases

### Audit Log

1. Go to the **Audit log** section

2. **Action records:**
   - All performed actions (backup, server waking, etc.)
   - **Filtering:**
     - By action type (files, databases, server waking, etc.)
     - By status (successful/failed)
     - Number of records (50, 100, 200, 500, All)
   - **Pagination:** 20 records per page for clearer display
   - **Details** - Click the button to display detailed information including transferred bytes
   - **Export to CSV:**
     - The "Export CSV" button allows downloading currently filtered records
     - CSV file contains all columns (time, action, status, user, IP address, details)
     - File is compatible with Excel (UTF-8 with BOM)
     - File name: `audit_log_YYYYMMDD_HHMMSS.csv`
   - **Note:** The page does not auto-refresh - use the "Refresh" button for updates
   - **Audit logs are not automatically deleted** - they remain stored permanently

### Statistics

1. Go to the **Statistics** section

2. **Overview with period selection:**
   - **Period selection:** 7, 10, 20, 40, 60 days (instead of fixed 7 days)
   - **Displayed statistics:**
     - Total number of actions
     - Successful/failed backups
     - Success rate in percentage
     - Backup graph by day
     - Action graph by type
   - **Note:** The page does not auto-refresh - use the "Refresh" button or change the period

### Backup Restoration

1. Go to the **Restore** section

2. **File restoration:**
   - Click **Restore** next to a specific file backup
   - **For incremental mode:** Select the snapshot (timestamp) you want to restore
   - **For sync mode:** The current version will be restored
   - **Target path (optional):** Enter a different path or leave empty for the original location
   - Click **Start restore** and confirm the action
   - Monitor progress in real-time

3. **Database restoration:**
   - **IMPORTANT:** The database MUST exist before restoration!
   - If the database does not exist, create it: `CREATE DATABASE mydb;`
   - Click **Restore** next to a specific database
   - **WARNING:** Restoration will overwrite all data in the existing database!
   - Select the SQL dump file (with timestamp)
   - Click **Start restore** and confirm the action with warning
   - Monitor progress in real-time

4. **Notes:**
   - File restoration uses rsync without preserving metadata (owners, permissions, timestamps)
   - Restored files will belong to the current user
   - For databases, `psql` is used to import the SQL dump
   - The database must be created before restoration (the application will not create it automatically)

## How Backup Works

### Files - Two Modes

**Sync mode** (saves space):
- Uses **rsync** with `--update` flag
- Copies **only newer files**
- Overwrites older versions on the target
- **No history** - always only the latest version
- Structure: `/backup_dir/files/name/` (without timestamp)
- Ideal for: frequently changing files, large videos

**Incremental mode** (preserves history):
- Creates **snapshots with timestamp**
- Uses **hardlinks** for unchanged files (saves space)
- Preserves **change history** - you can revert to older versions
- Structure: `/backup_dir/files/name/20260117_143000/`
- Ideal for: important documents, code, configurations

**Common features:**
- **Low I/O priority** (ionice -c3) - does not strain disks
- **Low CPU priority** (nice -n 19)
- **Optimized rsync** - uses `--info=progress2` for lower load
  - Overall progress instead of per-file output
  - Progress updates every second (does not flood WebSocket)
  - Significantly lower CPU load during backup
- **Real-time progress monitoring:**
  - **Elapsed time** - updated every second from the start of backup
  - **Transfer speed** - displayed when rsync starts copying (MB/s, KB/s)
  - **Threading** - separate thread for time updates, does not block the main process
- **Cancel option** - red "Cancel" button during backup

**For local files:**
- rsync runs on this computer and copies to the backup server

**For remote files:**
- rsync is launched ON the source server (where the files are)
- From there it copies directly to the backup server
- **Requirements on the source server:** `rsync`, `sshpass`, `ssh`

### Databases (With Timestamp)
- Creates a dump using **pg_dump**
- Adds a **timestamp** to the name (e.g., `mydb_20260116_143022.sql.gz`)
- Optional **compression** (gzip)
- Upload to the backup server
- Structure: `/backup_dir/database/{name}/{database_name}_{timestamp}.sql.gz`

**Difference between `name` and `database_name`:**
- `name` - Any identifier for GUI and directory name (NO SPACES!)
- `database_name` - Actual database name in PostgreSQL
- Example: `name: "prod-db"` but `database_name: "production_app_v2"`

**During restore:**
- The database must be created BEFORE restoration
- The application does not create the database, it only overwrites it with data from the backup
- Use: `CREATE DATABASE mydb;` before restoration

### Gitea (Comprehensive Git Server Backup)

**SIMPLE SOLUTION - Just Passwords!**
- Uses the **official `gitea dump`** command
- **Comprehensive backup** includes:
  - Database (PostgreSQL/MySQL/SQLite)
  - Git repositories
  - Configuration (app.ini)
  - Attachments
  - LFS objects
- **NO configuration on the server!**
  - Uses `echo 'password' | sudo -S` - NO sudoers changes!
  - Uses SSH password - NO SSH keys!
  - Works everywhere immediately
- Structure: `/backup_dir/gitea/{name}/gitea-dump-{timestamp}.zip`

**How it works:**
1. SSH connection with password to the Gitea server
2. Runs `sudo -u git gitea dump` with sudo password
3. Changes dump file permissions (640) so it can be downloaded via SFTP
4. Downloads the ZIP file locally
5. Upload to the backup server

**Why it is simple:**
- For 1 Gitea server: **0 steps** of configuration (just passwords in YAML)
- For 10 Gitea servers: **0 steps** of configuration (just passwords in YAML)
- Old solution with SSH keys: **70 steps** (7 steps x 10 servers)

**During restore:**
- Extract the ZIP file
- Run `gitea restore` according to the [official documentation](https://docs.gitea.io/en-us/backup-and-restore/)

### Backup Metadata (.backup-info directory)

Each backup (files and databases) contains metadata in a separate `.backup-info` directory for better clarity.

**Note:** The target directory contains an additional **+3 items** compared to the source:
- `.backup-info/` (directory) = +1
- `XXX.backup.json` (file) = +1
- `XXX.backup.info` (file) = +1

This is **normal** and necessary for backup management.

**Structure for files:**
```
/backup_dir/files/name/
├── .backup-info/
│   ├── name_20260117_143000.backup.json  # Machine-readable metadata
│   ├── name_20260117_143000.backup.info  # Human-readable metadata
│   ├── name_20260117_150530.backup.json
│   └── name_20260117_150530.backup.info
├── 20260117_143000/  # Snapshot (incremental mode)
└── 20260117_150530/  # Snapshot (incremental mode)
```

**Structure for databases:**
```
/backup_dir/database/name/
├── .backup-info/
│   ├── database_20260117_143000.backup.json
│   ├── database_20260117_143000.backup.info
│   ├── database_20260117_150530.backup.json
│   └── database_20260117_150530.backup.info
├── database_20260117_143000.sql.gz
└── database_20260117_150530.sql.gz
```

**Metadata file contents:**
- **Source info**: path, hostname, type (local/remote)
- **Target info**: backup server, directory
- **Statistics**:
  - `total_files` - total number of regular files in backup (files only, not directories)
  - `files_count` - number of new/changed files (only if > 0)
  - `total_size_bytes` - total size in bytes
  - `transferred_bytes` - transferred bytes
  - `duration_seconds` - backup duration
  - `note` - note about +3 metadata items
- **Mode**: incremental or sync
- **System info**: application version, Python, platform
- **Timestamp**: exact time of backup creation

**Two metadata formats:**
- `.backup.json` - JSON format for automated processing
- `.backup.info` - INI-like format for easy human reading

**Advantages of .backup-info directory:**
- All metadata in one place
- Clear backup history
- Does not clutter the main backup structure
- Easy to find information about a specific backup

## Network Requirements (Docker)

The application uses **host network mode** because of:
- Wake-on-LAN (broadcast packets)
- nmap scanning of the local network
- Access to local devices

## Remote Server Requirements

### Source Servers (where the files to back up are located)

For remote files, the following must be installed on the source server:

```bash
# Ubuntu/Debian
sudo apt install rsync sshpass openssh-client

# Arch Linux
sudo pacman -S rsync sshpass openssh

# FreeBSD
pkg install rsync sshpass
```

### Backup Server (FreeBSD)

```bash
pkg install rsync openssh-portable
```

### Database Servers

```bash
# Ubuntu/Debian
sudo apt install postgresql-client

# For remote access: SSH server
sudo apt install openssh-server
```

### Gitea Servers

**NO special requirements!** Works with standard Gitea installation.

Required only:
- SSH server (openssh-server)
- Sudo access for the user in the configuration
- Gitea binary available at the path (usually `/usr/local/bin/gitea`)

**Note:** NOT NEEDED:
- SSH keys
- Sudoers configuration (/etc/sudoers.d/)
- Group permissions
- Special directories

Just SSH password + sudo password in `backup_config.yaml` and it works!

## Security Recommendations

**WARNING**: The configuration file contains passwords in plain text!

Secure file access:

```bash
chmod 600 config/backup_config.yaml
```

For production environments, consider using:
- Docker secrets
- Environment variables
- Vault or other secret management
- SSH keys instead of passwords
- Reverse proxy (nginx) with HTTPS

## Project Structure

```
zalohovanie/
├── app/
│   ├── __init__.py
│   ├── main.py            # FastAPI application with API endpoints
│   ├── config.py          # YAML configuration management
│   ├── backup.py          # Backup functions (rsync, pg_dump)
│   ├── server_manager.py  # Wake-on-LAN and server status detection (nmap)
│   ├── file_manager.py    # File and directory information
│   ├── models.py          # Pydantic models for validation
│   ├── audit_logger.py    # Audit log system
│   ├── progress_manager.py # WebSocket progress manager
│   ├── templates/         # Jinja2 HTML templates
│   │   ├── base.html      # Base layout
│   │   ├── index.html     # Dashboard
│   │   ├── restore.html   # Backup restoration
│   │   ├── config.html    # Configuration page
│   │   ├── audit.html     # Audit log page
│   │   └── statistics.html # Statistics
│   └── static/            # Static files (all local, works offline)
│       ├── css/           # Bootstrap CSS, Bootstrap Icons
│       ├── js/            # Bootstrap JS, Chart.js
│       └── fonts/         # Bootstrap Icons fonts
├── config/
│   └── backup_config.yaml # Configuration file (servers, databases, files)
├── backups/               # Temporary local backups (databases)
├── logs/                  # Application logs and audit logs
├── requirements.txt       # Python dependencies
├── Dockerfile             # Docker image definition
├── docker-compose.yml     # Docker compose configuration
├── docker-entrypoint.sh   # Docker startup script
└── README.md
```

## API Endpoints

The application provides a REST API for all operations:

### Backup
- `POST /backup/files/{backup_name}` - File backup
- `POST /backup/database/{database_name}` - Database backup
- `POST /backup/gitea/{gitea_name}` - Gitea backup
- `POST /backup/all` - Back up everything
- `POST /backup/cancel/{task_id}` - Cancel a running backup

### Restore
- `GET /restore/files/{backup_name}/list` - List of available snapshots
- `POST /restore/files/{backup_name}?snapshot=...&restore_path=...` - File restoration
- `GET /restore/database/{database_name}/list` - List of available SQL dumps
- `POST /restore/database/{database_name}?backup_file=...` - Database restoration

### Info and Status
- `GET /files/{backup_name}/info` - File information (count, size)
- `GET /files/{backup_name}/status` - Source server status
- `GET /database/{database_name}/status` - Database server status
- `GET /gitea/{gitea_name}/status` - Gitea server status (+ path verification)
- `POST /gitea/{gitea_name}/wakeup` - Wake-on-LAN for Gitea server
- `POST /server/wakeup` - Wake-on-LAN for backup server

### Audit and History
- `GET /backup/history` - Backup history
- `GET /audit/logs?limit=100` - Audit logs
- `POST /audit/export` - Export audit log to CSV
- `GET /audit/statistics?days=7` - Statistics

### Real-time
- `WebSocket /ws/progress` - Progress updates

### API Usage Examples

**List available snapshots for files:**
```bash
curl http://localhost:8301/restore/files/photoalbum-01/list
```

**Restore files from a specific snapshot:**
```bash
curl -X POST "http://localhost:8301/restore/files/photoalbum-01?snapshot=20260117_143000"
```

**Restore files to a different directory:**
```bash
curl -X POST "http://localhost:8301/restore/files/photoalbum-01?snapshot=20260117_143000&restore_path=/tmp/restore"
```

**List database backups:**
```bash
curl http://localhost:8301/restore/database/local-db/list
```

**Restore database:**
```bash
curl -X POST "http://localhost:8301/restore/database/local-db?backup_file=mydb_20260117_143000.sql.gz"
```

**Backup Gitea:**
```bash
curl -X POST http://localhost:8301/backup/gitea/main-gitea
```

**Gitea server status (+ path verification):**
```bash
curl http://localhost:8301/gitea/main-gitea/status
```

**Wake Gitea server:**
```bash
curl -X POST http://localhost:8301/gitea/main-gitea/wakeup
```

## Troubleshooting

### Docker Issues

**Wake-on-LAN not working**
- Make sure you are using `network_mode: host` in docker-compose.yml
- Check that target devices have WOL enabled in BIOS/UEFI
- Verify MAC addresses in the configuration

**nmap cannot find servers**
- Check firewall rules
- Use `network_mode: host`
- Verify IP addresses

**Cannot connect to the web interface**
- Verify that the container is running: `docker-compose ps`
- Check logs: `docker-compose logs -f`
- Check that port 8301 is not blocked by firewall

### SSH Connection Failed
- Check IP addresses and ports
- Verify login credentials
- Verify that SSH server is running on the remote machine
- Check firewall rules

### Database Backup Failed
- Verify that PostgreSQL is installed on the database server
- Check database login credentials
- Verify that `pg_dump` is available on the database server

### File Backup Failed

**Local files:**
- Check that the source path exists
- Verify read permissions on files
- Check free space on the backup server

**Remote files:**
- Verify that the following are installed on the source server: `rsync`, `sshpass`, `ssh`
- Check SSH access: `ssh user@source_host`
- Verify that the source path exists on the remote server
- Check SSH access from the source server to the backup server
- Error message "cannot both be remote" = rsync or sshpass is missing on the source server

### File Restoration Failed

**"Read-only file system" error:**
- The application runs in Docker - check volume mapping in docker-compose.yml
- For restoration, `:rw` (read-write) is needed instead of `:ro` (read-only)
- Example: `- /home:/home:rw`

**"Path does not exist" for local files:**
- The path is not mapped into the Docker container
- Add volume mapping to docker-compose.yml: `- /path:/path:ro`
- Restart the container: `docker-compose restart`

**File count mismatch between source and target:**
- The target has **+3 items** compared to the source - this is **normal**
- Difference: `.backup-info/` directory + 2 metadata files (`.json` and `.info`)
- Metadata is necessary for backup management and restoration
- The `total_files` statistic in metadata shows only **regular files** (not directories)
- Dashboard on the source counts only files (`find -type f`)
- File manager in the OS counts files + directories + symlinks (hence the higher count)

**Database restoration overwrites existing data:**
- This is intended behavior - restoration OVERWRITES the database
- Always create a backup before restoring: `pg_dump ... > backup.sql`
- Or restore to a test database first

**Database restoration failed - "database does not exist":**
- The database MUST exist before restoration!
- The application does not overwrite data, but it will not create a new database
- Create the database first:
  ```sql
  CREATE DATABASE mydb;
  ```
- Then you can restore the backup

**Database name contains spaces - error during backup/restore:**
- The `name:` field in configuration MUST NOT contain spaces
- It is used as the directory name on the backup server
- Use hyphens or underscores: `"prod-db"` or `"prod_db"`
- The `database_name:` field can contain anything (but better without spaces too)

### Gitea Backup Failed

**"Permission denied" when downloading dump file:**
- Check the sudo password in the configuration
- Verify that the SSH user has sudo access on the Gitea server
- Test: `ssh user@gitea-server "sudo -S whoami"` (must return "root")

**"gitea: command not found":**
- Check the `gitea_path` path in the configuration
- Verify: `ssh user@gitea-server "which gitea"`
- Typical path: `/usr/local/bin/gitea`

**"config file does not exist":**
- Check the `config_path` path in the configuration
- Typical path: `/etc/gitea/app.ini`
- Verify: `ssh user@gitea-server "ls -la /etc/gitea/app.ini"`

**Backup takes a long time (10+ minutes):**
- This is normal for large Gitea instances (database + repositories + LFS)
- `gitea dump` compresses everything into a ZIP file
- Monitor progress in real-time

**I want to back up multiple Gitea servers:**
- Simply add more items to the `giteas:` section in YAML
- Each item only needs SSH password + sudo password
- NO configuration on servers!

## Logs

**Docker:**
```bash
# Real-time logs
docker-compose logs -f

# Last 100 lines
docker-compose logs --tail=100

# Only backup-system container
docker logs backup-system -f
```

**Without Docker:**
```bash
tail -f logs/backup.log
tail -f logs/audit.log
```

## Technologies

- **Backend**: FastAPI (Python)
- **Frontend**: Bootstrap 5, Chart.js
- **Backup**: rsync, pg_dump
- **Wake-on-LAN**: wakeonlan, nmap
- **Real-time**: WebSockets
- **Containerization**: Docker, Docker Compose

## Volumes (Docker)

- `./config` - Configuration files
- `./logs` - Application and audit logs
- `./backups` - Temporary backups (before upload to backup server)
- `/mnt/data` - Local files to back up (read-only for backup)
- `/home` - Home directories (read-write for file restoration)

**Note:** For file restoration, `:rw` permission is required on the volume.

## License

MIT License

Copyright (c) 2026 krse

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
