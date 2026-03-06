"""
Notification manager for sending notifications about backups
"""
import logging
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional, List
from datetime import datetime
import aiohttp
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import NotificationSetting

logger = logging.getLogger(__name__)


class NotificationManager:
    """Manager for sending notifications"""

    @staticmethod
    async def send_backup_notification(
        db: AsyncSession,
        backup_name: str,
        backup_type: str,
        status: str,
        duration: Optional[int] = None,
        size_bytes: Optional[int] = None,
        error_message: Optional[str] = None
    ):
        """
        Sends notifications about backup according to settings

        Args:
            db: Database session
            backup_name: Backup name
            backup_type: Backup type (files, database, gitea)
            status: Status (success, error)
            duration: Duration in seconds
            size_bytes: Size in bytes
            error_message: Error message if status=error
        """
        try:
            # Load all active notification settings
            result = await db.execute(
                select(NotificationSetting).where(NotificationSetting.enabled == True)
            )
            settings = result.scalars().all()

            for setting in settings:
                # Check if notification should be sent
                if not NotificationManager._should_notify(setting, backup_name, backup_type, status):
                    continue

                # Send notification by type
                if setting.notification_type == "email":
                    await NotificationManager._send_email(
                        setting, backup_name, backup_type, status, duration, size_bytes, error_message
                    )
                elif setting.notification_type in ["webhook", "slack", "discord"]:
                    await NotificationManager._send_webhook(
                        setting, backup_name, backup_type, status, duration, size_bytes, error_message
                    )

        except Exception as e:
            logger.error(f"Error sending notifications: {e}")

    @staticmethod
    def _should_notify(
        setting: NotificationSetting,
        backup_name: str,
        backup_type: str,
        status: str
    ) -> bool:
        """Checks if notification should be sent"""
        # Status check
        if status == "success" and not setting.notify_on_success:
            return False
        if status == "error" and not setting.notify_on_error:
            return False

        # Backup types check
        if setting.backup_types:
            allowed_types = [t.strip() for t in setting.backup_types.split(",")]
            if backup_type not in allowed_types:
                return False

        # Backup names check
        if setting.backup_names:
            allowed_names = [n.strip() for n in setting.backup_names.split(",")]
            if backup_name not in allowed_names:
                return False

        return True

    @staticmethod
    async def _send_email(
        setting: NotificationSetting,
        backup_name: str,
        backup_type: str,
        status: str,
        duration: Optional[int],
        size_bytes: Optional[int],
        error_message: Optional[str]
    ):
        """Sends email notification"""
        try:
            # Create email message
            msg = MIMEMultipart()
            msg['From'] = setting.email_from
            msg['To'] = setting.email_to

            # Subject
            status_emoji = "✅" if status == "success" else "❌"
            msg['Subject'] = f"{status_emoji} Backup {backup_name} - {status.upper()}"

            # Body
            body_parts = [
                f"<h2>Backup Notification</h2>",
                f"<p><strong>Name:</strong> {backup_name}</p>",
                f"<p><strong>Type:</strong> {backup_type}</p>",
                f"<p><strong>Status:</strong> {status.upper()}</p>",
                f"<p><strong>Time:</strong> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>",
            ]

            if duration:
                minutes = duration // 60
                seconds = duration % 60
                body_parts.append(f"<p><strong>Duration:</strong> {minutes}m {seconds}s</p>")

            if size_bytes:
                size_mb = size_bytes / (1024 * 1024)
                body_parts.append(f"<p><strong>Size:</strong> {size_mb:.2f} MB</p>")

            if error_message:
                body_parts.append(f"<p><strong>Error:</strong> <span style='color: red;'>{error_message}</span></p>")

            body = "\n".join(body_parts)
            msg.attach(MIMEText(body, 'html'))

            # Send email
            with smtplib.SMTP(setting.smtp_host, setting.smtp_port) as server:
                if setting.smtp_use_tls:
                    server.starttls()
                if setting.smtp_username and setting.smtp_password:
                    server.login(setting.smtp_username, setting.smtp_password)

                recipients = [email.strip() for email in setting.email_to.split(",")]
                server.send_message(msg, setting.email_from, recipients)

            logger.info(f"Email notification sent: {backup_name} ({status})")

        except Exception as e:
            logger.error(f"Error sending email notification: {e}")

    @staticmethod
    async def _send_webhook(
        setting: NotificationSetting,
        backup_name: str,
        backup_type: str,
        status: str,
        duration: Optional[int],
        size_bytes: Optional[int],
        error_message: Optional[str]
    ):
        """Sends webhook notification"""
        try:
            # Prepare payload
            payload = {
                "backup_name": backup_name,
                "backup_type": backup_type,
                "status": status,
                "timestamp": datetime.now().isoformat(),
            }

            if duration:
                payload["duration_seconds"] = duration
            if size_bytes:
                payload["size_bytes"] = size_bytes
            if error_message:
                payload["error_message"] = error_message

            # Special format for Slack
            if setting.notification_type == "slack":
                color = "good" if status == "success" else "danger"
                payload = {
                    "attachments": [{
                        "color": color,
                        "title": f"Backup {backup_name}",
                        "fields": [
                            {"title": "Status", "value": status.upper(), "short": True},
                            {"title": "Type", "value": backup_type, "short": True},
                        ]
                    }]
                }
                if duration:
                    payload["attachments"][0]["fields"].append({
                        "title": "Duration",
                        "value": f"{duration}s",
                        "short": True
                    })
                if error_message:
                    payload["attachments"][0]["fields"].append({
                        "title": "Error",
                        "value": error_message,
                        "short": False
                    })

            # Special format for Discord
            elif setting.notification_type == "discord":
                color = 0x00ff00 if status == "success" else 0xff0000  # green or red
                payload = {
                    "embeds": [{
                        "title": f"Backup {backup_name}",
                        "color": color,
                        "fields": [
                            {"name": "Status", "value": status.upper(), "inline": True},
                            {"name": "Type", "value": backup_type, "inline": True},
                        ],
                        "timestamp": datetime.now().isoformat()
                    }]
                }
                if error_message:
                    payload["embeds"][0]["fields"].append({
                        "name": "Error",
                        "value": error_message,
                        "inline": False
                    })

            # Parse headers
            headers = {"Content-Type": "application/json"}
            if setting.webhook_headers:
                try:
                    custom_headers = json.loads(setting.webhook_headers)
                    headers.update(custom_headers)
                except:
                    pass

            # Send webhook
            async with aiohttp.ClientSession() as session:
                method = setting.webhook_method.upper()
                async with session.request(
                    method,
                    setting.webhook_url,
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=10)
                ) as response:
                    if response.status >= 400:
                        logger.error(f"Webhook failed with status {response.status}: {await response.text()}")
                    else:
                        logger.info(f"Webhook notification sent: {backup_name} ({status})")

        except Exception as e:
            logger.error(f"Error sending webhook notification: {e}")


# Singleton instance
notification_manager = NotificationManager()
