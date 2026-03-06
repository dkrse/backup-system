# Changelog

All notable changes in this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Enhanced Real-time Progress Updates** (2026-02-18)
  - **Continuous time updates** - time updates every second during the entire backup process
  - **Download speed** - display of MB/s during Gitea dump file downloads
  - **ETA (Estimated Time to Arrival)** - estimated completion time for Gitea dump downloads
  - **Threading optimizations**
    - Separate progress thread runs during the entire backup process
    - Thread-safe progress updates using `asyncio.run_coroutine_threadsafe()`
    - Event loop management for proper communication between threads
  - **SFTP progress callback** - real-time file download monitoring
  - **GUI display:**
    - Time: "1s", "5s", "1m 23s" - updates every second
    - Speed: "12.5 MB/s", "calculating..." - displayed during download
    - ETA: "2s", "1m 15s" - estimated completion time
  - **Backend improvements:**
    - Local files: Non-blocking progress updates every second
    - Remote files: Non-blocking SSH channel reading with progress updates
    - Gitea: Separate progress thread for the entire process (dump, download, upload, cleanup)
    - Databases: Time updates prepared (implementation in the next version)
  - **Optimizations:**
    - Progress updates are sent only every 1 second (do not overload WebSocket)
    - Global variables (`current_progress`, `current_message`, `current_speed`, `current_eta`) for communication between threads
    - Automatic progress data cleanup after 5 seconds
- **Authentication and User Management**
  - Session-based authentication with bcrypt password hashing
  - PostgreSQL database for users
  - Default admin user (admin/admin)
  - Password change option for each user
  - Admin can add/delete users and reset passwords
  - Login page with modern design
  - Automatic redirect to login for unauthorized users
  - Session cookies with configurable timeout
  - Protection of all endpoints - requires login
- **Backup History in PostgreSQL**
  - Automatic recording of each backup to the database
  - Stores: name, type, status, start/end, duration, size, file count
  - Record of who initiated the backup (user_id)
  - API endpoint `/api/backup-history` for retrieving history
  - API endpoint `/api/backup-statistics` for statistics
  - Long-term monitoring and reporting
  - Filtering by backup type and name
- **Notification System**
  - Support for Email (SMTP)
  - Support for Webhook (custom HTTP)
  - Support for Slack (webhook)
  - Support for Discord (webhook)
  - Configurable when to send: on success/error
  - Filtering by backup type and name
  - Admin page `/notifications` for notification management
  - Enable/disable notifications without deleting them
  - API endpoints for CRUD operations with notifications
- **Temporary Restore Target Change**
  - Option to change target path for file restore
  - Option to change target database for database restore
  - Option to change target path for Gitea restore
  - Temporary paths stored in sessionStorage (automatically cleared after restore)
  - Modal window for setting temporary path
  - Visual highlighting of temporary paths (blue color, bold text)
- **Progress Indicator for Restore**
  - Real-time progress bar for file restore
  - Real-time progress bar for database restore
  - Real-time progress bar for Gitea restore
  - WebSocket communication for live updates
  - Green progress bar for successful completion
  - Red progress bar only for errors
  - Automatic progress bar hiding after 5 seconds
  - Debug logging to console for diagnostics
- Selective backup using checkboxes in configuration
- "description" field for each backup item (files, databases, Gitea)
- Multi-backup progress modal with visual progress indicator
- Audit log export to CSV format
- Visual marking of selected items in dashboard (green color)
- Display of last successful backup in Info dialog
- API endpoint `/config/update-selection` for saving selection
- API endpoint `/config/update-description` for saving descriptions
- API endpoint `/audit/export` for CSV export
- Modal dialog for editing item descriptions
- Color coding of item status during multi-backup (gray/blue/green/red)

### Changed
- **Backup restore now uses background tasks**
  - `/restore/files/{backup_name}` endpoint updated to async processing
  - `/restore/database/{database_name}` endpoint updated to async processing
  - Both restores now support progress tracking via WebSocket
- **Backend extended with new parameters**
  - `restore_database()` accepts `target_database` parameter for alternative database
  - `restore_gitea()` accepts `restore_path` parameter for alternative path
  - `restore_files()` already had `restore_path`, now fully utilized
- "Backup All" button renamed to "Backup Selected"
- "Backup Selected" button color changed to red (btn-danger)
- Checkboxes moved from dashboard to configuration for better readability
- Item selection is saved to `backup_config.yaml` and persists after restart
- CSV export uses `QUOTE_ALL` for proper handling of special characters

### Fixed
- Issue with CSV export where values were incorrectly split
- Progress bar displayed incorrect color (red instead of green) on successful restore
- Progress bar did not use the correct key (`progress` instead of `percentage`) from WebSocket messages
- Temporary paths are automatically cleared after successful restore
- **Progress bar cross-contamination between pages** (2026-02-19)
  - When navigating from index.html (backup) to restore.html (restore) during backup, the backup progress was displayed instead of restore progress
  - Both pages received all WebSocket updates without filtering
  - Added filtering in `handleProgressUpdate()`:
    - `index.html` ignores updates with `task_id` not starting with `backup_`
    - `restore.html` ignores updates with `task_id` not starting with `restore_`
  - Each page now displays only its own progress updates

## [1.0.0] - 2026-02-14

### Added
- Basic backup system functionality
- Web interface built on FastAPI and Bootstrap 5
- File backup (local and remote)
  - Two modes: sync and incremental
  - Real-time progress monitoring
  - Option to cancel a running backup
- PostgreSQL database backup
  - Support for local and remote databases
  - pg_dump with timestamp
  - Optional compression
- Gitea instance backup
  - Official `gitea dump` command
  - SSH with passwords (no SSH keys needed)
  - Sudo without sudoers configuration
- Backup restore
  - File restore from snapshots (incremental) or current version (sync)
  - Database restore from SQL dumps
  - Gitea restore from dump files
- Wake-on-LAN functionality
  - Automatic waking of powered-off servers
  - Status detection using nmap
  - Support for backup server, database servers, and Gitea servers
- Real-time progress tracking
  - WebSocket communication
  - Progress bar with percentages
  - Transfer speed display (MB/s)
  - Elapsed time
- Audit logging
  - SQLite database for persistent storage
  - Recording of all actions with details
  - Filtering by action type and status
  - Pagination (20 records per page)
- Statistics
  - Backup success charts
  - Period selection (7, 10, 20, 40, 60 days)
  - Backups by day chart
  - Actions by type chart
- Configuration page
  - Backup server management
  - File, database, and Gitea instance management
  - Server status verification
  - Wake-on-LAN buttons
- YAML configuration
  - Human-readable format
  - Support for remote and local sources
  - Configuration stored in `config/backup_config.yaml`
- Docker support
  - Dockerfile for containerization
  - docker-compose.yml for easy deployment
  - Host network mode for WOL and nmap
  - Volume mapping for flexibility
- Offline support
  - All libraries are local (Bootstrap, Chart.js, icons)
  - Works without internet connection
- Security features
  - Pydantic validation of all inputs
  - Audit log for all operations
  - SSH timeout protection
  - Path traversal protection
- Optimizations
  - Low I/O priority (ionice -c3)
  - Low CPU priority (nice -n 19)
  - Optimized rsync with `--info=progress2`
  - Hardlinks for incremental backups
  - Progress updates every 3 seconds
- Backup metadata
  - `.backup-info` directory for metadata
  - JSON format for machine-readable data
  - INI-like format for human-readable data
  - Information about source, target, statistics
- API endpoints
  - RESTful API for all operations
  - Swagger UI documentation (`/docs`)
  - WebSocket endpoint for progress updates
- Documentation
  - Comprehensive README.md
  - Installation and configuration guide
  - API usage examples
  - Troubleshooting
  - Security recommendations

### Technical Details
- **Backend**: FastAPI, Python 3.11+
- **Frontend**: Bootstrap 5, Vanilla JavaScript, Chart.js
- **Database**:
  - PostgreSQL (users, backup history, notifications)
  - SQLite (audit logs)
- **Config**: PyYAML, .env (secrets)
- **Auth**: bcrypt, itsdangerous (session cookies)
- **Notifications**: aiohttp (async HTTP client), smtplib (email)
- **Tools**: rsync, pg_dump, psql, nmap, wakeonlan, sshpass
- **Container**: Docker, Docker Compose
- **Web Server**: uvicorn (ASGI)

### Changed
- **Database extended with PostgreSQL**
  - SQLAlchemy ORM for async database operations
  - asyncpg driver for PostgreSQL
  - Automatic table initialization at startup
- **BackupResult model extended**
  - Added `files_count` - number of transferred files
  - Added `destination` - backup destination path
- **Security improved**
  - Passwords for database and secret key in `.env` file
  - `.env` is excluded from git repository
  - `.env.example` as a template for configuration

### Known Limitations
- Support only for PostgreSQL databases (MySQL/MongoDB planned)
- No support for Windows backup servers
- Passwords in YAML still plain text (for production, secrets management recommended)
- No support for automatic backup (scheduler) - must be external
- Notifications support only SMTP, webhook, Slack, and Discord (Teams, Telegram planned)

## [0.9.0] - 2026-01-15

### Added
- Initial prototype
- Basic file backup using rsync
- Minimal web interface
- YAML configuration

### Known Issues
- No real-time progress
- No audit log
- No database support
- No backup restore

---

## Examples of Changes for Future Versions

### [1.1.0] - TBD (Planned)

#### Planned Features
- [ ] MySQL/MariaDB support
- [ ] MongoDB support
- [x] Email notifications - **IMPLEMENTED**
- [x] Slack webhook notifications - **IMPLEMENTED**
- [x] Discord webhook notifications - **IMPLEMENTED**
- [ ] Microsoft Teams notifications
- [ ] Telegram notifications
- [ ] Automatic backup (scheduler)
- [ ] Retention policies (automatic deletion of old backups)
- [ ] Backup encryption (GPG)
- [ ] Bandwidth limiting
- [x] Multi-user support with authentication - **IMPLEMENTED**
- [ ] Role-based access control (RBAC) - partial (admin/user)
- [ ] API tokens for automation
- [ ] Backup verification (checksum)
- [ ] Incremental database backups
- [ ] Cloud storage support (S3, GCS, Azure)
- [ ] Backup rotation policies
- [ ] Custom scripts pre/post backup hooks
- [ ] Dashboard metrics (Prometheus/Grafana)
- [x] Backup history tracking - **IMPLEMENTED**
- [ ] Backup trend analysis and charts
- [ ] Alerting on repeated errors

#### Possible Improvements
- Progress tracking refactoring
- Parallel backup (not sequential)
- Better error recovery
- Automatic retry on failure
- Data deduplication
- Incremental forever strategy
- Better logging (structured logging)
- Health checks for backups
- Alerting system
- Backup consistency checks

---

## Changelog Format Guide

### Categories
- `Added` - New features
- `Changed` - Changes in existing functionality
- `Deprecated` - Features that will be removed
- `Removed` - Removed features
- `Fixed` - Bug fixes
- `Security` - Security fixes

### Version Numbering
- **MAJOR** version when you make incompatible API changes
- **MINOR** version when you add functionality in a backwards compatible manner
- **PATCH** version when you make backwards compatible bug fixes

Example: `1.2.3`
- `1` = Major version
- `2` = Minor version
- `3` = Patch version
