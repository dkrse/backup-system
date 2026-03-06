from fastapi import FastAPI, Request, Form, WebSocket, WebSocketDisconnect, BackgroundTasks, Depends, Response
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path
from typing import Optional
from datetime import datetime
import logging
import asyncio
import csv
import io
import os
import subprocess
import signal

from app.config import config_manager
from app.backup import BackupManager, running_processes
from app.models import BackupResult
from app.server_manager import ServerManager
from app.file_manager import FileManager
from app.audit_logger import audit_logger, AuditAction
from app.progress_manager import progress_manager
from app.database import get_db, AsyncSession, AsyncSessionLocal, NotificationSetting, BackupHistory
from app.auth import (
    get_current_user, require_auth, require_admin, authenticate_user,
    create_session_token, SESSION_COOKIE_NAME, SESSION_MAX_AGE,
    create_user, update_user_password, delete_user, get_all_users, get_user_by_id,
    check_auth_redirect
)
from app.init_db import initialize_database
from app.backup_history_manager import backup_history_manager
from app.notification_manager import notification_manager

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Backup System")


@app.on_event("startup")
async def startup_event():
    """Initialization at application startup"""
    logger.info("Starting database initialization...")
    await initialize_database()
    logger.info("Database initialization completed")


# Static files and templates
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# Global variable for backup results
backup_history = []


@app.get("/health")
async def health_check():
    """Health check endpoint for Docker"""
    return {"status": "healthy", "service": "backup-system"}


# ========== AUTHENTICATION ==========

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, db: AsyncSession = Depends(get_db)):
    """Login page"""
    # If already logged in, redirect to index
    user = await get_current_user(request, db)
    if user:
        return RedirectResponse(url="/", status_code=302)

    return templates.TemplateResponse("login.html", {
        "request": request,
        "error": None
    })


@app.post("/login")
async def login(
    request: Request,
    response: Response,
    username: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db)
):
    """User login"""
    user = await authenticate_user(db, username, password)

    if not user:
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Incorrect username or password"
        })

    # Create session token
    token = create_session_token(user.id)

    # Redirect to main page
    redirect_response = RedirectResponse(url="/", status_code=302)
    redirect_response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax"
    )

    return redirect_response


@app.get("/logout")
async def logout():
    """User logout"""
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie(SESSION_COOKIE_NAME)
    return response


# ========== USER MANAGEMENT (admin only) ==========

@app.get("/users", response_class=HTMLResponse)
async def users_page(request: Request, db: AsyncSession = Depends(get_db)):
    """User management page (admin only)"""
    user = await get_current_user(request, db)
    redirect = check_auth_redirect(request, user)
    if redirect:
        return redirect

    # Check admin privileges
    if not user.is_admin:
        return RedirectResponse(url="/", status_code=302)

    users = await get_all_users(db)

    return templates.TemplateResponse("users.html", {
        "request": request,
        "users": users,
        "current_user": user
    })


@app.post("/users/create")
async def create_user_endpoint(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    email: str = Form(None),
    is_admin: bool = Form(False),
    db: AsyncSession = Depends(get_db)
):
    """Create new user (admin only)"""
    await require_admin(request, db)

    try:
        await create_user(db, username, password, email, is_admin)
        return JSONResponse({"success": True, "message": f"User '{username}' created"})
    except ValueError as e:
        return JSONResponse({"success": False, "error": str(e)}, status_code=400)
    except Exception as e:
        logger.error(f"Error creating user: {e}")
        return JSONResponse({"success": False, "error": "Server error"}, status_code=500)


@app.post("/users/{user_id}/delete")
async def delete_user_endpoint(
    request: Request,
    user_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Delete user (admin only)"""
    current_user = await require_admin(request, db)

    # Cannot delete yourself
    if current_user.id == user_id:
        return JSONResponse({"success": False, "error": "You cannot delete yourself"}, status_code=400)

    try:
        success = await delete_user(db, user_id)
        if success:
            return JSONResponse({"success": True, "message": "User deleted"})
        else:
            return JSONResponse({"success": False, "error": "User does not exist"}, status_code=404)
    except Exception as e:
        logger.error(f"Error deleting user: {e}")
        return JSONResponse({"success": False, "error": "Server error"}, status_code=500)


@app.post("/users/change-password")
async def change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    db: AsyncSession = Depends(get_db)
):
    """Change current user's password"""
    user = await require_auth(request, db)

    # Verify current password
    from app.auth import verify_password
    if not verify_password(current_password, user.hashed_password):
        return JSONResponse({"success": False, "error": "Incorrect current password"}, status_code=400)

    # Verify new passwords match
    if new_password != confirm_password:
        return JSONResponse({"success": False, "error": "New passwords do not match"}, status_code=400)

    # Verify password length
    if len(new_password) < 4:
        return JSONResponse({"success": False, "error": "Password must be at least 4 characters"}, status_code=400)

    try:
        await update_user_password(db, user.id, new_password)
        return JSONResponse({"success": True, "message": "Password successfully changed"})
    except Exception as e:
        logger.error(f"Error changing password: {e}")
        return JSONResponse({"success": False, "error": "Server error"}, status_code=500)


@app.post("/users/{user_id}/reset-password")
async def reset_user_password(
    request: Request,
    user_id: int,
    new_password: str = Form(...),
    db: AsyncSession = Depends(get_db)
):
    """Reset user password (admin only)"""
    await require_admin(request, db)

    if len(new_password) < 4:
        return JSONResponse({"success": False, "error": "Password must be at least 4 characters"}, status_code=400)

    try:
        await update_user_password(db, user_id, new_password)
        return JSONResponse({"success": True, "message": "User password changed"})
    except Exception as e:
        logger.error(f"Error resetting password: {e}")
        return JSONResponse({"success": False, "error": "Server error"}, status_code=500)


# ========== BACKUP HISTORY ==========

@app.get("/api/backup-history")
async def get_backup_history(
    request: Request,
    limit: int = 50,
    backup_type: str = None,
    backup_name: str = None,
    db: AsyncSession = Depends(get_db)
):
    """Gets backup history from database"""
    user = await require_auth(request, db)

    history = await backup_history_manager.get_recent_backups(
        db, limit=limit, backup_type=backup_type, backup_name=backup_name
    )

    return [{
        "id": h.id,
        "backup_name": h.backup_name,
        "backup_type": h.backup_type,
        "status": h.status,
        "started_at": h.started_at.isoformat() if h.started_at else None,
        "completed_at": h.completed_at.isoformat() if h.completed_at else None,
        "duration_seconds": h.duration_seconds,
        "size_bytes": h.size_bytes,
        "files_count": h.files_count,
        "source_host": h.source_host,
        "error_message": h.error_message
    } for h in history]


@app.get("/api/backup-statistics")
async def get_backup_statistics(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Gets backup statistics"""
    user = await require_auth(request, db)
    stats = await backup_history_manager.get_statistics(db)
    return stats


# ========== NOTIFICATIONS ==========

@app.get("/notifications", response_class=HTMLResponse)
async def notifications_page(request: Request, db: AsyncSession = Depends(get_db)):
    """Notification management page (admin only)"""
    user = await get_current_user(request, db)
    redirect = check_auth_redirect(request, user)
    if redirect:
        return redirect

    if not user.is_admin:
        return RedirectResponse(url="/", status_code=302)

    return templates.TemplateResponse("notifications.html", {
        "request": request,
        "current_user": user
    })


@app.get("/api/notifications")
async def get_notifications(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Gets all notification settings (admin only)"""
    await require_admin(request, db)

    from sqlalchemy import select
    result = await db.execute(select(NotificationSetting))
    settings = result.scalars().all()

    return [{
        "id": s.id,
        "name": s.name,
        "enabled": s.enabled,
        "notification_type": s.notification_type,
        "email_to": s.email_to,
        "webhook_url": s.webhook_url,
        "notify_on_success": s.notify_on_success,
        "notify_on_error": s.notify_on_error,
        "backup_types": s.backup_types,
        "backup_names": s.backup_names
    } for s in settings]


@app.post("/api/notifications/create")
async def create_notification(
    request: Request,
    name: str = Form(...),
    notification_type: str = Form(...),
    enabled: bool = Form(True),
    notify_on_success: bool = Form(False),
    notify_on_error: bool = Form(True),
    # Email fields
    smtp_host: str = Form(None),
    smtp_port: int = Form(None),
    smtp_username: str = Form(None),
    smtp_password: str = Form(None),
    smtp_use_tls: bool = Form(True),
    email_from: str = Form(None),
    email_to: str = Form(None),
    # Webhook fields
    webhook_url: str = Form(None),
    webhook_method: str = Form("POST"),
    # Filters
    backup_types: str = Form(None),
    backup_names: str = Form(None),
    db: AsyncSession = Depends(get_db)
):
    """Creates new notification (admin only)"""
    user = await require_admin(request, db)

    try:
        notification = NotificationSetting(
            name=name,
            notification_type=notification_type,
            enabled=enabled,
            notify_on_success=notify_on_success,
            notify_on_error=notify_on_error,
            smtp_host=smtp_host,
            smtp_port=smtp_port,
            smtp_username=smtp_username,
            smtp_password=smtp_password,
            smtp_use_tls=smtp_use_tls,
            email_from=email_from,
            email_to=email_to,
            webhook_url=webhook_url,
            webhook_method=webhook_method,
            backup_types=backup_types,
            backup_names=backup_names,
            created_by=user.id
        )

        db.add(notification)
        await db.commit()

        return JSONResponse({"success": True, "message": "Notification created"})

    except Exception as e:
        logger.error(f"Error creating notification: {e}")
        await db.rollback()
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@app.post("/api/notifications/{notification_id}/delete")
async def delete_notification(
    request: Request,
    notification_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Deletes notification (admin only)"""
    await require_admin(request, db)

    try:
        from sqlalchemy import select
        result = await db.execute(
            select(NotificationSetting).where(NotificationSetting.id == notification_id)
        )
        notification = result.scalar_one_or_none()

        if not notification:
            return JSONResponse({"success": False, "error": "Notification does not exist"}, status_code=404)

        await db.delete(notification)
        await db.commit()

        return JSONResponse({"success": True, "message": "Notification deleted"})

    except Exception as e:
        logger.error(f"Error deleting notification: {e}")
        await db.rollback()
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


@app.post("/api/notifications/{notification_id}/toggle")
async def toggle_notification(
    request: Request,
    notification_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Enables/disables notification (admin only)"""
    await require_admin(request, db)

    try:
        from sqlalchemy import select
        result = await db.execute(
            select(NotificationSetting).where(NotificationSetting.id == notification_id)
        )
        notification = result.scalar_one_or_none()

        if not notification:
            return JSONResponse({"success": False, "error": "Notification does not exist"}, status_code=404)

        notification.enabled = not notification.enabled
        await db.commit()

        return JSONResponse({
            "success": True,
            "message": "Notification " + ("enabled" if notification.enabled else "disabled"),
            "enabled": notification.enabled
        })

    except Exception as e:
        logger.error(f"Error toggling notification: {e}")
        await db.rollback()
        return JSONResponse({"success": False, "error": str(e)}, status_code=500)


# ========== PROTECTED ENDPOINTS ==========

@app.get("/", response_class=HTMLResponse)
async def index(request: Request, db: AsyncSession = Depends(get_db)):
    """Main page"""
    user = await get_current_user(request, db)
    redirect = check_auth_redirect(request, user)
    if redirect:
        return redirect

    return templates.TemplateResponse("index.html", {
        "request": request,
        "config": config_manager.config,
        "backup_history": backup_history,
        "current_user": user
    })


@app.get("/config", response_class=HTMLResponse)
async def config_page(request: Request, db: AsyncSession = Depends(get_db)):
    """Configuration page"""
    user = await get_current_user(request, db)
    redirect = check_auth_redirect(request, user)
    if redirect:
        return redirect

    return templates.TemplateResponse("config.html", {
        "request": request,
        "config": config_manager.config,
        "current_user": user
    })


@app.get("/restore", response_class=HTMLResponse)
async def restore_page(request: Request, db: AsyncSession = Depends(get_db)):
    """Backup restore page"""
    user = await get_current_user(request, db)
    redirect = check_auth_redirect(request, user)
    if redirect:
        return redirect

    return templates.TemplateResponse("restore.html", {
        "request": request,
        "config": config_manager.config,
        "current_user": user
    })


@app.get("/audit", response_class=HTMLResponse)
async def audit_page(request: Request, db: AsyncSession = Depends(get_db)):
    """Audit logs page"""
    user = await get_current_user(request, db)
    redirect = check_auth_redirect(request, user)
    if redirect:
        return redirect

    return templates.TemplateResponse("audit.html", {
        "request": request,
        "current_user": user
    })


@app.get("/statistics", response_class=HTMLResponse)
async def statistics_page(request: Request, db: AsyncSession = Depends(get_db)):
    """Statistics page"""
    user = await get_current_user(request, db)
    redirect = check_auth_redirect(request, user)
    if redirect:
        return redirect

    return templates.TemplateResponse("statistics.html", {
        "request": request,
        "current_user": user
    })


async def _do_file_backup(backup_name: str, file_backup, client_ip: str, user_id: Optional[int] = None):
    """Background task for file backup with progress updates"""
    task_id = f"backup_{backup_name}"
    history_entry_id = None
    start_time = datetime.utcnow()

    try:
        # Create record in database
        async with AsyncSessionLocal() as db:
            history_entry = await backup_history_manager.create_backup_entry(
                db, backup_name, "files", user_id
            )
            history_entry_id = history_entry.id

        # Send initial progress
        await progress_manager.send_progress(task_id, 0, "Starting backup...", "running", elapsed="0s")

        # Run backup in thread pool (to not block event loop)
        loop = asyncio.get_event_loop()

        config_manager.reload_config()
        backup_mgr = BackupManager(config_manager.config, progress_callback=progress_manager, task_id=task_id, event_loop=loop)

        result = await loop.run_in_executor(None, backup_mgr.backup_files, file_backup)

        backup_history.insert(0, result)

        # Calculate duration
        end_time = datetime.utcnow()
        duration_seconds = int((end_time - start_time).total_seconds())

        # Update database record
        async with AsyncSessionLocal() as db:
            await backup_history_manager.update_backup_entry(
                db,
                history_entry_id,
                status="success" if result.success else "error",
                duration_seconds=duration_seconds,
                size_bytes=result.bytes_transferred,
                files_count=result.files_count,
                source_host=file_backup.ssh_host or "localhost",
                destination_path=result.destination,
                error_message=result.message if not result.success else None,
                details=str(result.dict())
            )

            # Send notification
            await notification_manager.send_backup_notification(
                db,
                backup_name=backup_name,
                backup_type="files",
                status="success" if result.success else "error",
                duration=duration_seconds,
                size_bytes=result.bytes_transferred,
                error_message=result.message if not result.success else None
            )

        # Audit log
        details = {
            "backup_name": backup_name,
            "source_path": file_backup.source_path,
            "message": result.message
        }
        if result.bytes_transferred is not None:
            details["bytes_transferred"] = result.bytes_transferred
            details["bytes_transferred_mb"] = round(result.bytes_transferred / (1024 * 1024), 2)

        audit_logger.log(
            AuditAction.BACKUP_FILES,
            success=result.success,
            details=details,
            ip_address=client_ip
        )

        # Send completion
        if result.success:
            await progress_manager.send_complete(task_id, True, result.message)
        else:
            await progress_manager.send_complete(task_id, False, result.message)

    except Exception as e:
        logger.error(f"Error in background backup: {str(e)}")

        # Update database record as error
        if history_entry_id:
            try:
                async with AsyncSessionLocal() as db:
                    end_time = datetime.utcnow()
                    duration_seconds = int((end_time - start_time).total_seconds())
                    await backup_history_manager.update_backup_entry(
                        db,
                        history_entry_id,
                        status="error",
                        duration_seconds=duration_seconds,
                        error_message=str(e)
                    )
                    # Send error notification
                    await notification_manager.send_backup_notification(
                        db,
                        backup_name=backup_name,
                        backup_type="files",
                        status="error",
                        duration=duration_seconds,
                        error_message=str(e)
                    )
            except:
                pass

        await progress_manager.send_complete(task_id, False, f"Error: {str(e)}")


@app.post("/backup/files/{backup_name}")
async def backup_files(backup_name: str, request: Request, background_tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    """Backs up specific files"""
    user = await get_current_user(request, db)
    user_id = user.id if user else None
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()

        # Find the correct backup
        file_backup = None
        for fb in config_manager.config.file_backups:
            if fb.name == backup_name:
                file_backup = fb
                break

        if not file_backup:
            audit_logger.log(
                AuditAction.BACKUP_FILES,
                success=False,
                details={"backup_name": backup_name, "error": "Not found"},
                ip_address=client_ip
            )
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Backup {backup_name} not found"}
            )

        if not file_backup.enabled:
            audit_logger.log(
                AuditAction.BACKUP_FILES,
                success=False,
                details={"backup_name": backup_name, "error": "Disabled"},
                ip_address=client_ip
            )
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": f"Backup {backup_name} is disabled"}
            )

        # Start backup in background
        background_tasks.add_task(_do_file_backup, backup_name, file_backup, client_ip, user_id)

        # Return response immediately
        return JSONResponse(content={
            "success": True,
            "message": "Backup has started",
            "task_id": f"backup_{backup_name}"
        })

    except Exception as e:
        logger.error(f"Error backing up files: {str(e)}")
        audit_logger.log(
            AuditAction.BACKUP_FILES,
            success=False,
            details={"backup_name": backup_name, "error": str(e)},
            ip_address=client_ip
        )
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/backup/gitea/{gitea_name}")
async def backup_gitea(gitea_name: str, request: Request, background_tasks: BackgroundTasks):
    """Backs up specific Gitea instance"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()

        # Find the correct Gitea
        gitea = None
        for g in config_manager.config.giteas:
            if g.name == gitea_name:
                gitea = g
                break

        if not gitea:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Gitea {gitea_name} not found"}
            )

        # Add to background tasks
        task_id = f"backup_{gitea.name}"

        async def _do_gitea_backup():
            loop = asyncio.get_event_loop()
            backup_mgr = BackupManager(config_manager.config, progress_manager, task_id, event_loop=loop)
            result = await loop.run_in_executor(None, backup_mgr.backup_gitea, gitea)

            backup_history.insert(0, result)

            # Audit log
            audit_logger.log(
                AuditAction.BACKUP_FILES,  # Using FILES instead of new GITEA
                success=result.success,
                details={
                    "gitea_name": gitea.name,
                    "type": "gitea",
                    "bytes_transferred": result.bytes_transferred
                },
                ip_address=client_ip
            )

            await progress_manager.send_complete(task_id, result.success, result.message)

        background_tasks.add_task(_do_gitea_backup)

        return JSONResponse(content={
            "success": True,
            "message": f"Gitea {gitea_name} backup has started",
            "task_id": task_id
        })

    except Exception as e:
        logger.error(f"Error backing up Gitea: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/backup/database/{database_name}")
async def backup_database(database_name: str, request: Request):
    """Backs up specific database"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()
        backup_mgr = BackupManager(config_manager.config)

        # Find the correct database
        database = None
        for db in config_manager.config.databases:
            if db.name == database_name:
                database = db
                break

        if not database:
            audit_logger.log(
                AuditAction.BACKUP_DATABASE,
                success=False,
                details={"database_name": database_name, "error": "Not found"},
                ip_address=client_ip
            )
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Database {database_name} not found"}
            )

        if not database.enabled:
            audit_logger.log(
                AuditAction.BACKUP_DATABASE,
                success=False,
                details={"database_name": database_name, "error": "Disabled"},
                ip_address=client_ip
            )
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": f"Database backup {database_name} is disabled"}
            )

        result = backup_mgr.backup_database(database)
        backup_history.insert(0, result)

        # Audit log
        details = {
            "database_name": database_name,
            "host": database.ssh_host,
            "message": result.message
        }
        if result.bytes_transferred is not None:
            details["bytes_transferred"] = result.bytes_transferred
            details["bytes_transferred_mb"] = round(result.bytes_transferred / (1024 * 1024), 2)

        audit_logger.log(
            AuditAction.BACKUP_DATABASE,
            success=result.success,
            details=details,
            ip_address=client_ip
        )

        return JSONResponse(content=result.model_dump(mode='json'))

    except Exception as e:
        logger.error(f"Error backing up database: {str(e)}")
        audit_logger.log(
            AuditAction.BACKUP_DATABASE,
            success=False,
            details={"database_name": database_name, "error": str(e)},
            ip_address=client_ip
        )
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/backup/all")
async def backup_all(request: Request):
    """Backs up everything"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()
        backup_mgr = BackupManager(config_manager.config)

        results = backup_mgr.backup_all()
        for result in results:
            backup_history.insert(0, result)

        success = all(r.success for r in results)

        audit_logger.log(
            AuditAction.BACKUP_ALL,
            success=success,
            details={"total": len(results), "successful": sum(1 for r in results if r.success)},
            ip_address=client_ip
        )

        return JSONResponse(content={
            "success": success,
            "results": [r.model_dump(mode='json') for r in results]
        })

    except Exception as e:
        logger.error(f"Error during backup: {str(e)}")
        audit_logger.log(
            AuditAction.BACKUP_ALL,
            success=False,
            details={"error": str(e)},
            ip_address=client_ip
        )
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/backup/selected")
async def backup_selected(request: Request):
    """Backs up selected items according to configuration (selected_for_backup)"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()
        backup_mgr = BackupManager(config_manager.config)

        # Collect names of items that have selected_for_backup=True
        selected_files = [fb.name for fb in config_manager.config.file_backups
                         if fb.enabled and fb.selected_for_backup]
        selected_databases = [db.name for db in config_manager.config.databases
                             if db.enabled and db.selected_for_backup]
        selected_giteas = [g.name for g in config_manager.config.giteas
                          if g.enabled and g.selected_for_backup]

        # Check if anything is selected
        if not selected_files and not selected_databases and not selected_giteas:
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": "No items are selected for backup"}
            )

        results = backup_mgr.backup_selected(
            selected_files=selected_files,
            selected_databases=selected_databases,
            selected_giteas=selected_giteas
        )

        for result in results:
            backup_history.insert(0, result)

        success = all(r.success for r in results)

        audit_logger.log(
            AuditAction.BACKUP_ALL,  # Can use BACKUP_ALL or create new BACKUP_SELECTED
            success=success,
            details={
                "total": len(results),
                "successful": sum(1 for r in results if r.success),
                "selected_files": len(selected_files),
                "selected_databases": len(selected_databases),
                "selected_giteas": len(selected_giteas)
            },
            ip_address=client_ip
        )

        return JSONResponse(content={
            "success": success,
            "results": [r.model_dump(mode='json') for r in results]
        })

    except Exception as e:
        logger.error(f"Error backing up selected items: {str(e)}")
        audit_logger.log(
            AuditAction.BACKUP_ALL,
            success=False,
            details={"error": str(e)},
            ip_address=client_ip
        )
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/backup/history")
async def get_backup_history():
    """Returns backup history"""
    return JSONResponse(content={
        "history": [r.model_dump(mode='json') for r in backup_history]
    })


@app.post("/backup/cancel/{task_id}")
async def cancel_backup(task_id: str, request: Request):
    """Cancels running backup"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        if task_id not in running_processes:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Backup {task_id} is not running"}
            )

        process = running_processes[task_id]

        # Terminate process group (rsync and all its children)
        try:
            # Send SIGTERM to entire process group
            os.killpg(os.getpgid(process.pid), signal.SIGTERM)
            logger.info(f"Sent SIGTERM to process group {process.pid}")
        except Exception as e:
            logger.warning(f"Failed to send SIGTERM to process group: {e}, trying terminate()")
            process.terminate()

        # Wait max 5 seconds for termination
        try:
            process.wait(timeout=5)
            logger.info(f"Process {process.pid} terminated")
        except subprocess.TimeoutExpired:
            # If it didn't terminate, kill it with SIGKILL
            logger.warning(f"Process {process.pid} did not terminate, sending SIGKILL")
            try:
                os.killpg(os.getpgid(process.pid), signal.SIGKILL)
            except:
                process.kill()
            process.wait()

        # Remove from running_processes
        if task_id in running_processes:
            del running_processes[task_id]

        # Send progress update about cancellation
        await progress_manager.send_progress(task_id, 0, "Backup cancelled by user", "error")

        audit_logger.log(
            AuditAction.BACKUP_FILES,
            success=False,
            details={"task_id": task_id, "cancelled": True},
            ip_address=client_ip
        )

        logger.info(f"Backup {task_id} was cancelled")

        return JSONResponse(content={
            "success": True,
            "message": "Backup was cancelled"
        })

    except Exception as e:
        logger.error(f"Error cancelling backup: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/files/{backup_name}/info")
async def get_file_backup_info(backup_name: str):
    """Gets information about files to backup (local or remote)"""
    try:
        config_manager.reload_config()

        # Find the correct file backup
        file_backup = None
        for fb in config_manager.config.file_backups:
            if fb.name == backup_name:
                file_backup = fb
                break

        if not file_backup:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Backup {backup_name} not found"}
            )

        # Get directory information (local or remote)
        info = FileManager.get_directory_info(
            path=file_backup.source_path,
            ssh_host=file_backup.ssh_host,
            ssh_port=file_backup.ssh_port,
            ssh_username=file_backup.ssh_username,
            ssh_password=file_backup.ssh_password
        )

        # Find last successful backup from history
        last_successful_backup = None
        for result in backup_history:
            if result.name == backup_name and result.backup_type == "files" and result.success:
                last_successful_backup = result
                break

        # Add last backup information
        if last_successful_backup:
            info['last_backup'] = {
                'timestamp': last_successful_backup.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                'message': last_successful_backup.message,
                'bytes_transferred': last_successful_backup.bytes_transferred
            }
        else:
            info['last_backup'] = None

        return JSONResponse(content=info)

    except Exception as e:
        logger.error(f"Error getting file information: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/files/{backup_name}/status")
async def check_file_source_status(backup_name: str):
    """Checks source computer status for file backup"""
    try:
        config_manager.reload_config()

        # Find the correct file backup
        file_backup = None
        for fb in config_manager.config.file_backups:
            if fb.name == backup_name:
                file_backup = fb
                break

        if not file_backup:
            return JSONResponse(
                status_code=404,
                content={"online": False, "message": f"Backup {backup_name} not found"}
            )

        # If local, always online
        if file_backup.ssh_host is None:
            return JSONResponse(content={
                "online": True,
                "message": "Local directory"
            })

        # For remote files, check server
        result = ServerManager.check_server_status(file_backup.ssh_host)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error checking source computer status: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"online": False, "message": str(e)}
        )


@app.post("/files/{backup_name}/wakeup")
async def wake_up_file_source(backup_name: str):
    """Wakes up source computer for file backup using Wake-on-LAN"""
    try:
        config_manager.reload_config()

        # Find the correct file backup
        file_backup = None
        for fb in config_manager.config.file_backups:
            if fb.name == backup_name:
                file_backup = fb
                break

        if not file_backup:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Backup {backup_name} not found"}
            )

        # If local, no need to wake up
        if file_backup.ssh_host is None:
            return JSONResponse(content={
                "success": False,
                "message": "Local directory, wake-up not needed"
            })

        if not file_backup.mac_address:
            return JSONResponse(content={
                "success": False,
                "message": "MAC address is not configured"
            })

        # Wake up server
        result = ServerManager.wake_up_server(file_backup.mac_address, file_backup.ssh_host)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error waking up source computer: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/config/reload")
async def reload_config():
    """Reloads configuration"""
    try:
        config_manager.reload_config()
        return JSONResponse(content={"success": True, "message": "Configuration loaded"})
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/config/update-selection")
async def update_selection(request: Request):
    """Updates item selection for backup"""
    try:
        data = await request.json()
        item_type = data.get('type')  # 'files', 'databases', 'giteas'
        item_name = data.get('name')
        selected = data.get('selected', False)

        config_manager.reload_config()

        # Find item and change its selected_for_backup
        if item_type == 'files':
            for fb in config_manager.config.file_backups:
                if fb.name == item_name:
                    fb.selected_for_backup = selected
                    break
        elif item_type == 'databases':
            for db in config_manager.config.databases:
                if db.name == item_name:
                    db.selected_for_backup = selected
                    break
        elif item_type == 'giteas':
            for gitea in config_manager.config.giteas:
                if gitea.name == item_name:
                    gitea.selected_for_backup = selected
                    break
        else:
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": f"Unknown type: {item_type}"}
            )

        # Save configuration
        config_manager.save_config(config_manager.config)

        return JSONResponse(content={
            "success": True,
            "message": f"Selection for {item_name} has been saved"
        })

    except Exception as e:
        logger.error(f"Error updating selection: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/config/update-description")
async def update_description(request: Request):
    """Updates item description"""
    try:
        data = await request.json()
        item_type = data.get('type')  # 'files', 'databases', 'giteas'
        item_name = data.get('name')
        description = data.get('description', '')

        config_manager.reload_config()

        # Find item and change its description
        found = False
        if item_type == 'files':
            for fb in config_manager.config.file_backups:
                if fb.name == item_name:
                    fb.description = description
                    found = True
                    break
        elif item_type == 'databases':
            for db in config_manager.config.databases:
                if db.name == item_name:
                    db.description = description
                    found = True
                    break
        elif item_type == 'giteas':
            for gitea in config_manager.config.giteas:
                if gitea.name == item_name:
                    gitea.description = description
                    found = True
                    break
        else:
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": f"Unknown type: {item_type}"}
            )

        if not found:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Item {item_name} not found"}
            )

        # Save configuration
        config_manager.save_config(config_manager.config)

        return JSONResponse(content={
            "success": True,
            "message": f"Description for {item_name} has been saved"
        })

    except Exception as e:
        logger.error(f"Error updating description: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/server/status")
async def check_server_status():
    """Checks backup server status"""
    try:
        config_manager.reload_config()
        host = config_manager.config.backup_server.host

        result = ServerManager.check_server_status(host)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error checking server status: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"online": False, "message": str(e)}
        )


@app.post("/server/wakeup")
async def wake_up_server():
    """Wakes up backup server using Wake-on-LAN"""
    try:
        config_manager.reload_config()
        mac = config_manager.config.backup_server.mac_address
        host = config_manager.config.backup_server.host

        result = ServerManager.wake_up_server(mac, host)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error waking up server: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/database/{database_name}/info")
async def get_database_info(database_name: str):
    """Gets database information including last successful backup"""
    try:
        config_manager.reload_config()

        # Find the correct database
        database = None
        for db in config_manager.config.databases:
            if db.name == database_name:
                database = db
                break

        if not database:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Database {database_name} not found"}
            )

        # Find last successful backup from history
        last_successful_backup = None
        for result in backup_history:
            if result.name == database_name and result.backup_type == "database" and result.success:
                last_successful_backup = result
                break

        info = {
            "success": True,
            "name": database.name,
            "database_name": database.database_name,
            "type": database.type,
            "host": database.host,
            "port": database.port
        }

        # Add last backup information
        if last_successful_backup:
            info['last_backup'] = {
                'timestamp': last_successful_backup.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                'message': last_successful_backup.message,
                'bytes_transferred': last_successful_backup.bytes_transferred
            }
        else:
            info['last_backup'] = None

        return JSONResponse(content=info)

    except Exception as e:
        logger.error(f"Error getting database information: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/database/{database_name}/status")
async def check_database_server_status(database_name: str):
    """Checks database server status"""
    try:
        config_manager.reload_config()

        # Find the correct database
        database = None
        for db in config_manager.config.databases:
            if db.name == database_name:
                database = db
                break

        if not database:
            return JSONResponse(
                status_code=404,
                content={"online": False, "message": f"Database {database_name} not found"}
            )

        host = database.ssh_host
        result = ServerManager.check_server_status(host)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error checking database server status: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"online": False, "message": str(e)}
        )


@app.post("/database/{database_name}/wakeup")
async def wake_up_database_server(database_name: str):
    """Wakes up database server using Wake-on-LAN"""
    try:
        config_manager.reload_config()

        # Find the correct database
        database = None
        for db in config_manager.config.databases:
            if db.name == database_name:
                database = db
                break

        if not database:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Database {database_name} not found"}
            )

        mac = database.mac_address
        host = database.ssh_host

        result = ServerManager.wake_up_server(mac, host)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error waking up database server: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/audit/logs")
async def get_audit_logs(limit: int = 100):
    """Returns audit logs"""
    try:
        logs = audit_logger.get_recent_logs(limit=limit)
        return JSONResponse(content={"logs": logs})
    except Exception as e:
        logger.error(f"Error getting audit logs: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"logs": [], "error": str(e)}
        )


@app.get("/audit/statistics")
async def get_audit_statistics(days: int = 7):
    """Returns statistics from audit log"""
    try:
        stats = audit_logger.get_statistics(days=days)
        return JSONResponse(content=stats)
    except Exception as e:
        logger.error(f"Error getting statistics: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"error": str(e)}
        )


@app.post("/audit/export")
async def export_audit_logs(request: Request):
    """Exports audit logs to CSV file"""
    try:
        data = await request.json()
        logs = data.get('logs', [])

        if not logs:
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": "No records to export"}
            )

        # Create CSV in memory
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';', quoting=csv.QUOTE_ALL)

        # CSV header
        writer.writerow(['Time', 'Action', 'Status', 'User', 'IP Address', 'Details'])

        # Action translations
        actionTranslations = {
            'backup_files': 'File Backup',
            'backup_database': 'Database Backup',
            'backup_all': 'Full Backup',
            'server_wake': 'Server Wake-up',
            'database_wake': 'Database Wake-up',
            'server_status_check': 'Server Check',
            'database_status_check': 'Database Check',
            'file_info': 'File Info',
            'config_reload': 'Configuration Load'
        }

        # Data
        for log in logs:
            timestamp = log.get('timestamp', '')
            action = actionTranslations.get(log.get('action', ''), log.get('action', ''))
            status = 'Success' if log.get('success') else 'Error'
            user = log.get('user', '-')
            ip_address = log.get('ip_address', '-')

            # Details as JSON string
            import json
            details = json.dumps(log.get('details', {}), ensure_ascii=False)

            writer.writerow([timestamp, action, status, user, ip_address, details])

        # Get CSV content
        csv_content = output.getvalue()
        output.close()

        # Create response with CSV
        return StreamingResponse(
            io.BytesIO(csv_content.encode('utf-8-sig')),  # utf-8-sig for BOM (correct display in Excel)
            media_type="text/csv",
            headers={
                "Content-Disposition": f"attachment; filename=audit_log_{import_datetime_now()}.csv"
            }
        )

    except Exception as e:
        logger.error(f"Error exporting audit logs: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/audit/clear")
async def clear_audit_logs(request: Request):
    """Deletes all audit logs (creates backup)"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        # Log the deletion attempt
        audit_logger.log(
            AuditAction.CONFIG_RELOAD,
            success=False,  # False for now, update later
            details={"action": "clear_audit_log_attempt"},
            user="admin",
            ip_address=client_ip
        )

        # Delete logs
        success = audit_logger.clear_logs()

        if success:
            return JSONResponse(content={
                "success": True,
                "message": "Audit logs have been successfully deleted. Backup was created in logs/ directory."
            })
        else:
            return JSONResponse(
                status_code=500,
                content={
                    "success": False,
                    "message": "Error deleting audit logs"
                }
            )

    except Exception as e:
        logger.error(f"Error deleting audit logs: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


def import_datetime_now():
    """Helper function for getting current time"""
    from datetime import datetime
    return datetime.now().strftime('%Y%m%d_%H%M%S')


@app.get("/restore/files/{backup_name}/list")
async def list_file_backups(backup_name: str):
    """List of available snapshots/versions for file backup"""
    try:
        config_manager.reload_config()
        backup_mgr = BackupManager(config_manager.config)

        result = backup_mgr.list_file_backups(backup_name)
        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error listing file backups: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/restore/files/{backup_name}")
async def restore_files(
    backup_name: str,
    request: Request,
    background_tasks: BackgroundTasks,
    snapshot: Optional[str] = None,
    restore_path: Optional[str] = None
):
    """Restores files from backup"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()

        # Find the correct file backup
        file_backup = None
        for fb in config_manager.config.file_backups:
            if fb.name == backup_name:
                file_backup = fb
                break

        if not file_backup:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Backup {backup_name} not found"}
            )

        task_id = f"restore_{backup_name}"

        async def _do_file_restore():
            try:
                await progress_manager.send_progress(task_id, 0, "Starting restore...", "running")

                loop = asyncio.get_event_loop()
                backup_mgr = BackupManager(config_manager.config, progress_callback=progress_manager, task_id=task_id, event_loop=loop)
                result = await loop.run_in_executor(None, backup_mgr.restore_files, file_backup, snapshot, restore_path)

                # Audit log
                details = {
                    "backup_name": backup_name,
                    "snapshot": snapshot,
                    "restore_path": restore_path or file_backup.source_path,
                    "message": result.message
                }

                audit_logger.log(
                    AuditAction.BACKUP_FILES,
                    success=result.success,
                    details=details,
                    ip_address=client_ip
                )

                if result.success:
                    await progress_manager.send_complete(task_id, True, result.message)
                else:
                    await progress_manager.send_complete(task_id, False, result.message)

            except Exception as e:
                logger.error(f"Error in background restore: {str(e)}")
                await progress_manager.send_complete(task_id, False, f"Error: {str(e)}")

        background_tasks.add_task(_do_file_restore)

        return JSONResponse(content={
            "success": True,
            "message": "Restore has started",
            "task_id": task_id
        })

    except Exception as e:
        logger.error(f"Error restoring files: {str(e)}")
        audit_logger.log(
            AuditAction.BACKUP_FILES,
            success=False,
            details={"backup_name": backup_name, "error": str(e)},
            ip_address=client_ip
        )
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/restore/database/{database_name}/list")
async def list_database_backups(database_name: str):
    """List of available database backups"""
    try:
        config_manager.reload_config()
        backup_mgr = BackupManager(config_manager.config)

        result = backup_mgr.list_database_backups(database_name)
        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error listing database backups: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/restore/gitea/{gitea_name}/list")
async def list_gitea_backups(gitea_name: str):
    """Returns list of available Gitea backups"""
    try:
        config_manager.reload_config()
        backup_mgr = BackupManager(config_manager.config)

        result = backup_mgr.list_gitea_backups(gitea_name)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error listing Gitea backups: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/restore/gitea/{gitea_name}")
async def restore_gitea(
    gitea_name: str,
    request: Request,
    backup_file: str,
    background_tasks: BackgroundTasks,
    restore_path: Optional[str] = None
):
    """Restores Gitea from backup"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()

        # Find the correct Gitea
        gitea = None
        for g in config_manager.config.giteas:
            if g.name == gitea_name:
                gitea = g
                break

        if not gitea:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Gitea {gitea_name} not found"}
            )

        task_id = f"restore_{gitea.name}"

        async def _do_gitea_restore():
            loop = asyncio.get_event_loop()
            backup_mgr = BackupManager(config_manager.config, progress_manager, task_id, event_loop=loop)
            result = await loop.run_in_executor(None, backup_mgr.restore_gitea, gitea, backup_file, restore_path)

            await progress_manager.send_complete(task_id, result.success, result.message)

        background_tasks.add_task(_do_gitea_restore)

        return JSONResponse(content={
            "success": True,
            "message": f"Gitea {gitea_name} restore has started",
            "task_id": task_id
        })

    except Exception as e:
        logger.error(f"Error restoring Gitea: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/gitea/{gitea_name}/info")
async def get_gitea_info(gitea_name: str):
    """Gets Gitea information including last successful backup"""
    try:
        config_manager.reload_config()

        # Find the correct Gitea instance
        gitea = None
        for g in config_manager.config.giteas:
            if g.name == gitea_name:
                gitea = g
                break

        if not gitea:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Gitea {gitea_name} not found"}
            )

        # Find last successful backup from history
        last_successful_backup = None
        for result in backup_history:
            if result.name == gitea_name and result.backup_type == "gitea" and result.success:
                last_successful_backup = result
                break

        info = {
            "success": True,
            "name": gitea.name,
            "ssh_host": gitea.ssh_host,
            "gitea_user": gitea.gitea_user,
            "gitea_path": gitea.gitea_path
        }

        # Add last backup information
        if last_successful_backup:
            info['last_backup'] = {
                'timestamp': last_successful_backup.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                'message': last_successful_backup.message,
                'bytes_transferred': last_successful_backup.bytes_transferred
            }
        else:
            info['last_backup'] = None

        return JSONResponse(content=info)

    except Exception as e:
        logger.error(f"Error getting Gitea information: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.get("/gitea/{gitea_name}/status")
async def check_gitea_server_status(gitea_name: str):
    """Checks Gitea server status and verifies paths"""
    try:
        config_manager.reload_config()

        # Find the correct Gitea instance
        gitea = None
        for g in config_manager.config.giteas:
            if g.name == gitea_name:
                gitea = g
                break

        if not gitea:
            return JSONResponse(
                status_code=404,
                content={"online": False, "message": f"Gitea {gitea_name} not found"}
            )

        # Check server availability
        host = gitea.ssh_host
        server_status = ServerManager.check_server_status(host)

        if not server_status["online"]:
            # If server is not online, return only basic status
            return JSONResponse(content=server_status)

        # Server is online, verify paths
        backup_mgr = BackupManager(config_manager.config)
        paths_verification = backup_mgr.verify_gitea_paths(gitea)

        # Combine results
        result = {
            "online": True,
            "message": server_status["message"],
            "paths_verified": True,
            "paths": paths_verification["paths"],
            "paths_ok": paths_verification["success"],
            "paths_message": paths_verification["message"]
        }

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error checking Gitea server status: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"online": False, "message": str(e)}
        )


@app.post("/gitea/{gitea_name}/wakeup")
async def wake_up_gitea_server(gitea_name: str):
    """Wakes up Gitea server using Wake-on-LAN"""
    try:
        config_manager.reload_config()

        # Find the correct Gitea instance
        gitea = None
        for g in config_manager.config.giteas:
            if g.name == gitea_name:
                gitea = g
                break

        if not gitea:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Gitea {gitea_name} not found"}
            )

        mac = gitea.mac_address
        host = gitea.ssh_host

        if not mac:
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": f"MAC address for Gitea {gitea_name} is not configured"}
            )

        result = ServerManager.wake_up_server(mac, host)

        return JSONResponse(content=result)

    except Exception as e:
        logger.error(f"Error waking up Gitea server: {str(e)}")
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.post("/restore/database/{database_name}")
async def restore_database(
    database_name: str,
    request: Request,
    background_tasks: BackgroundTasks,
    backup_file: str,
    target_database: Optional[str] = None
):
    """Restores database from backup"""
    client_ip = request.client.host if request.client else "unknown"

    try:
        config_manager.reload_config()

        # Find the correct database
        database = None
        for db in config_manager.config.databases:
            if db.name == database_name:
                database = db
                break

        if not database:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": f"Database {database_name} not found"}
            )

        task_id = f"restore_{database_name}"

        async def _do_database_restore():
            try:
                await progress_manager.send_progress(task_id, 0, "Starting database restore...", "running")

                loop = asyncio.get_event_loop()
                backup_mgr = BackupManager(config_manager.config, progress_callback=progress_manager, task_id=task_id, event_loop=loop)
                result = await loop.run_in_executor(None, backup_mgr.restore_database, database, backup_file, target_database)

                # Audit log
                details = {
                    "database_name": database_name,
                    "backup_file": backup_file,
                    "target_database": target_database or database.database_name,
                    "message": result.message
                }

                audit_logger.log(
                    AuditAction.BACKUP_DATABASE,
                    success=result.success,
                    details=details,
                    ip_address=client_ip
                )

                if result.success:
                    await progress_manager.send_complete(task_id, True, result.message)
                else:
                    await progress_manager.send_complete(task_id, False, result.message)

            except Exception as e:
                logger.error(f"Error in background restore: {str(e)}")
                await progress_manager.send_complete(task_id, False, f"Error: {str(e)}")

        background_tasks.add_task(_do_database_restore)

        return JSONResponse(content={
            "success": True,
            "message": "Database restore has started",
            "task_id": task_id
        })

    except Exception as e:
        logger.error(f"Error restoring database: {str(e)}")
        audit_logger.log(
            AuditAction.BACKUP_DATABASE,
            success=False,
            details={"database_name": database_name, "error": str(e)},
            ip_address=client_ip
        )
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": str(e)}
        )


@app.websocket("/ws/progress")
async def websocket_progress(websocket: WebSocket):
    """WebSocket endpoint for real-time progress updates"""
    await progress_manager.connect(websocket)
    try:
        while True:
            # Wait for messages from client (keep-alive)
            data = await websocket.receive_text()

            # If client sends 'ping', respond with 'pong'
            if data == "ping":
                await websocket.send_text("pong")

    except WebSocketDisconnect:
        progress_manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {str(e)}")
        progress_manager.disconnect(websocket)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8301)
