"""
Manager for writing backup history to database
"""
import logging
from datetime import datetime
from typing import Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func, desc

from app.database import BackupHistory

logger = logging.getLogger(__name__)


class BackupHistoryManager:
    """Manager for backup history"""

    @staticmethod
    async def create_backup_entry(
        db: AsyncSession,
        backup_name: str,
        backup_type: str,
        user_id: Optional[int] = None
    ) -> BackupHistory:
        """
        Creates a new backup record in running state

        Returns:
            BackupHistory object
        """
        try:
            entry = BackupHistory(
                backup_name=backup_name,
                backup_type=backup_type,
                status="running",
                started_at=datetime.utcnow(),
                user_id=user_id
            )

            db.add(entry)
            await db.commit()
            await db.refresh(entry)

            logger.info(f"Created history record: {backup_name} (ID: {entry.id})")
            return entry

        except Exception as e:
            logger.error(f"Error creating history record: {e}")
            await db.rollback()
            raise

    @staticmethod
    async def update_backup_entry(
        db: AsyncSession,
        entry_id: int,
        status: str,
        duration_seconds: Optional[int] = None,
        size_bytes: Optional[int] = None,
        files_count: Optional[int] = None,
        source_host: Optional[str] = None,
        destination_path: Optional[str] = None,
        error_message: Optional[str] = None,
        details: Optional[str] = None
    ):
        """
        Updates backup record after completion
        """
        try:
            result = await db.execute(
                select(BackupHistory).where(BackupHistory.id == entry_id)
            )
            entry = result.scalar_one_or_none()

            if not entry:
                logger.error(f"History record {entry_id} was not found")
                return

            entry.status = status
            entry.completed_at = datetime.utcnow()

            if duration_seconds is not None:
                entry.duration_seconds = duration_seconds
            if size_bytes is not None:
                entry.size_bytes = size_bytes
            if files_count is not None:
                entry.files_count = files_count
            if source_host is not None:
                entry.source_host = source_host
            if destination_path is not None:
                entry.destination_path = destination_path
            if error_message is not None:
                entry.error_message = error_message
            if details is not None:
                entry.details = details

            await db.commit()

            logger.info(f"Updated history record: {entry.backup_name} (status: {status})")

        except Exception as e:
            logger.error(f"Error updating history record: {e}")
            await db.rollback()

    @staticmethod
    async def get_recent_backups(
        db: AsyncSession,
        limit: int = 50,
        backup_type: Optional[str] = None,
        backup_name: Optional[str] = None
    ):
        """Gets recent backups"""
        try:
            query = select(BackupHistory).order_by(desc(BackupHistory.started_at))

            # Filters
            filters = []
            if backup_type:
                filters.append(BackupHistory.backup_type == backup_type)
            if backup_name:
                filters.append(BackupHistory.backup_name == backup_name)

            if filters:
                query = query.where(and_(*filters))

            query = query.limit(limit)

            result = await db.execute(query)
            return result.scalars().all()

        except Exception as e:
            logger.error(f"Error getting history: {e}")
            return []

    @staticmethod
    async def get_statistics(db: AsyncSession) -> Dict[str, Any]:
        """Gets backup statistics"""
        try:
            # Count of successful vs. failed
            result = await db.execute(
                select(
                    BackupHistory.status,
                    func.count(BackupHistory.id).label('count')
                ).group_by(BackupHistory.status)
            )
            status_counts = {row.status: row.count for row in result}

            # Total backup size
            result = await db.execute(
                select(func.sum(BackupHistory.size_bytes))
            )
            total_size = result.scalar() or 0

            # Average duration
            result = await db.execute(
                select(func.avg(BackupHistory.duration_seconds))
                .where(BackupHistory.status == "success")
            )
            avg_duration = result.scalar() or 0

            # Total backup count
            result = await db.execute(
                select(func.count(BackupHistory.id))
            )
            total_count = result.scalar() or 0

            return {
                "total_backups": total_count,
                "successful": status_counts.get("success", 0),
                "failed": status_counts.get("error", 0),
                "total_size_bytes": int(total_size),
                "average_duration_seconds": int(avg_duration)
            }

        except Exception as e:
            logger.error(f"Error getting statistics: {e}")
            return {
                "total_backups": 0,
                "successful": 0,
                "failed": 0,
                "total_size_bytes": 0,
                "average_duration_seconds": 0
            }


# Singleton instance
backup_history_manager = BackupHistoryManager()
