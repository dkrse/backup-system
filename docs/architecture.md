# Backup System Architecture

## Overview

The backup system is a web application built on the FastAPI framework, providing a centralized solution for backing up files, databases, and Gitea instances. The system is designed with emphasis on ease of use, real-time monitoring, and flexibility.

## Architectural Principles

### 1. Modularity
- Each component has a clear responsibility
- Components are mutually independent and interchangeable
- Pydantic models ensure consistent data validation

### 2. Asynchronous Processing
- Background tasks for long-running operations
- WebSocket for real-time communication
- Non-blocking I/O for better performance

### 3. Separation of Concerns
- **Backend** (FastAPI) - business logic, API endpoints
- **Frontend** (Bootstrap 5 + Vanilla JS) - UI, user interaction
- **Configuration** (YAML) - external settings
- **Database** (PostgreSQL) - authentication, backup history, notifications
- **Audit logging** - tracking all actions (SQLite + PostgreSQL)

## System Components

### 1. Web Server (FastAPI)

**Responsibility:**
- HTTP endpoints for all operations
- Input validation using Pydantic
- WebSocket connection handling
- Background task management
- Rendering HTML templates (Jinja2)

**Key endpoints:**
- `/backup/*` - Backup operations
- `/restore/*` - Restore operations
- `/audit/*` - Audit logs and statistics
- `/config/*` - Configuration operations
- `/ws/progress` - WebSocket for progress updates

### 2. Backup Manager (app/backup.py)

**Responsibility:**
- Orchestration of backup processes
- Management of rsync processes
- Database dump operations
- Gitea dump operations
- Progress tracking and reporting
- Threading management for continuous progress updates
- SFTP callback monitoring for file transfers

**Key methods:**

*Backup:*
- `backup_files()` - File backup using rsync
- `backup_database()` - PostgreSQL database dump
- `backup_gitea()` - Gitea dump via SSH
- `backup_selected()` - Backup only selected items
- `backup_all()` - Backup everything

*Restore:*
- `restore_files(file_backup, snapshot, restore_path)` - File restore
  - `restore_path` parameter for alternative target path
  - Support for incremental (snapshot) and sync mode
- `restore_database(database, backup_file, target_database)` - Database restore
  - `target_database` parameter for alternative target database
  - Automatic decompression of .gz files
- `restore_gitea(gitea, backup_file, restore_path)` - Gitea restore preparation
  - `restore_path` parameter for alternative extraction path
  - Download and extraction to server, manual steps follow

*Helper methods:*
- `list_file_backups()` - List of available snapshots/versions
- `list_database_backups()` - List of available SQL dumps
- `list_gitea_backups()` - List of available Gitea backups

**Backup modes:**
- **Sync**: rsync with `--update` flag, overwrites older files
- **Incremental**: Snapshots with timestamp, hardlinks for unchanged files

### 3. Config Manager (app/config.py)

**Responsibility:**
- Loading YAML configuration
- Validation of configuration data
- Saving changes to YAML
- Default configuration management

**Configuration objects:**
- `BackupConfig` - Main configuration object
- `BackupServer` - Backup server details
- `FileBackup` - File backup configuration
- `Database` - Database backup configuration
- `Gitea` - Gitea backup configuration

### 4. Server Manager (app/server_manager.py)

**Responsibility:**
- Server status detection (nmap)
- Wake-on-LAN functionality
- Server availability verification

**Key functions:**
- `check_server_status()` - nmap scan for status detection
- `wake_up_server()` - Send WOL magic packet
- `wait_for_server()` - Wait for server to wake up

### 5. File Manager (app/file_manager.py)

**Responsibility:**
- Obtaining information about files and directories
- Local and remote file systems
- Statistics (file count, size, newest file)

**Supported operations:**
- Local files: direct filesystem access
- Remote files: SSH commands (find, du, ls)

### 6. Audit Logger (app/audit_logger.py)

**Responsibility:**
- Recording all actions to the log
- Exporting audit logs
- Generating statistics
- Persistent storage in SQLite

**Recorded data:**
- Timestamp
- Action type (backup_files, backup_database, etc.)
- Success/failure
- User (if available)
- IP address
- Operation details (JSON)

### 7. Progress Manager (app/progress_manager.py)

**Responsibility:**
- WebSocket connection management
- Real-time progress updates
- Broadcasting progress to all connected clients
- Thread-safe progress updates using asyncio

**Progress states:**
- `running` - Operation in progress
- `completed` - Successfully completed
- `error` - Error during operation

**Progress data (kwargs):**
- `elapsed` - Elapsed time in format "5s", "1m 23s", "10m 5s"
- `speed` - Transfer speed in format "12.5 MB/s", "800 KB/s" (optional)
- `eta` - Estimated time of completion in format "2s", "1m 15s" (optional)

**Threading model:**
- Separate progress thread runs during the entire backup process
- Thread updates global variables (`current_progress`, `current_message`, `current_speed`, `current_eta`)
- Main progress thread reads these variables and sends WebSocket updates every second
- `asyncio.run_coroutine_threadsafe()` for thread-safe communication with the event loop

**Frontend filtering:**
- Each page filters progress updates by `task_id` prefix
- `index.html` (backup) displays only updates with `task_id` starting with `backup_`
- `restore.html` (restore) displays only updates with `task_id` starting with `restore_`
- Prevents displaying foreign progress updates when navigating between pages

### 8. Database (app/database.py)

**Responsibility:**
- SQLAlchemy ORM models for PostgreSQL
- Async database session management
- Database connection pooling

**Database models:**
- `User` - System users
  - username, email, hashed_password
  - is_active, is_admin
  - created_at, updated_at, last_login
- `BackupHistory` - History of all backups
  - backup_name, backup_type, status
  - started_at, completed_at, duration_seconds
  - size_bytes, files_count
  - source_host, destination_path
  - error_message, details
  - user_id (who initiated the backup)
- `NotificationSetting` - Notification settings
  - name, enabled, notification_type (email/webhook/slack/discord)
  - Email: smtp_host, smtp_port, email_from, email_to
  - Webhook: webhook_url, webhook_method
  - Filters: backup_types, backup_names
  - notify_on_success, notify_on_error

### 9. Authentication (app/auth.py)

**Responsibility:**
- Session-based authentication
- Password hashing (bcrypt)
- User management (CRUD operations)
- Permission checking (admin/regular user)

**Key functions:**
- `authenticate_user()` - User login
- `create_user()` - Create a new user
- `update_user_password()` - Change password
- `get_current_user()` - Get current user from session
- `require_auth()` - Require login
- `require_admin()` - Require admin privileges
- `check_auth_redirect()` - Redirect to login for HTML pages

**Session management:**
- Signed cookies (itsdangerous)
- Configurable session timeout
- Auto-logout on expiration

### 10. Backup History Manager (app/backup_history_manager.py)

**Responsibility:**
- Writing backup history to PostgreSQL
- Retrieving history and statistics
- Tracking backup success rates

**Key methods:**
- `create_backup_entry()` - Creates a record before backup starts
- `update_backup_entry()` - Updates the record after completion
- `get_recent_backups()` - Gets recent backups (with filters)
- `get_statistics()` - Statistics (successful/failed, total size, average)

**Usage:**
- Automatic recording with every backup
- Long-term monitoring and reporting
- Trend analysis

### 11. Notification Manager (app/notification_manager.py)

**Responsibility:**
- Sending notifications about backups
- Support for multiple notification types
- Filtering based on settings

**Supported types:**
- **Email** - SMTP with TLS support
- **Webhook** - Custom HTTP endpoints
- **Slack** - Webhook with formatting
- **Discord** - Webhook with embeds

**Key methods:**
- `send_backup_notification()` - Send notification
- `_should_notify()` - Check filters
- `_send_email()` - SMTP email
- `_send_webhook()` - HTTP webhook

**Filtering:**
- Backup type (files/database/gitea)
- Backup name
- Status (success/error)
- Per-notification settings

### 12. Models (app/models.py)

**Pydantic models for validation:**
- `FileBackup` - File backup configuration
- `Database` - Database configuration
- `Gitea` - Gitea server configuration
- `BackupServer` - Backup server configuration
- `BackupResult` - Backup operation result

**Validations:**
- Required fields
- Data types
- Default values
- Enum constraints

## Data Flow

### File Backup (local)

```
1. User clicks "Backup" -> POST /backup/files/{name}
2. main.py -> Configuration validation
3. main.py -> Background task (_do_file_backup)
4. BackupManager.backup_files()
   |-- Create rsync command
   |-- Start rsync process
   |-- Progress monitoring (every 3s)
   +-- WebSocket broadcast progress (task_id: "backup_{name}")
5. Progress Manager -> WebSocket -> Frontend
6. Frontend -> Filter by task_id -> Update progress bar
7. Completion -> Audit log -> SQLite
8. WebSocket -> "completed" message
```

### File Backup (remote)

```
1. POST /backup/files/{name}
2. BackupManager -> SSH connection to source server
3. Remote server -> rsync directly to backup server
4. Progress monitoring via SSH
5. WebSocket updates -> Frontend
6. Completion -> Audit log
```

### Selective Backup

```
1. Configuration -> selected_for_backup checkboxes
2. Save to YAML -> POST /config/update-selection
3. "Backup Selected" -> POST /backup/selected
4. Load all selected_for_backup=true items
5. Sequential backup of each item
6. Multi-backup progress modal
   |-- Display all items
   |-- Update status of each item (waiting/in_progress/completed/error)
   +-- Overall progress bar
```

### Audit Log Export

```
1. Filter records in UI
2. Click "Export CSV"
3. JavaScript -> POST /audit/export with filtered logs
4. Backend -> Generate CSV in memory
5. StreamingResponse -> CSV file with UTF-8 BOM
6. Frontend -> File download
```

### Restore with Temporary Path and Progress Tracking

```
1. User clicks "Restore" -> Restore detail opens
2. (Optional) Click "Change Temporarily" -> Modal window
   |-- Enter new target path
   |-- Save to sessionStorage (key: tempPath_{type}_{name})
   +-- Visual highlighting (blue color)
3. Select snapshot/backup
4. Click "Start Restore"
   |-- Load temporary path from sessionStorage (if exists)
   |-- Confirmation dialog with target path
   +-- POST /restore/{type}/{name} with parameters
5. Backend -> Background task
   |-- Progress Manager -> WebSocket updates
   |-- BackupManager.restore_*()
   |  |-- Use target_database/restore_path parameter
   |  |-- Progress updates every few seconds
   |  +-- _send_progress() -> Progress Manager
   +-- Completion -> send_complete(success, message)
6. Frontend -> WebSocket message handler
   |-- Filter by task_id (restore_* for restore.html)
   |-- handleProgressUpdate(data)
   |-- Update progress bar (green on success, red on error)
   +-- On success -> clearAllTempPaths() clears sessionStorage
7. Progress bar automatically hides after 5 seconds
8. Audit log -> SQLite
```

**Progress bar states:**
- `running` - Blue animated progress bar
- `completed` - Green progress bar (100%)
- `error` - Red progress bar

**SessionStorage management:**
- Keys: `tempPath_files_{name}`, `tempPath_database_{name}`, `tempPath_gitea_{name}`
- On successful restore -> automatic deletion of all temporary paths
- On window close -> automatic deletion (sessionStorage property)
- On page refresh -> temporary paths persist (only for current session)

## Database Schema

### PostgreSQL (configurable in .env)

**Table: users**
```sql
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE,
    hashed_password VARCHAR(255) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE NOT NULL,
    is_admin BOOLEAN DEFAULT FALSE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    last_login TIMESTAMP
);

CREATE INDEX idx_users_username ON users(username);
CREATE INDEX idx_users_email ON users(email);
```

**Table: backup_history**
```sql
CREATE TABLE backup_history (
    id SERIAL PRIMARY KEY,
    backup_name VARCHAR(200) NOT NULL,
    backup_type VARCHAR(50) NOT NULL,  -- files, database, gitea
    status VARCHAR(50) NOT NULL,  -- success, error, cancelled
    started_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP,
    duration_seconds INTEGER,
    size_bytes BIGINT,
    files_count INTEGER,
    source_host VARCHAR(200),
    destination_path VARCHAR(500),
    error_message VARCHAR(1000),
    details TEXT,  -- JSON string
    user_id INTEGER REFERENCES users(id),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL
);

CREATE INDEX idx_backup_history_name ON backup_history(backup_name);
CREATE INDEX idx_backup_history_started_at ON backup_history(started_at);
CREATE INDEX idx_backup_history_status ON backup_history(status);
```

**Table: notification_settings**
```sql
CREATE TABLE notification_settings (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    enabled BOOLEAN DEFAULT TRUE NOT NULL,
    notification_type VARCHAR(50) NOT NULL,  -- email, webhook, slack, discord

    -- Email settings
    smtp_host VARCHAR(200),
    smtp_port INTEGER,
    smtp_username VARCHAR(200),
    smtp_password VARCHAR(200),
    smtp_use_tls BOOLEAN DEFAULT TRUE,
    email_from VARCHAR(200),
    email_to VARCHAR(500),  -- comma-separated

    -- Webhook settings
    webhook_url VARCHAR(500),
    webhook_method VARCHAR(10) DEFAULT 'POST',
    webhook_headers TEXT,  -- JSON string

    -- When to notify
    notify_on_success BOOLEAN DEFAULT FALSE NOT NULL,
    notify_on_error BOOLEAN DEFAULT TRUE NOT NULL,

    -- Filters
    backup_types VARCHAR(200),  -- comma-separated
    backup_names VARCHAR(500),  -- comma-separated

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL,
    created_by INTEGER REFERENCES users(id)
);
```

### SQLite (audit.db)

**Table: audit_logs**
```sql
CREATE TABLE audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    action TEXT NOT NULL,
    success BOOLEAN NOT NULL,
    user TEXT,
    ip_address TEXT,
    details TEXT  -- JSON string
)
```

**Indexes:**
- `idx_timestamp` - For fast searching by time
- `idx_action` - For filtering by action type

## File Structure

```
zalohovanie/
|-- app/
|   |-- main.py                # FastAPI application, HTTP endpoints
|   |-- backup.py              # Backup functions (rsync, pg_dump, gitea dump)
|   |-- config.py              # YAML config management
|   |-- server_manager.py      # Wake-on-LAN, nmap
|   |-- file_manager.py        # File operations
|   |-- audit_logger.py        # Audit logging to SQLite
|   |-- progress_manager.py    # WebSocket progress updates
|   |-- models.py              # Pydantic models
|   |-- templates/             # Jinja2 HTML templates
|   |   |-- base.html         # Base layout with navigation
|   |   |-- index.html        # Dashboard
|   |   |-- config.html       # Configuration
|   |   |-- restore.html      # Backup restore
|   |   |-- audit.html        # Audit logs
|   |   +-- statistics.html   # Statistics
|   +-- static/               # Static files (offline support)
|       |-- css/              # Bootstrap CSS
|       |-- js/               # Bootstrap JS, Chart.js
|       +-- fonts/            # Bootstrap Icons
|-- config/
|   +-- backup_config.yaml    # Configuration (servers, databases, files)
|-- logs/
|   |-- backup.log            # Application logs
|   +-- audit.db              # SQLite audit database
|-- backups/                  # Temporary local backups
|-- docs/                     # Documentation
|-- docker-compose.yml        # Docker Compose configuration
|-- Dockerfile               # Docker image
+-- requirements.txt         # Python dependencies
```

## Backup Server Requirements

### System Packages (Linux/FreeBSD)

**Required packages:**
- **rsync** - Main tool for file synchronization and backup
  - Must be installed on the backup server
  - On FreeBSD: `/usr/local/bin/rsync`
  - On Linux: `/usr/bin/rsync`
- **openssh-server** - SSH server for receiving backups
  - Must be running and accepting connections
  - Configuration: password/key authentication enabled
- **postgresql-client** - Client tools for PostgreSQL (if backing up databases)
  - Contains `pg_dump` and `psql`
  - Needed for receiving database dumps
  - Version should be compatible with the version of backed-up databases

**Optional packages:**
- **nmap** - If you want to check server status from the application
- **tar/gzip** - For compression and extraction of backups
- **unzip** - For Gitea dump files (ZIP format)

### SSH Server Configuration

**sshd_config settings:**
```bash
# Allow SSH access
PermitRootLogin no
PasswordAuthentication yes  # or use SSH keys
PubkeyAuthentication yes
AllowUsers <backup_user>

# Recommended security settings
Protocol 2
MaxAuthTries 3
```

**User account for backups:**
```bash
# Create a user for backups
useradd -m -s /bin/bash backupuser

# Create a directory for backups
mkdir -p /backups/{files,databases,gitea}
chown -R backupuser:backupuser /backups
chmod 750 /backups
```

### File Structure on the Backup Server

```
/backups/
|-- files/                    # File backups
|   |-- <backup_name>/
|   |   |-- current/         # Sync mode
|   |   +-- 2024-01-15_14-30-00/  # Incremental snapshots
|-- databases/               # Database backups
|   +-- <db_name>/
|       +-- backup_2024-01-15_14-30-00.sql.gz
+-- gitea/                   # Gitea backups
    +-- <gitea_name>/
        +-- gitea-dump-1234567890.zip
```

### Performance and Capacity Requirements

**Disk space:**
- Depends on the size of backed-up data
- **Incremental mode**: You need space for all snapshots
  - Thanks to hardlinks, unchanged files do not take extra space
  - Estimate: `data_size x number_of_snapshots x 1.2`
- **Sync mode**: Space for the current version of data is sufficient

**Network capacity:**
- Fast connection recommended for large backups
- Minimum 100 Mbps for local network
- For remote backups: depends on size and frequency

**RAM:**
- Minimum 1 GB for the backup server itself
- More if backing up large databases (PostgreSQL dump)

### Installation on Different Platforms

**Ubuntu/Debian:**
```bash
apt-get update
apt-get install -y openssh-server rsync postgresql-client unzip
systemctl enable ssh
systemctl start ssh
```

**CentOS/RHEL:**
```bash
yum install -y openssh-server rsync postgresql unzip
systemctl enable sshd
systemctl start sshd
```

**FreeBSD:**
```bash
pkg install rsync postgresql15-client unzip
service sshd enable
service sshd start
```

### Installation Verification

**Test SSH access:**
```bash
ssh backupuser@backup-server "echo 'SSH works'"
```

**Test rsync:**
```bash
ssh backupuser@backup-server "rsync --version"
```

**Test PostgreSQL tools:**
```bash
ssh backupuser@backup-server "pg_dump --version"
ssh backupuser@backup-server "psql --version"
```

### Security Recommendations for the Backup Server

1. **Firewall:**
   - Allow only SSH (port 22 or custom)
   - Restrict access to specific IP addresses only

2. **SSH hardening:**
   - Use SSH keys instead of passwords (recommended)
   - Change the default SSH port
   - Disable root login
   - Use fail2ban against brute-force attacks

3. **File permissions:**
   - Backups should belong to the backup user
   - Set chmod 750 or 700 on directories
   - Regularly check permissions

4. **Monitoring:**
   - Monitor disk space (`df -h`)
   - Check SSH logs (`/var/log/auth.log`)
   - Set up alerting for critical states

5. **Offline backups:**
   - It is recommended to regularly copy backups offline as well
   - Use external drives or tape backup
   - Test restoring from offline media

## Technologies

### Backend
- **FastAPI** - Web framework with async support
- **Pydantic** - Data validation
- **PyYAML** - Configuration parsing
- **SQLite** - Audit log database
- **uvicorn** - ASGI server

### Frontend
- **Bootstrap 5** - UI framework
- **Chart.js** - Charts and visualizations
- **Bootstrap Icons** - Icons
- **Vanilla JavaScript** - Real-time updates, WebSocket

### Tools
- **rsync** - File synchronization
- **pg_dump / psql** - PostgreSQL backup/restore
- **nmap** - Server status detection
- **wakeonlan** - Wake-on-LAN packets
- **sshpass** - SSH automation

### Containerization
- **Docker** - Application container
- **Docker Compose** - Multi-container orchestration

## Design Decisions

### 1. Why FastAPI?
- Modern Python framework with async support
- Automatic documentation (Swagger UI)
- Pydantic validation out-of-the-box
- WebSocket support
- High performance

### 2. Why YAML Configuration?
- Human-readable format
- Easy editing in a text editor
- Support for complex structures
- Comments possible
- No database needed

### 3. Why SQLite for Audit?
- No external database
- Persistent storage
- Fast searching
- Backup-friendly (single file)
- Zero configuration

### 4. Why WebSocket for Progress?
- Real-time bidirectional communication
- Low latency
- Efficient for frequent updates
- Native browser support

### 5. Why Host Network Mode?
- Wake-on-LAN requires broadcast packets
- nmap needs access to the local network
- Simplicity (no port mapping)

### 6. Why Bootstrap Instead of React/Vue?
- No build process
- Offline support (everything local)
- Simplicity
- Rapid development
- Progressive enhancement

### 7. Why Passwords in Configuration?
- Deployment simplicity
- No additional infrastructure
- For production: Docker secrets / vault recommended

## Security Measures

### 1. Input Validation
- Pydantic models for all inputs
- Path traversal protection
- Command injection prevention

### 2. SSH Authentication
- Supports passwords and SSH keys
- Timeout for SSH connections
- Error handling on authentication failure

### 3. Audit Logging
- All operations recorded
- IP address stored
- Timestamp for every action
- JSON details for debugging

### 4. Configuration File
- Recommended chmod 600
- For production: secrets management
- Not accessible via web

## Extensibility

### Adding a New Backup Type

1. Create a Pydantic model in `models.py`
2. Add a configuration field to `BackupConfig`
3. Implement the backup method in `BackupManager`
4. Create an API endpoint in `main.py`
5. Add UI to the appropriate template

### Adding a New Database (MySQL, MongoDB)

1. Extend the `Database` model with a new type
2. Implement dump/restore methods
3. Modify `backup_database()` for the new type
4. Add the appropriate tools to the Dockerfile

### Integration with Notifications

1. Create `notification_manager.py`
2. Integrate with the audit logger
3. Add webhook/email/Slack support
4. Configuration in YAML

## Performance Optimizations

### 1. Rsync Optimizations
- `--info=progress2` for lower CPU load
- Progress updates every 3 seconds (not per-file)
- `ionice -c3` for low I/O priority
- `nice -n 19` for low CPU priority

### 2. Background Tasks
- Long-running operations in background
- Non-blocking API responses
- asyncio for concurrency

### 3. WebSocket Optimization
- Progress updates only on changes
- Batch updates (not real-time every byte)
- Connection pooling

### 4. Hardlinks for Incremental
- Space savings for unchanged files
- Faster backup
- rsync `--link-dest` parameter

## Monitoring and Debugging

### Logs
- `logs/backup.log` - Application logs (Python logging)
- `logs/audit.db` - Audit database
- Docker logs: `docker-compose logs -f`

### Metrics
- Audit logger provides statistics
- Success/failure rate
- Bytes transferred
- Duration tracking

### Debugging
- FastAPI Swagger UI: `http://localhost:8301/docs`
- Real-time logs in WebSocket console
- Progress updates in UI
