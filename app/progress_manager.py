import asyncio
import json
import logging
from typing import Dict, Set
from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ProgressManager:
    """Manager for WebSocket connections and progress updates"""

    def __init__(self):
        # Active WebSocket connections
        self.active_connections: Set[WebSocket] = set()
        # Progress data for each task
        self.progress_data: Dict[str, Dict] = {}

    async def connect(self, websocket: WebSocket):
        """Connects new WebSocket connection"""
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info(f"WebSocket connected. Total connections: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        """Disconnects WebSocket connection"""
        self.active_connections.discard(websocket)
        logger.info(f"WebSocket disconnected. Total connections: {len(self.active_connections)}")

    async def send_progress(self, task_id: str, progress: int, message: str, status: str = "running", **kwargs):
        """
        Sends progress update to all connected clients

        Args:
            task_id: Task ID (e.g. "backup_photoalbum-01")
            progress: Progress in percent (0-100)
            message: Progress message
            status: Task status (running, completed, error)
            **kwargs: Additional fields (speed, eta, elapsed, files_transferred, total_files, bytes_transferred, total_bytes)
        """
        data = {
            "task_id": task_id,
            "progress": progress,
            "message": message,
            "status": status
        }

        # Add additional fields if they exist
        data.update(kwargs)

        # Save progress data
        self.progress_data[task_id] = data

        # Debug logging
        logger.info(f"Sending progress update: task_id={task_id}, progress={progress}%, elapsed={kwargs.get('elapsed', 'N/A')}, speed={kwargs.get('speed', 'N/A')}, connections={len(self.active_connections)}")

        # Send to all connected clients
        disconnected = set()
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
                logger.debug(f"Progress sent to client")
            except Exception as e:
                logger.error(f"Error sending progress update: {str(e)}")
                disconnected.add(connection)

        # Remove disconnected connections
        for conn in disconnected:
            self.disconnect(conn)

    async def send_complete(self, task_id: str, success: bool, message: str):
        """Sends task completion"""
        status = "completed" if success else "error"
        await self.send_progress(task_id, 100, message, status)

        # Remove progress data after 5 seconds
        await asyncio.sleep(5)
        if task_id in self.progress_data:
            del self.progress_data[task_id]

    def get_progress(self, task_id: str) -> Dict:
        """Gets current progress for a task"""
        return self.progress_data.get(task_id, {})

    def get_all_progress(self) -> Dict[str, Dict]:
        """Gets progress of all active tasks"""
        return self.progress_data.copy()


# Singleton instance
progress_manager = ProgressManager()
