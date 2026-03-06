import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from enum import Enum


class AuditAction(str, Enum):
    """Audit action types"""
    BACKUP_FILES = "backup_files"
    BACKUP_DATABASE = "backup_database"
    BACKUP_ALL = "backup_all"
    SERVER_WAKE = "server_wake"
    SERVER_STATUS_CHECK = "server_status_check"
    DATABASE_WAKE = "database_wake"
    DATABASE_STATUS_CHECK = "database_status_check"
    FILE_INFO = "file_info"
    CONFIG_RELOAD = "config_reload"


class AuditLogger:
    """Audit logger for logging all actions in the system"""

    def __init__(self, log_file: str = "logs/audit.log"):
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(exist_ok=True)

        # Create logger for audit
        self.logger = logging.getLogger("audit")
        self.logger.setLevel(logging.INFO)

        # File handler for audit log
        handler = logging.FileHandler(self.log_file)
        handler.setFormatter(logging.Formatter('%(message)s'))

        # Remove existing handlers to prevent duplicates
        self.logger.handlers.clear()
        self.logger.addHandler(handler)

    def log(
        self,
        action: AuditAction,
        success: bool,
        details: Optional[Dict] = None,
        user: str = "system",
        ip_address: Optional[str] = None
    ):
        """
        Logs an audit record

        Args:
            action: Action type
            success: Whether the action was successful
            details: Action details
            user: User who performed the action
            ip_address: User's IP address
        """
        entry = {
            "timestamp": datetime.now().isoformat(),
            "action": action.value,
            "success": success,
            "user": user,
            "ip_address": ip_address,
            "details": details or {}
        }

        # Log as JSON
        self.logger.info(json.dumps(entry))

    def get_recent_logs(self, limit: int = 100) -> List[Dict]:
        """
        Gets the last N records from audit log

        Args:
            limit: Number of records

        Returns:
            List of audit records
        """
        if not self.log_file.exists():
            return []

        logs = []

        try:
            with open(self.log_file, 'r') as f:
                # Read from end of file
                lines = f.readlines()

                # Take last N lines
                recent_lines = lines[-limit:] if len(lines) > limit else lines

                # Reverse so newest are first
                recent_lines.reverse()

                for line in recent_lines:
                    try:
                        log_entry = json.loads(line.strip())
                        logs.append(log_entry)
                    except json.JSONDecodeError:
                        continue

        except Exception as e:
            logging.error(f"Error reading audit log: {str(e)}")

        return logs

    def get_statistics(self, days: int = 7) -> Dict:
        """
        Gets statistics from audit log for the last N days

        Args:
            days: Number of days

        Returns:
            Statistics
        """
        if not self.log_file.exists():
            return {
                "total_actions": 0,
                "successful_actions": 0,
                "failed_actions": 0,
                "success_rate": 0,
                "actions_by_type": {},
                "backups_by_day": []
            }

        from datetime import timedelta

        cutoff_date = datetime.now() - timedelta(days=days)

        total = 0
        successful = 0
        failed = 0
        actions_by_type = {}
        backups_by_day = {}

        try:
            with open(self.log_file, 'r') as f:
                for line in f:
                    try:
                        entry = json.loads(line.strip())
                        entry_date = datetime.fromisoformat(entry['timestamp'])

                        # Only records from the last N days
                        if entry_date < cutoff_date:
                            continue

                        total += 1

                        if entry['success']:
                            successful += 1
                        else:
                            failed += 1

                        # Action count by type
                        action_type = entry['action']
                        actions_by_type[action_type] = actions_by_type.get(action_type, 0) + 1

                        # Backups by day
                        if action_type.startswith('backup_'):
                            day_key = entry_date.strftime('%Y-%m-%d')
                            if day_key not in backups_by_day:
                                backups_by_day[day_key] = {"successful": 0, "failed": 0}

                            if entry['success']:
                                backups_by_day[day_key]["successful"] += 1
                            else:
                                backups_by_day[day_key]["failed"] += 1

                    except (json.JSONDecodeError, KeyError):
                        continue

        except Exception as e:
            logging.error(f"Error getting statistics: {str(e)}")

        success_rate = (successful / total * 100) if total > 0 else 0

        # Convert backups_by_day to list
        backups_by_day_list = [
            {"date": k, **v} for k, v in sorted(backups_by_day.items())
        ]

        return {
            "total_actions": total,
            "successful_actions": successful,
            "failed_actions": failed,
            "success_rate": round(success_rate, 2),
            "actions_by_type": actions_by_type,
            "backups_by_day": backups_by_day_list
        }

    def clear_logs(self) -> bool:
        """
        Deletes all audit logs

        Returns:
            True if deletion was successful, otherwise False
        """
        try:
            if self.log_file.exists():
                # Create backup before deletion
                backup_file = self.log_file.parent / f"audit_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

                # Copy existing log to backup
                import shutil
                shutil.copy2(self.log_file, backup_file)

                # Clear audit log contents
                with open(self.log_file, 'w') as f:
                    pass  # Empty file

                logging.info(f"Audit log was deleted. Backup created: {backup_file}")

                # Log this action
                self.log(
                    AuditAction.CONFIG_RELOAD,  # Use existing action or create new one
                    success=True,
                    details={"action": "clear_audit_log", "backup_file": str(backup_file)},
                    user="admin"
                )

                return True
            else:
                return True  # Log doesn't exist, consider it a success

        except Exception as e:
            logging.error(f"Error deleting audit log: {str(e)}")
            return False


# Singleton instance
audit_logger = AuditLogger()
