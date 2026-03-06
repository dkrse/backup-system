"""
Database models and connection for PostgreSQL
"""
import os
from datetime import datetime
from typing import Optional
from sqlalchemy import Column, Integer, String, Boolean, DateTime, create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from dotenv import load_dotenv

# Load .env file
load_dotenv()

# Get DATABASE_URL from .env
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise ValueError("DATABASE_URL is not set in .env file")

# For async we use asyncpg driver
ASYNC_DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://")

# SQLAlchemy Base
Base = declarative_base()


class User(Base):
    """User model"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=True)
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    is_admin = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    last_login = Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<User(username='{self.username}', is_admin={self.is_admin})>"


class BackupHistory(Base):
    """Backup history"""
    __tablename__ = "backup_history"

    id = Column(Integer, primary_key=True, index=True)
    backup_name = Column(String(200), nullable=False, index=True)
    backup_type = Column(String(50), nullable=False)  # files, database, gitea
    status = Column(String(50), nullable=False)  # success, error, cancelled
    started_at = Column(DateTime, nullable=False, index=True)
    completed_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    size_bytes = Column(Integer, nullable=True)
    files_count = Column(Integer, nullable=True)
    source_host = Column(String(200), nullable=True)
    destination_path = Column(String(500), nullable=True)
    error_message = Column(String(1000), nullable=True)
    details = Column(String(5000), nullable=True)  # JSON string with additional details
    user_id = Column(Integer, nullable=True)  # who started the backup
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    def __repr__(self):
        return f"<BackupHistory(name='{self.backup_name}', type='{self.backup_type}', status='{self.status}')>"


class NotificationSetting(Base):
    """Notification settings"""
    __tablename__ = "notification_settings"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    enabled = Column(Boolean, default=True, nullable=False)
    notification_type = Column(String(50), nullable=False)  # email, webhook, slack, discord

    # Email settings
    smtp_host = Column(String(200), nullable=True)
    smtp_port = Column(Integer, nullable=True)
    smtp_username = Column(String(200), nullable=True)
    smtp_password = Column(String(200), nullable=True)
    smtp_use_tls = Column(Boolean, default=True, nullable=True)
    email_from = Column(String(200), nullable=True)
    email_to = Column(String(500), nullable=True)  # comma-separated emails

    # Webhook settings
    webhook_url = Column(String(500), nullable=True)
    webhook_method = Column(String(10), default="POST", nullable=True)
    webhook_headers = Column(String(1000), nullable=True)  # JSON string

    # When to send notifications
    notify_on_success = Column(Boolean, default=False, nullable=False)
    notify_on_error = Column(Boolean, default=True, nullable=False)

    # Filtering
    backup_types = Column(String(200), nullable=True)  # comma-separated: files,database,gitea
    backup_names = Column(String(500), nullable=True)  # comma-separated names, empty = all

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    created_by = Column(Integer, nullable=True)

    def __repr__(self):
        return f"<NotificationSetting(name='{self.name}', type='{self.notification_type}', enabled={self.enabled})>"


# Async engine and session
async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10
)

AsyncSessionLocal = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)


async def get_db():
    """Dependency for getting database session"""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """Database initialization - create tables"""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def drop_db():
    """Drop all tables (for development only!)"""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
