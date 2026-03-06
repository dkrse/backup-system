"""
Authentication and user management
"""
import os
from datetime import datetime, timedelta
from typing import Optional
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Request, HTTPException, status
from itsdangerous import URLSafeTimedSerializer, BadSignature
from dotenv import load_dotenv

from app.database import User

# Load .env
load_dotenv()

# Password hashing context
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Session serializer
SECRET_KEY = os.getenv("SECRET_KEY", "fallback-secret-key-change-this")
SESSION_COOKIE_NAME = os.getenv("SESSION_COOKIE_NAME", "backup_session")
SESSION_MAX_AGE = int(os.getenv("SESSION_MAX_AGE", "86400"))  # 24 hours

serializer = URLSafeTimedSerializer(SECRET_KEY)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Password verification"""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Password hashing"""
    return pwd_context.hash(password)


async def get_user_by_username(db: AsyncSession, username: str) -> Optional[User]:
    """Get user by username"""
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[User]:
    """Get user by ID"""
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def authenticate_user(db: AsyncSession, username: str, password: str) -> Optional[User]:
    """User authentication"""
    user = await get_user_by_username(db, username)
    if not user:
        return None
    if not user.is_active:
        return None
    if not verify_password(password, user.hashed_password):
        return None

    # Update last_login
    user.last_login = datetime.utcnow()
    await db.commit()

    return user


async def create_user(
    db: AsyncSession,
    username: str,
    password: str,
    email: Optional[str] = None,
    is_admin: bool = False
) -> User:
    """Create new user"""
    # Check if user already exists
    existing_user = await get_user_by_username(db, username)
    if existing_user:
        raise ValueError(f"User '{username}' already exists")

    # Create new user
    hashed_password = get_password_hash(password)
    user = User(
        username=username,
        email=email,
        hashed_password=hashed_password,
        is_admin=is_admin,
        is_active=True
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)

    return user


async def update_user_password(db: AsyncSession, user_id: int, new_password: str) -> User:
    """Change user password"""
    user = await get_user_by_id(db, user_id)
    if not user:
        raise ValueError("User does not exist")

    user.hashed_password = get_password_hash(new_password)
    user.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(user)

    return user


async def delete_user(db: AsyncSession, user_id: int) -> bool:
    """Delete user"""
    user = await get_user_by_id(db, user_id)
    if not user:
        return False

    await db.delete(user)
    await db.commit()
    return True


async def get_all_users(db: AsyncSession):
    """Get all users"""
    result = await db.execute(select(User).order_by(User.username))
    return result.scalars().all()


def create_session_token(user_id: int) -> str:
    """Create session token"""
    return serializer.dumps({"user_id": user_id})


def verify_session_token(token: str, max_age: int = SESSION_MAX_AGE) -> Optional[int]:
    """Verify session token"""
    try:
        data = serializer.loads(token, max_age=max_age)
        return data.get("user_id")
    except BadSignature:
        return None


async def get_current_user(request: Request, db: AsyncSession) -> Optional[User]:
    """Get current logged-in user from session"""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None

    user_id = verify_session_token(token)
    if not user_id:
        return None

    user = await get_user_by_id(db, user_id)
    if not user or not user.is_active:
        return None

    return user


async def require_auth(request: Request, db: AsyncSession) -> User:
    """Requires authentication - throws exception if user is not logged in"""
    user = await get_current_user(request, db)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required"
        )
    return user


async def require_admin(request: Request, db: AsyncSession) -> User:
    """Requires admin privileges"""
    user = await require_auth(request, db)
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required"
        )
    return user


def check_auth_redirect(request: Request, user: Optional[User]):
    """
    Check authentication and return redirect to login if not logged in.
    Use for HTML pages.
    """
    from fastapi.responses import RedirectResponse

    if not user:
        return RedirectResponse(url="/login", status_code=302)
    return None
