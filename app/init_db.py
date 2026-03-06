"""
Database initialization and creation of default admin user
"""
import asyncio
import logging
from sqlalchemy import text
from app.database import init_db, AsyncSessionLocal
from app.auth import create_user, get_user_by_username

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def initialize_database():
    """Initialize database and create default user"""
    try:
        logger.info("Initializing database...")

        # Create tables
        await init_db()
        logger.info("Tables created")

        # Create default admin user
        async with AsyncSessionLocal() as db:
            # Check if admin already exists
            admin = await get_user_by_username(db, "admin")

            if not admin:
                logger.info("Creating default admin user...")
                await create_user(
                    db,
                    username="admin",
                    password="admin",
                    email="admin@localhost",
                    is_admin=True
                )
                logger.info("Default admin user created (username: admin, password: admin)")
                logger.warning("SECURITY: Change the admin user password after first login!")
            else:
                logger.info("Admin user already exists")

        logger.info("Database successfully initialized")
        return True

    except Exception as e:
        logger.error(f"Error during database initialization: {e}")
        import traceback
        traceback.print_exc()
        return False


if __name__ == "__main__":
    asyncio.run(initialize_database())
