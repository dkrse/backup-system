# System Diagrams

This document contains Mermaid diagrams describing the architecture and processes of the backup system.

## Contents
1. [Overall Architecture](#overall-architecture)
2. [Component Diagram](#component-diagram)
3. [File Backup Flow (local)](#file-backup-flow-local)
4. [File Backup Flow (remote)](#file-backup-flow-remote)
5. [Database Backup Flow](#database-backup-flow)
6. [Selective Backup Flow](#selective-backup-flow)
7. [WebSocket Communication](#websocket-communication)
8. [Audit Logging Process](#audit-logging-process)
9. [Backup State Diagram](#backup-state-diagram)
10. [Configuration Flow](#configuration-flow)

---

## Overall Architecture

```mermaid
graph TB
    subgraph "Frontend"
        UI[Bootstrap UI]
        WS_CLIENT[WebSocket Client]
        AJAX[AJAX/Fetch API]
    end

    subgraph "FastAPI Backend"
        API[API Endpoints]
        BG[Background Tasks]
        WS_SERVER[WebSocket Server]
        JINJA[Jinja2 Templates]
    end

    subgraph "Core Services"
        BM[Backup Manager]
        CM[Config Manager]
        SM[Server Manager]
        FM[File Manager]
        AL[Audit Logger]
        PM[Progress Manager]
    end

    subgraph "External Tools"
        RSYNC[rsync]
        PGDUMP[pg_dump]
        NMAP[nmap]
        WOL[wakeonlan]
        SSH[SSH/sshpass]
    end

    subgraph "Storage"
        YAML[backup_config.yaml]
        SQLITE[audit.db]
        LOGS[backup.log]
    end

    subgraph "Remote Servers"
        BS[Backup Server]
        SS[Source Servers]
        DBS[Database Servers]
        GS[Gitea Servers]
    end

    UI --> AJAX
    UI --> WS_CLIENT
    AJAX --> API
    WS_CLIENT <--> WS_SERVER
    API --> JINJA
    API --> BG

    BG --> BM
    BG --> SM
    BG --> FM
    API --> CM
    API --> AL

    BM --> RSYNC
    BM --> PGDUMP
    BM --> SSH
    SM --> NMAP
    SM --> WOL
    FM --> SSH

    CM <--> YAML
    AL <--> SQLITE
    BM --> LOGS

    WS_SERVER <--> PM
    PM <--> BM

    RSYNC --> BS
    RSYNC --> SS
    SSH --> DBS
    SSH --> GS
    PGDUMP --> DBS

    style UI fill:#e1f5ff
    style API fill:#fff3e0
    style BM fill:#f3e5f5
    style YAML fill:#e8f5e9
    style SQLITE fill:#e8f5e9
```

---

## Component Diagram

```mermaid
graph LR
    subgraph "app/"
        MAIN[main.py FastAPI App]
        BACKUP[backup.py Backup Manager]
        CONFIG[config.py Config Manager]
        SERVER[server_manager.py Server Manager]
        FILE[file_manager.py File Manager]
        AUDIT[audit_logger.py Audit Logger]
        PROGRESS[progress_manager.py Progress Manager]
        MODELS[models.py Pydantic Models]
    end

    subgraph "templates/"
        INDEX[index.html]
        CONF[config.html]
        RESTORE[restore.html]
        AUDITHTML[audit.html]
        STATS[statistics.html]
    end

    subgraph "static/"
        CSS[Bootstrap CSS]
        JS[Bootstrap JS Chart.js]
        ICONS[Bootstrap Icons]
    end

    MAIN --> BACKUP
    MAIN --> CONFIG
    MAIN --> SERVER
    MAIN --> FILE
    MAIN --> AUDIT
    MAIN --> PROGRESS
    MAIN --> MODELS

    BACKUP --> MODELS
    CONFIG --> MODELS
    BACKUP --> PROGRESS

    MAIN --> INDEX
    MAIN --> CONF
    MAIN --> RESTORE
    MAIN --> AUDITHTML
    MAIN --> STATS

    INDEX --> CSS
    INDEX --> JS
    INDEX --> ICONS

    style MAIN fill:#ffeb3b
    style BACKUP fill:#ff9800
    style CONFIG fill:#4caf50
    style AUDIT fill:#2196f3
```

---

## File Backup Flow (local)

```mermaid
sequenceDiagram
    participant User
    participant UI as Web UI
    participant API as FastAPI
    participant BG as Background Task
    participant BM as Backup Manager
    participant RSYNC as rsync
    participant WS as WebSocket
    participant BS as Backup Server
    participant AL as Audit Logger

    User->>UI: Click "Backup"
    UI->>API: POST /backup/files/{name}
    API->>API: Configuration validation
    API->>BG: Start background task
    API-->>UI: 202 Accepted (task_id)

    BG->>BM: backup_files()
    BM->>BM: Create rsync command
    BM->>RSYNC: Start process

    loop Every 3 seconds
        RSYNC-->>BM: Progress update
        BM->>WS: send_progress()
        WS-->>UI: Progress data
        UI->>UI: Update progress bar
    end

    RSYNC->>BS: Copy files
    BS-->>RSYNC: Success
    RSYNC-->>BM: Completed

    BM->>AL: log(BACKUP_FILES, success)
    AL->>AL: Write to SQLite

    BM->>WS: send_complete()
    WS-->>UI: Completed message
    UI->>UI: Display success
```

---

## File Backup Flow (remote)

```mermaid
sequenceDiagram
    participant User
    participant UI as Web UI
    participant API as FastAPI
    participant BG as Background Task
    participant BM as Backup Manager
    participant SSH as SSH Client
    participant SS as Source Server
    participant RSYNC as rsync (remote)
    participant BS as Backup Server
    participant WS as WebSocket

    User->>UI: Click "Backup"
    UI->>API: POST /backup/files/{name}
    API->>BG: Start background task
    API-->>UI: 202 Accepted

    BG->>BM: backup_files()
    BM->>SSH: SSH connection to Source Server
    SSH->>SS: Authentication
    SS-->>SSH: Success

    BM->>SS: Start rsync command
    SS->>RSYNC: rsync start

    loop Progress monitoring
        RSYNC-->>SS: Progress
        SS-->>BM: Progress via SSH
        BM->>WS: send_progress()
        WS-->>UI: Update
    end

    RSYNC->>BS: Copy files
    BS-->>RSYNC: Success
    RSYNC-->>SS: Completed
    SS-->>BM: Success

    BM->>WS: send_complete()
    WS-->>UI: Completed
```

---

## Database Backup Flow

```mermaid
sequenceDiagram
    participant User
    participant UI as Web UI
    participant API as FastAPI
    participant BM as Backup Manager
    participant SSH as SSH Client
    participant DBS as Database Server
    participant PGDUMP as pg_dump
    participant LOCAL as Local Storage
    participant BS as Backup Server
    participant AL as Audit Logger

    User->>UI: Click "Backup Database"
    UI->>API: POST /backup/database/{name}
    API->>BM: backup_database()

    alt Remote database
        BM->>SSH: SSH connection
        SSH->>DBS: Authentication
        BM->>DBS: pg_dump command
        DBS->>PGDUMP: Dump database
        PGDUMP-->>BM: SQL dump (via SSH)
    else Local database
        BM->>PGDUMP: pg_dump locally
        PGDUMP-->>BM: SQL dump
    end

    BM->>LOCAL: Save temporarily
    BM->>BS: SFTP upload
    BS-->>BM: Success
    BM->>LOCAL: Delete temporary file

    BM->>AL: log(BACKUP_DATABASE, success)
    AL->>AL: SQLite write

    BM-->>API: BackupResult
    API-->>UI: JSON response
    UI->>UI: Display result
```

---

## Selective Backup Flow

```mermaid
flowchart TD
    START([User clicks Backup Selected])

    LOAD[Load configuration]
    FILTER[Filter items selected_for_backup true]

    CHECK{Anything selected?}
    ERROR_EMPTY[Error: No items selected]

    MODAL[Display multi-backup modal]
    INIT_PROGRESS[Initialize progress tracking]

    LOOP_START{Next item?}

    SET_PROGRESS[Set status in_progress]
    BACKUP[Backup item]

    SUCCESS{Success?}
    SET_COMPLETE[Status completed Color green]
    SET_ERROR[Status error Color red]

    UPDATE_OVERALL[Update overall progress bar]

    LOOP_END[Next item]

    COMPLETE[All items completed]
    CLOSE_MODAL[Close modal]

    END([End])

    START --> LOAD
    LOAD --> FILTER
    FILTER --> CHECK

    CHECK -->|No| ERROR_EMPTY
    CHECK -->|Yes| MODAL

    MODAL --> INIT_PROGRESS
    INIT_PROGRESS --> LOOP_START

    LOOP_START -->|Yes| SET_PROGRESS
    SET_PROGRESS --> BACKUP

    BACKUP --> SUCCESS
    SUCCESS -->|Yes| SET_COMPLETE
    SUCCESS -->|No| SET_ERROR

    SET_COMPLETE --> UPDATE_OVERALL
    SET_ERROR --> UPDATE_OVERALL

    UPDATE_OVERALL --> LOOP_END
    LOOP_END --> LOOP_START

    LOOP_START -->|No| COMPLETE
    COMPLETE --> CLOSE_MODAL
    CLOSE_MODAL --> END
    ERROR_EMPTY --> END

    style START fill:#4caf50
    style END fill:#f44336
    style SUCCESS fill:#ff9800
    style SET_COMPLETE fill:#8bc34a
    style SET_ERROR fill:#f44336
```

---

## WebSocket Communication

```mermaid
sequenceDiagram
    participant UI as Web UI
    participant WS_SERVER as WebSocket Server
    participant PM as Progress Manager
    participant BM as Backup Manager
    participant TASK as Background Task

    UI->>WS_SERVER: WebSocket connection
    WS_SERVER->>PM: Register client

    Note over UI,PM: Keepalive
    loop Every 30s
        UI->>WS_SERVER: ping
        WS_SERVER-->>UI: pong
    end

    Note over TASK,UI: Backup starts
    TASK->>BM: backup_files
    BM->>PM: send_progress 0% Starting
    PM->>WS_SERVER: Broadcast progress
    WS_SERVER-->>UI: percent 0 status running

    loop Every 3 seconds
        BM->>PM: send_progress N% message
        PM->>WS_SERVER: Broadcast
        WS_SERVER-->>UI: Progress update
        UI->>UI: Update UI
    end

    BM->>PM: send_complete success message
    PM->>WS_SERVER: Broadcast completed
    WS_SERVER-->>UI: status completed
    UI->>UI: Display result

    alt User leaves page
        UI->>WS_SERVER: Disconnect
        WS_SERVER->>PM: Unregister client
    end
```

---

## Audit Logging Process

```mermaid
flowchart LR
    subgraph "Trigger Events"
        E1[File Backup]
        E2[Database Backup]
        E3[Wake-on-LAN]
        E4[Status Check]
        E5[Config Reload]
    end

    subgraph "Audit Logger"
        LOG[audit_logger.log]
        VALIDATE[Data Validation]
        ENRICH[Enrich with Timestamp IP]
    end

    subgraph "Storage"
        SQLITE[SQLite DB audit.db]
        MEM[In-memory Cache]
    end

    subgraph "Retrieval"
        GET[get_recent_logs]
        STATS[get_statistics]
        EXPORT[Export CSV]
    end

    subgraph "UI"
        AUDIT_PAGE[Audit Page]
        STATS_PAGE[Statistics]
        CSV_FILE[CSV File]
    end

    E1 --> LOG
    E2 --> LOG
    E3 --> LOG
    E4 --> LOG
    E5 --> LOG

    LOG --> VALIDATE
    VALIDATE --> ENRICH
    ENRICH --> SQLITE
    ENRICH --> MEM

    SQLITE --> GET
    SQLITE --> STATS
    SQLITE --> EXPORT

    GET --> AUDIT_PAGE
    STATS --> STATS_PAGE
    EXPORT --> CSV_FILE

    style LOG fill:#2196f3
    style SQLITE fill:#4caf50
    style EXPORT fill:#ff9800
```

---

## Backup State Diagram

```mermaid
stateDiagram-v2
    [*] --> Idle

    Idle --> Validating: User clicks Backup

    Validating --> WakingServer: Server offline WOL enabled
    Validating --> Preparing: Server online
    Validating --> Error: Validation failed

    WakingServer --> WaitingForServer: WOL packet sent
    WaitingForServer --> Preparing: Server online
    WaitingForServer --> Error: Timeout

    Preparing --> Running: Start rsync pg_dump

    Running --> Running: Progress update
    Running --> Cancelling: User clicks Cancel
    Running --> Completed: Success
    Running --> Error: Error

    Cancelling --> Cancelled: Process terminated

    Completed --> AuditLog: Write log
    Error --> AuditLog: Write log
    Cancelled --> AuditLog: Write log

    AuditLog --> Idle

    note right of Running
        WebSocket progress updates every 3 seconds
    end note

    note right of AuditLog
        SQLite write + in-memory cache
    end note
```

---

## Configuration Flow

```mermaid
flowchart TD
    START([Application Start])

    LOAD[Config Manager Load YAML]
    EXISTS{backup_config.yaml exists?}

    CREATE_DEFAULT[Create default configuration]
    VALIDATE[Pydantic validation]

    VALID{Valid configuration?}
    ERROR[Error: Invalid configuration]

    LOAD_TO_MEM[Load into memory]

    APP_READY[Application ready]

    subgraph "Runtime Operations"
        USER_CHANGE[User changes configuration in UI]

        UPDATE_SELECT[POST /config/update-selection]
        UPDATE_DESC[POST /config/update-description]

        UPDATE_YAML[Update YAML]
        RELOAD[Reload config]
    end

    START --> LOAD
    LOAD --> EXISTS

    EXISTS -->|No| CREATE_DEFAULT
    EXISTS -->|Yes| VALIDATE
    CREATE_DEFAULT --> VALIDATE

    VALIDATE --> VALID
    VALID -->|No| ERROR
    VALID -->|Yes| LOAD_TO_MEM

    LOAD_TO_MEM --> APP_READY

    APP_READY -.-> USER_CHANGE
    USER_CHANGE --> UPDATE_SELECT
    USER_CHANGE --> UPDATE_DESC

    UPDATE_SELECT --> UPDATE_YAML
    UPDATE_DESC --> UPDATE_YAML

    UPDATE_YAML --> RELOAD
    RELOAD --> LOAD_TO_MEM

    ERROR --> START

    style START fill:#4caf50
    style ERROR fill:#f44336
    style APP_READY fill:#2196f3
    style UPDATE_YAML fill:#ff9800
```

---

## Deployment Diagram (Docker)

```mermaid
graph TB
    subgraph "Docker Host"
        subgraph "backup-system container"
            APP[FastAPI App port 8301]
            PYTHON[Python 3.9+]
            TOOLS[rsync pg_dump nmap wakeonlan]
        end

        subgraph "Volumes"
            V_CONFIG[./config]
            V_LOGS[./logs]
            V_BACKUPS[./backups]
            V_DATA["/mnt/data read-only"]
            V_HOME["/home read-write"]
        end

        NETWORK[Host Network Mode]
    end

    subgraph "External"
        BROWSER[Web Browser port 8301]

        subgraph "Remote Servers"
            BS[Backup Server FreeBSD]
            SS[Source Servers Linux]
            DBS[Database Servers PostgreSQL]
            GS[Gitea Servers]
        end
    end

    BROWSER -->|HTTP/WS| NETWORK
    NETWORK --> APP

    APP --> V_CONFIG
    APP --> V_LOGS
    APP --> V_BACKUPS
    APP --> V_DATA
    APP --> V_HOME

    TOOLS -->|rsync| BS
    TOOLS -->|SSH| SS
    TOOLS -->|SSH| DBS
    TOOLS -->|SSH| GS

    TOOLS -->|WOL broadcast| NETWORK
    NETWORK -->|Magic packet| BS
    NETWORK -->|Magic packet| SS

    style APP fill:#2196f3
    style BROWSER fill:#4caf50
    style BS fill:#ff9800
```

---

## Class Diagram (simplified)

```mermaid
classDiagram
    class BackupConfig {
        +BackupServer backup_server
        +List~FileBackup~ file_backups
        +List~Database~ databases
        +List~Gitea~ giteas
        +Settings settings
    }

    class FileBackup {
        +str name
        +str source_path
        +str backup_mode
        +bool enabled
        +bool selected_for_backup
        +str description
        +str ssh_host
        +str ssh_username
        +str ssh_password
        +str mac_address
    }

    class Database {
        +str name
        +str type
        +str host
        +int port
        +str username
        +str password
        +str database_name
        +bool enabled
        +bool selected_for_backup
        +str description
        +str ssh_host
        +str mac_address
    }

    class Gitea {
        +str name
        +str ssh_host
        +str ssh_username
        +str ssh_password
        +str sudo_password
        +str gitea_user
        +str gitea_path
        +str config_path
        +str backup_temp_dir
        +bool enabled
        +bool selected_for_backup
        +str description
        +str mac_address
    }

    class BackupResult {
        +str name
        +str backup_type
        +bool success
        +str message
        +datetime timestamp
        +int bytes_transferred
        +float duration_seconds
    }

    class BackupManager {
        +BackupConfig config
        +ProgressManager progress_manager
        +backup_files(FileBackup) BackupResult
        +backup_database(Database) BackupResult
        +backup_gitea(Gitea) BackupResult
        +backup_selected() List~BackupResult~
        +backup_all() List~BackupResult~
    }

    class ConfigManager {
        +str config_path
        +BackupConfig config
        +load_config() BackupConfig
        +save_config(BackupConfig)
        +reload_config()
    }

    class AuditLogger {
        +str db_path
        +log(action, success, details)
        +get_recent_logs(limit) List
        +get_statistics(days) Dict
    }

    BackupConfig "1" *-- "many" FileBackup
    BackupConfig "1" *-- "many" Database
    BackupConfig "1" *-- "many" Gitea

    BackupManager --> BackupConfig
    BackupManager --> BackupResult

    ConfigManager --> BackupConfig

    AuditLogger ..> BackupResult : logs
```

---

## Legend

### Colors in Diagrams
- Blue - Core components (API, services)
- Green - Input/output points (UI, storage)
- Orange - Critical operations (backup, export)
- Yellow - Main entry points
- Red - Errors

### Symbols
- `[]` - Process/component
- `()` - Start/end
- `{}` - Decision
- `[()]` - Database/storage
- `<>` - Input/output

---

## How to View Diagrams

You can view these Mermaid diagrams in:

1. **GitHub/GitLab** - Automatically render Mermaid in Markdown
2. **VS Code** - Install the "Markdown Preview Mermaid Support" extension
3. **Online** - https://mermaid.live/
4. **Documentation tools** - MkDocs, Docusaurus, GitBook

## Additional Resources

- [Mermaid documentation](https://mermaid.js.org/)
- [Mermaid live editor](https://mermaid.live/)
- [Diagram examples](https://mermaid.js.org/syntax/examples.html)
