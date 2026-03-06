import paramiko
import os
import subprocess
import logging
import asyncio
import re
import json
import platform
import time
import threading
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Optional
from app.models import BackupConfig, FileBackup, BackupResult

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('logs/backup.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Global tracking of running processes for cancellation capability
running_processes = {}


class BackupManager:
    def __init__(self, config: BackupConfig, progress_callback=None, task_id=None, event_loop=None):
        self.config = config
        self.progress_callback = progress_callback
        self.task_id = task_id
        self.event_loop = event_loop  # Main event loop for asyncio communication
        self.progress_lock = threading.Lock()  # Lock for thread-safe progress updates

    def _get_timestamp(self) -> str:
        """Generates timestamp for backup name"""
        return datetime.now().strftime(self.config.settings.timestamp_format)

    def _format_time(self, seconds: float) -> str:
        """Formats time in seconds to human-readable format"""
        if seconds < 60:
            return f"{int(seconds)}s"
        elif seconds < 3600:
            minutes = int(seconds / 60)
            secs = int(seconds % 60)
            return f"{minutes}m {secs}s"
        else:
            hours = int(seconds / 3600)
            minutes = int((seconds % 3600) / 60)
            return f"{hours}h {minutes}m"

    def _format_speed(self, bytes_per_sec: float) -> str:
        """Formats transfer speed"""
        if bytes_per_sec < 1024:
            return f"{bytes_per_sec:.1f} B/s"
        elif bytes_per_sec < 1024 * 1024:
            return f"{bytes_per_sec / 1024:.1f} KB/s"
        elif bytes_per_sec < 1024 * 1024 * 1024:
            return f"{bytes_per_sec / (1024 * 1024):.1f} MB/s"
        else:
            return f"{bytes_per_sec / (1024 * 1024 * 1024):.1f} GB/s"

    def _send_progress(self, progress: int, message: str, status: str = "running", **kwargs):
        """Sends progress update via callback"""
        # Debug logging - what we receive
        logger.info(f"_send_progress called: progress={progress}%, status={status}, kwargs={kwargs}")

        # Extra check for elapsed
        if 'elapsed' in kwargs:
            logger.info(f"  --> elapsed parameter FOUND: {kwargs['elapsed']}")
        else:
            logger.warning(f"  --> elapsed parameter MISSING!")

        if not self.progress_callback or not self.task_id:
            logger.warning(f"Progress callback IS NOT set! progress_callback={self.progress_callback}, task_id={self.task_id}")
            return

        try:
            # Debug logging
            logger.info(f"Sending progress: task_id={self.task_id}, progress={progress}%, elapsed={kwargs.get('elapsed', 'N/A')}, speed={kwargs.get('speed', 'N/A')}")

            # Use saved event loop (if exists)
            if self.event_loop:
                logger.info("Using saved event loop")
                future = asyncio.run_coroutine_threadsafe(
                    self.progress_callback.send_progress(self.task_id, progress, message, status, **kwargs),
                    self.event_loop
                )
                # Wait for result (max 5 seconds)
                future.result(timeout=5.0)
                logger.info("Progress successfully sent via run_coroutine_threadsafe")
            else:
                # Fallback - try to find running loop
                logger.info("Event loop IS NOT saved, trying get_running_loop")
                try:
                    loop = asyncio.get_running_loop()
                    logger.info("Found running loop")
                    future = asyncio.run_coroutine_threadsafe(
                        self.progress_callback.send_progress(self.task_id, progress, message, status, **kwargs),
                        loop
                    )
                    future.result(timeout=5.0)
                except RuntimeError:
                    # If there is no running loop, create a new one
                    logger.info("No running loop, creating new one")
                    loop = asyncio.new_event_loop()
                    asyncio.set_event_loop(loop)
                    loop.run_until_complete(
                        self.progress_callback.send_progress(self.task_id, progress, message, status, **kwargs)
                    )
                    logger.info("Progress sent via new event loop")

        except Exception as e:
            logger.error(f"ERROR sending progress: {str(e)}")
            import traceback
            logger.error(traceback.format_exc())

    def _create_ssh_client(self, host: str, port: int, username: str, password: str = None, key_path: str = None) -> paramiko.SSHClient:
        """
        Creates SSH client with password (simple) or SSH key (optional)

        Args:
            host: SSH server
            port: SSH port
            username: SSH user
            password: SSH password (RECOMMENDED - simple, works everywhere)
            key_path: SSH key (optional, if you don't want password)
        """
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        try:
            if password:
                # Simple solution: password (NO configuration on server!)
                logger.info(f"Connecting to {host} with password")
                client.connect(host, port=port, username=username, password=password, timeout=10)
                logger.info(f"SSH connection successful (password)")
            elif key_path:
                # Alternative: SSH key (requires configuration on server)
                logger.info(f"Connecting to {host} with SSH key: {key_path}")

                # Load key (supports Ed25519, RSA, ECDSA)
                key = None
                for key_class in [paramiko.Ed25519Key, paramiko.RSAKey, paramiko.ECDSAKey]:
                    try:
                        key = key_class.from_private_key_file(key_path)
                        logger.info(f"Loaded {key_class.__name__} key")
                        break
                    except:
                        continue

                if not key:
                    raise ValueError(f"Failed to load SSH key from {key_path}")

                client.connect(host, port=port, username=username, pkey=key, timeout=10)
                logger.info(f"SSH connection successful (key)")
            else:
                raise ValueError("You must provide ssh_password OR ssh_key_path!")

            return client
        except Exception as e:
            logger.error(f"Error connecting SSH to {host}: {str(e)}")
            raise

    def _get_latest_snapshot(self, backup_name: str) -> str:
        """Finds the newest snapshot in the backup directory"""
        try:
            ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            remote_base = f"{self.config.backup_server.backup_dir}/files/{backup_name}"

            # List all snapshots
            stdin, stdout, stderr = ssh.exec_command(f"ls -1 {remote_base} 2>/dev/null | sort -r | head -n 1")
            latest = stdout.read().decode().strip()
            ssh.close()

            if latest:
                return f"{remote_base}/{latest}"
            return None
        except Exception as e:
            logger.debug(f"Error finding newest snapshot: {e}")
            return None

    def _generate_backup_metadata(
        self,
        backup_type: str,
        backup_name: str,
        source_info: Dict,
        destination_info: Dict,
        statistics: Dict,
        additional_info: Optional[Dict] = None
    ) -> Dict:
        """Generates metadata for backup in JSON format"""

        timestamp = datetime.now()

        metadata = {
            "backup_id": f"{backup_name}_{timestamp.strftime('%Y%m%d_%H%M%S')}",
            "created_at": timestamp.isoformat(),
            "backup_type": backup_type,

            "source": source_info,
            "destination": destination_info,
            "statistics": statistics,

            "system": {
                "backup_tool_version": "1.0.0",
                "python_version": platform.python_version(),
                "platform": platform.system()
            }
        }

        # Add additional information if exists
        if additional_info:
            metadata.update(additional_info)

        return metadata

    def _generate_backup_info_text(self, metadata: Dict) -> str:
        """Generates human-readable .info file"""

        info_lines = [
            "# Backup metadata",
            "# Note: Target directory additionally contains .backup-info/ with metadata (+3 items)",
            "",
            "[backup]",
            f"created_at={metadata['created_at']}",
            f"backup_type={metadata['backup_type']}",
            f"backup_id={metadata['backup_id']}",
            ""
        ]

        # Source info
        info_lines.append("[source]")
        for key, value in metadata['source'].items():
            info_lines.append(f"{key}={value}")
        info_lines.append("")

        # Destination info
        info_lines.append("[destination]")
        for key, value in metadata['destination'].items():
            info_lines.append(f"{key}={value}")
        info_lines.append("")

        # Statistics
        info_lines.append("[statistics]")
        for key, value in metadata['statistics'].items():
            info_lines.append(f"{key}={value}")
        info_lines.append("")

        # System info
        info_lines.append("[system]")
        for key, value in metadata['system'].items():
            info_lines.append(f"{key}={value}")
        info_lines.append("")

        # Additional sections
        for key, value in metadata.items():
            if key not in ['backup_id', 'created_at', 'backup_type', 'source', 'destination', 'statistics', 'system']:
                if isinstance(value, dict):
                    info_lines.append(f"[{key}]")
                    for k, v in value.items():
                        info_lines.append(f"{k}={v}")
                    info_lines.append("")

        return "\n".join(info_lines)

    def _save_metadata_to_backup_server(
        self,
        metadata: Dict,
        remote_base_dir: str,
        filename_prefix: str
    ):
        """Saves metadata files to backup server in .backup-info directory"""
        try:
            # Create temporary local files
            temp_dir = Path("backups/temp")
            temp_dir.mkdir(parents=True, exist_ok=True)

            json_file = temp_dir / f"{filename_prefix}.backup.json"
            info_file = temp_dir / f"{filename_prefix}.backup.info"

            # Write JSON
            with open(json_file, 'w', encoding='utf-8') as f:
                json.dump(metadata, f, indent=2, ensure_ascii=False)

            # Write INFO
            with open(info_file, 'w', encoding='utf-8') as f:
                f.write(self._generate_backup_info_text(metadata))

            # Upload to backup server
            ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            sftp = ssh.open_sftp()

            # Create .backup-info directory if it doesn't exist
            metadata_dir = f"{remote_base_dir}/.backup-info"
            try:
                sftp.stat(metadata_dir)
            except FileNotFoundError:
                sftp.mkdir(metadata_dir)
                logger.info(f"Created metadata directory: {metadata_dir}")

            # Upload JSON to .backup-info directory
            remote_json = f"{metadata_dir}/{filename_prefix}.backup.json"
            sftp.put(str(json_file), remote_json)
            logger.info(f"Metadata JSON saved: {remote_json}")

            # Upload INFO to .backup-info directory
            remote_info = f"{metadata_dir}/{filename_prefix}.backup.info"
            sftp.put(str(info_file), remote_info)
            logger.info(f"Metadata INFO saved: {remote_info}")

            sftp.close()
            ssh.close()

            # Clean up temporary files
            json_file.unlink()
            info_file.unlink()

        except Exception as e:
            logger.warning(f"Failed to save metadata: {e}")

    def backup_files(self, file_backup: FileBackup) -> BackupResult:
        """Backs up files via rsync (sync or incremental mode)"""
        mode_desc = "incremental backup" if file_backup.backup_mode == "incremental" else "synchronization"
        logger.info(f"Starting {mode_desc} of files: {file_backup.name} (mode: {file_backup.backup_mode})")

        # DEBUG: Test if progress is being sent
        logger.info(f"DEBUG: task_id={self.task_id}, progress_callback={self.progress_callback is not None}")
        self._send_progress(0, "Starting backup...", "running", elapsed="0s", speed="")

        # Capture start time for metadata
        start_time = datetime.now()
        snapshot_timestamp = None

        try:
            is_remote = file_backup.ssh_host is not None
            backup_host = f"{self.config.backup_server.username}@{self.config.backup_server.host}"

            # Determine target directory by mode
            if file_backup.backup_mode == "incremental":
                # Incremental: create snapshot with timestamp
                timestamp = self._get_timestamp()
                snapshot_timestamp = timestamp  # Save for metadata
                remote_dir = f"{self.config.backup_server.backup_dir}/files/{file_backup.name}/{timestamp}/"
            else:
                # Sync: single directory (overwrites old files)
                remote_dir = f"{self.config.backup_server.backup_dir}/files/{file_backup.name}/"

            # Create SSH connection to create remote directory
            ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            # Create remote directory if it doesn't exist
            stdin, stdout, stderr = ssh.exec_command(f"mkdir -p {remote_dir}")
            stdout.channel.recv_exit_status()
            ssh.close()

            if is_remote:
                # REMOTE files: must run rsync ON the source server
                # which then copies to backup server (rsync doesn't support remote-to-remote)
                logger.info(f"Backing up remote files from {file_backup.ssh_host}:{file_backup.source_path}")

                # Connect SSH to source server
                source_ssh = self._create_ssh_client(
                    file_backup.ssh_host,
                    file_backup.ssh_port,
                    file_backup.ssh_username,
                    file_backup.ssh_password
                )

                # Build rsync parameters by mode
                if file_backup.backup_mode == "incremental":
                    # Incremental: use --link-dest to newest snapshot
                    latest_snapshot = self._get_latest_snapshot(file_backup.name)
                    if latest_snapshot:
                        link_dest_option = f"--link-dest='{latest_snapshot}'"
                        logger.info(f"Incremental backup with reference to: {latest_snapshot}")
                    else:
                        link_dest_option = ""
                        logger.info("First incremental snapshot (no previous)")
                    rsync_update_option = ""
                else:
                    # Sync: use --update (overwrites older files)
                    link_dest_option = ""
                    rsync_update_option = "--update"

                # Build rsync command to run ON the source server
                # It copies local files (from source server perspective) to backup server
                # Using full paths for non-interactive SSH
                # --rsync-path for FreeBSD where rsync is in /usr/local/bin/
                remote_rsync_cmd = (
                    f"/usr/bin/sshpass -p '{self.config.backup_server.password}' "
                    f"/usr/bin/rsync -a {rsync_update_option} {link_dest_option} --info=progress2 --stats "
                    f"--rsync-path='/usr/local/bin/rsync' "
                    f"-e '/usr/bin/ssh -p {self.config.backup_server.port} -o StrictHostKeyChecking=no' "
                    f"'{file_backup.source_path}/' "
                    f"'{backup_host}:{remote_dir}'"
                )

                logger.info(f"Starting rsync on {file_backup.ssh_host}")

                # Run rsync command on remote source server
                stdin, stdout, stderr = source_ssh.exec_command(remote_rsync_cmd, timeout=3600)

                # Read output real-time
                stats_output = ""
                start_time = datetime.now()
                last_time_update = 0
                current_speed = ""
                current_progress_pct = 10

                logger.info(f"Starting to read rsync output for remote {file_backup.name}")

                # Read line by line for progress updates
                while True:
                    # Non-blocking read
                    if stdout.channel.recv_ready():
                        line = stdout.readline()
                        if not line:
                            break

                        stats_output += line
                        elapsed = (datetime.now() - start_time).total_seconds()
                        elapsed_str = self._format_time(elapsed)

                        # Parse rsync --info=progress2 output
                        if re.search(r'\d+%', line):
                            try:
                                match = re.search(r'(\d+)%', line)
                                if match:
                                    rsync_pct = int(match.group(1))
                                    current_progress_pct = min(10 + int(rsync_pct * 0.85), 95)

                                    speed_match = re.search(r'([\d.]+[KMG]B/s)', line)
                                    if speed_match:
                                        current_speed = speed_match.group(1)

                                    # Send progress
                                    self._send_progress(
                                        current_progress_pct,
                                        f"Copying files...",
                                        "running",
                                        elapsed=elapsed_str,
                                        speed=current_speed if current_speed else ""
                                    )
                                    last_time_update = elapsed
                            except Exception as e:
                                logger.debug(f"Error parsing progress: {e}")

                    # Send time update every second even without rsync output
                    elapsed = (datetime.now() - start_time).total_seconds()
                    if elapsed - last_time_update >= 1.0:
                        last_time_update = elapsed
                        elapsed_str = self._format_time(elapsed)
                        self._send_progress(
                            current_progress_pct,
                            f"Copying files...",
                            "running",
                            elapsed=elapsed_str,
                            speed=current_speed if current_speed else ""
                        )

                    # Check if process has finished
                    if stdout.channel.exit_status_ready():
                        # Read remaining lines
                        remaining = stdout.read().decode()
                        if remaining:
                            stats_output += remaining
                        break

                    # Short wait
                    time.sleep(0.1)

                # Wait for completion
                exit_status = stdout.channel.recv_exit_status()
                stderr_text = stderr.read().decode()

                source_ssh.close()

                if exit_status != 0:
                    error_msg = stderr_text if stderr_text else stats_output
                    raise Exception(f"rsync failed on remote server: {error_msg}")
            else:
                # LOCAL files: copy from local disk to backup server
                source_path = Path(file_backup.source_path)
                if not source_path.exists():
                    error_msg = (
                        f"Local path does not exist: {source_path}\n"
                        f"NOTE: If the application runs in Docker, check that the path is mapped in docker-compose.yml volumes. "
                        f"Example: - {source_path}:{source_path}:ro"
                    )
                    raise FileNotFoundError(error_msg)

                logger.info(f"Backing up local files from {source_path}")

                # Build rsync parameters by mode
                if file_backup.backup_mode == "incremental":
                    # Incremental: use --link-dest to newest snapshot
                    latest_snapshot = self._get_latest_snapshot(file_backup.name)
                    if latest_snapshot:
                        link_dest_option = f"--link-dest='{latest_snapshot}'"
                        logger.info(f"Incremental backup with reference to: {latest_snapshot}")
                    else:
                        link_dest_option = ""
                        logger.info("First incremental snapshot (no previous)")
                    rsync_update_option = ""
                else:
                    # Sync: use --update (overwrites older files)
                    link_dest_option = ""
                    rsync_update_option = "--update"

                # rsync command with the following parameters:
                # -a : archive mode (preserves permissions, timestamps, etc.)
                # --update : (sync mode) copies only files newer than those on target
                # --link-dest : (incremental mode) hardlinks to unchanged files
                # --info=progress2 : overall progress (not per-file)
                # --stats : shows statistics
                # ionice -c3 : idle I/O priority (doesn't load disk)
                # nice -n 19 : lowest CPU priority
                rsync_cmd = (
                    f"ionice -c3 nice -n 19 rsync -a {rsync_update_option} {link_dest_option} --info=progress2 --stats "
                    f"-e 'ssh -p {self.config.backup_server.port} -o StrictHostKeyChecking=no' "
                    f"'{source_path}/' "
                    f"'{backup_host}:{remote_dir}'"
                )

                # Use sshpass for backup server password
                rsync_with_pass = (
                    f"sshpass -p '{self.config.backup_server.password}' "
                    f"{rsync_cmd}"
                )

                logger.info(f"Starting rsync: {file_backup.name}")

                # Use Popen for real-time output
                # preexec_fn=os.setsid creates a new process group for easier termination
                process = subprocess.Popen(
                    rsync_with_pass,
                    shell=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                    preexec_fn=os.setsid  # Creates new process session
                )

                # Save process for cancellation capability
                if self.task_id:
                    running_processes[self.task_id] = process

                stats_output = ""
                last_progress_update = 0
                last_time_update = 0
                bytes_transferred = 0
                total_bytes = 0
                current_speed = ""
                current_progress_pct = 10

                logger.info(f"Starting to read rsync output for {file_backup.name}")

                # Read output real-time
                for line in iter(process.stdout.readline, ''):
                    if not line:
                        break

                    stats_output += line
                    elapsed = (datetime.now() - start_time).total_seconds()
                    elapsed_str = self._format_time(elapsed)

                    # Parse rsync --info=progress2 output
                    # Format: "     123,456,789  45%  123.45MB/s    0:00:12"
                    if re.search(r'\d+%', line):
                        # Update progress with each rsync output containing percentage
                        try:
                            # Parse progress line
                            match = re.search(r'(\d+)%', line)
                            if match:
                                rsync_pct = int(match.group(1))
                                current_progress_pct = min(10 + int(rsync_pct * 0.85), 95)

                                # Parse speed if present
                                speed_match = re.search(r'([\d.]+[KMG]B/s)', line)
                                if speed_match:
                                    current_speed = speed_match.group(1)

                                # Send progress
                                self._send_progress(
                                    current_progress_pct,
                                    f"Copying files...",
                                    "running",
                                    elapsed=elapsed_str,
                                    speed=current_speed if current_speed else ""
                                )
                                last_time_update = elapsed
                        except Exception as e:
                            logger.debug(f"Error parsing progress: {e}")
                    else:
                        # Even without rsync progress output, send time update every second
                        if elapsed - last_time_update >= 1.0:
                            last_time_update = elapsed
                            self._send_progress(
                                current_progress_pct,
                                f"Copying files...",
                                "running",
                                elapsed=elapsed_str,
                                speed=current_speed if current_speed else ""
                            )

                process.wait()

                # Remove from running_processes
                if self.task_id and self.task_id in running_processes:
                    del running_processes[self.task_id]

                # Read stderr
                stderr = process.stderr.read()

                if process.returncode != 0:
                    error_msg = stderr if stderr else stats_output
                    raise Exception(f"rsync failed: {error_msg}")

                # Parse rsync output for statistics

            # Look for transfer information
            transferred_files = 0
            total_size = 0
            files_created = 0
            files_deleted = 0
            total_files_in_backup = 0

            logger.debug(f"Parsing rsync output for {file_backup.name}")
            for line in stats_output.split('\n'):
                # Try different formats for file count
                if 'Number of files transferred:' in line or 'Number of regular files transferred:' in line:
                    try:
                        transferred_files = int(line.split(':')[1].strip().split()[0])
                        logger.debug(f"Found transferred_files: {transferred_files}")
                    except Exception as e:
                        logger.warning(f"Error parsing transferred_files: {e}, line: {line}")
                # Count of created files
                elif 'Number of created files:' in line:
                    try:
                        files_created = int(line.split(':')[1].strip().split()[0])
                        logger.debug(f"Found created files: {files_created}")
                    except Exception as e:
                        logger.debug(f"Error parsing created files: {e}")
                # Total file count - parse only regular files (not directories)
                elif 'Number of files:' in line and 'reg:' in line:
                    try:
                        # Format: "Number of files: 36,538 (reg: 36,498, dir: 36)"
                        # We want only regular files, not total count (which includes directories)
                        match = re.search(r'reg:\s*([\d,]+)', line)
                        if match:
                            # Remove commas from number
                            total_files_in_backup = int(match.group(1).replace(',', ''))
                            logger.debug(f"Found regular files: {total_files_in_backup} from line: {line}")
                    except Exception as e:
                        logger.debug(f"Error parsing total files: {e}")
                # Size of transferred data
                elif 'Total transferred file size:' in line:
                    try:
                        size_str = line.split(':')[1].strip().split()[0]
                        # Rsync uses dot as thousands separator (e.g. "404.650" = 404650 bytes)
                        total_size = int(size_str.replace(',', '').replace('.', ''))
                        logger.debug(f"Found total_size: {total_size} bytes")
                    except Exception as e:
                        logger.warning(f"Error parsing total_size: {e}, line: {line}")
                # Alternative parsing for other rsync formats
                elif 'sent' in line and 'bytes' in line and 'received' in line:
                    try:
                        # Format: "sent 1234 bytes  received 5678 bytes  ..."
                        parts = line.split()
                        sent_idx = parts.index('sent')
                        sent_bytes = int(parts[sent_idx + 1].replace(',', ''))
                        if total_size == 0:  # Use only if we haven't found total_size yet
                            total_size = sent_bytes
                            logger.debug(f"Alternative parsing - sent bytes: {sent_bytes}")
                    except Exception as e:
                        logger.debug(f"Error in alternative parsing: {e}")

            # If we didn't find transferred file count from stats, use created files count
            if transferred_files == 0 and files_created > 0:
                transferred_files = files_created
                logger.debug(f"Used created files: {transferred_files}")

            total_info = f", total {total_files_in_backup} files" if total_files_in_backup > 0 else ""
            logger.info(f"File backup {file_backup.name} completed: {backup_host}:{remote_dir}, {transferred_files} new/changed{total_info}, {total_size} bytes")
            logger.info(f"Note: Target additionally contains .backup-info/ directory with metadata (2 files + 1 directory)")

            # Calculate duration
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()

            # Message by mode
            if file_backup.backup_mode == "incremental":
                message = f"Successfully created incremental snapshot: {backup_host}:{remote_dir}"
            else:
                message = f"Successfully synchronized to {backup_host}:{remote_dir}"

            if transferred_files > 0:
                message += f" ({transferred_files} new/changed files)"

            # Generate metadata
            try:
                source_info = {
                    "host": file_backup.ssh_host if is_remote else "localhost",
                    "path": file_backup.source_path,
                    "is_remote": is_remote
                }
                if is_remote:
                    source_info["ssh_user"] = file_backup.ssh_username

                destination_info = {
                    "server": self.config.backup_server.host,
                    "path": remote_dir
                }

                statistics = {
                    "total_files": total_files_in_backup,
                    "total_size_bytes": total_size,
                    "transferred_bytes": total_size,
                    "duration_seconds": round(duration, 2),
                    "start_time": start_time.isoformat(),
                    "end_time": end_time.isoformat(),
                    "note": "Target directory additionally contains .backup-info/ directory with metadata (+3 items)"
                }

                # Add files_count only if we transferred something
                if transferred_files > 0:
                    statistics["files_count"] = transferred_files

                additional_info = {}
                if file_backup.backup_mode == "incremental":
                    additional_info["incremental"] = {
                        "snapshot": snapshot_timestamp,
                        "backup_mode": "incremental"
                    }
                    # Find previous snapshot
                    previous = self._get_latest_snapshot(file_backup.name)
                    if previous and snapshot_timestamp:
                        # Extract only timestamp from path
                        prev_timestamp = previous.split('/')[-1]
                        if prev_timestamp != snapshot_timestamp:
                            additional_info["incremental"]["previous_snapshot"] = prev_timestamp
                            additional_info["incremental"]["is_first_snapshot"] = False
                        else:
                            additional_info["incremental"]["is_first_snapshot"] = True
                    else:
                        additional_info["incremental"]["is_first_snapshot"] = True
                else:
                    additional_info["sync"] = {
                        "backup_mode": "sync"
                    }

                metadata = self._generate_backup_metadata(
                    backup_type="files",
                    backup_name=file_backup.name,
                    source_info=source_info,
                    destination_info=destination_info,
                    statistics=statistics,
                    additional_info=additional_info
                )

                # Save metadata to backup server in .backup-info directory
                # For both modes we use base directory (without timestamp)
                metadata_base_dir = f"{self.config.backup_server.backup_dir}/files/{file_backup.name}"

                # Filename always contains timestamp
                if file_backup.backup_mode == "incremental":
                    # For incremental: use snapshot timestamp
                    filename_prefix = f"{file_backup.name}_{snapshot_timestamp}"
                else:
                    # For sync: use current timestamp
                    filename_prefix = f"{file_backup.name}_{end_time.strftime('%Y%m%d_%H%M%S')}"

                self._save_metadata_to_backup_server(metadata, metadata_base_dir, filename_prefix)

            except Exception as meta_error:
                logger.warning(f"Failed to save metadata for {file_backup.name}: {meta_error}")

            return BackupResult(
                success=True,
                backup_type="files",
                name=file_backup.name,
                timestamp=datetime.now(),
                message=message,
                log=f"Mode: {file_backup.backup_mode}, Transferred files: {transferred_files}, Size: {total_size} bytes",
                bytes_transferred=total_size,
                files_count=transferred_files,
                destination=remote_dir
            )

        except Exception as e:
            logger.error(f"Error backing up files {file_backup.name}: {str(e)}")
            return BackupResult(
                success=False,
                backup_type="files",
                name=file_backup.name,
                timestamp=datetime.now(),
                message=f"Error: {str(e)}"
            )

    def backup_database(self, database) -> BackupResult:
        """Backs up PostgreSQL database"""
        timestamp = self._get_timestamp()
        backup_name = f"{database.database_name}_{timestamp}.sql"

        logger.info(f"Starting database backup: {database.name} ({database.database_name})")
        self._send_progress(5, f"Creating dump of database {database.database_name}")

        # Capture start time for metadata
        start_time = datetime.now()

        try:
            is_local = database.ssh_host is None or database.ssh_host in ["localhost", "127.0.0.1"]

            if is_local:
                # LOCAL database - run pg_dump directly
                logger.info(f"Backing up local database {database.host}:{database.port}/{database.database_name}")

                local_backup_dir = Path("backups")
                local_backup_dir.mkdir(exist_ok=True)

                if self.config.settings.compression:
                    backup_name = f"{database.database_name}_{timestamp}.sql.gz"
                    local_dump = local_backup_dir / backup_name
                    dump_cmd = (
                        f"PGPASSWORD='{database.password}' "
                        f"pg_dump -h {database.host} "
                        f"-p {database.port} "
                        f"-U {database.username} "
                        f"-d {database.database_name} "
                        f"| gzip > {local_dump}"
                    )
                else:
                    local_dump = local_backup_dir / backup_name
                    dump_cmd = (
                        f"PGPASSWORD='{database.password}' "
                        f"pg_dump -h {database.host} "
                        f"-p {database.port} "
                        f"-U {database.username} "
                        f"-d {database.database_name} "
                        f"> {local_dump}"
                    )

                self._send_progress(20, "Starting pg_dump")

                # Run pg_dump locally
                result = subprocess.run(
                    dump_cmd,
                    shell=True,
                    capture_output=True,
                    text=True
                )

                if result.returncode != 0:
                    raise Exception(f"pg_dump failed: {result.stderr}")

                self._send_progress(50, f"Dump created ({local_dump.stat().st_size} bytes)")

            else:
                # REMOTE database - existing code via SSH
                logger.info(f"Backing up remote database via SSH: {database.ssh_host}")

                # Connect to database server via SSH
                db_ssh = self._create_ssh_client(
                    database.ssh_host,
                    database.ssh_port,
                    database.ssh_username,
                    database.ssh_password
                )

                # Run pg_dump on remote server
                dump_cmd = (
                    f"PGPASSWORD='{database.password}' "
                    f"pg_dump -h {database.host} "
                    f"-p {database.port} "
                    f"-U {database.username} "
                    f"-d {database.database_name} "
                )

                if self.config.settings.compression:
                    backup_name = f"{database.database_name}_{timestamp}.sql.gz"
                    dump_cmd += f"| gzip > /tmp/{backup_name}"
                else:
                    dump_cmd += f"> /tmp/{backup_name}"

                self._send_progress(20, "Starting pg_dump on remote server")

                stdin, stdout, stderr = db_ssh.exec_command(dump_cmd)
                exit_status = stdout.channel.recv_exit_status()

                if exit_status != 0:
                    error = stderr.read().decode()
                    raise Exception(f"pg_dump failed: {error}")

                self._send_progress(50, "Dump created on remote server")

            # For remote DB: download dump from database server
            if not is_local:
                self._send_progress(55, "Downloading dump from DB server")
                sftp_db = db_ssh.open_sftp()
                local_backup_dir = Path("backups")
                local_backup_dir.mkdir(exist_ok=True)
                local_dump = local_backup_dir / backup_name

                sftp_db.get(f"/tmp/{backup_name}", str(local_dump))
                self._send_progress(65, f"Dump downloaded ({local_dump.stat().st_size} bytes)")

                # Remove dump from database server
                sftp_db.remove(f"/tmp/{backup_name}")
                sftp_db.close()
                db_ssh.close()

            # Upload to backup server
            self._send_progress(70, "Connecting to backup server")
            backup_ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            sftp_backup = backup_ssh.open_sftp()

            # Create remote directory
            remote_dir = f"{self.config.backup_server.backup_dir}/database/{database.name}"
            try:
                sftp_backup.stat(remote_dir)
            except:
                stdin, stdout, stderr = backup_ssh.exec_command(f"mkdir -p {remote_dir}")
                stdout.channel.recv_exit_status()

            remote_path = f"{remote_dir}/{backup_name}"
            self._send_progress(75, f"Copying dump to backup server")

            # Get file size before upload
            file_size = local_dump.stat().st_size

            sftp_backup.put(str(local_dump), remote_path)
            self._send_progress(95, f"Dump copied ({file_size} bytes)")

            sftp_backup.close()
            backup_ssh.close()

            logger.info(f"Database backup {database.name} completed: {remote_path}")

            # Calculate duration
            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()

            # Remove local dump (move to finally block)
            # local_dump.unlink() - moved below

            # Generate metadata
            try:
                source_info = {
                    "host": database.ssh_host if not is_local else "localhost",
                    "database_name": database.database_name,
                    "database_type": database.type,
                    "database_host": database.host,
                    "database_port": database.port,
                    "is_remote": not is_local
                }

                destination_info = {
                    "server": self.config.backup_server.host,
                    "path": remote_path,
                    "directory": remote_dir
                }

                statistics = {
                    "file_size_bytes": file_size,
                    "transferred_bytes": file_size,
                    "duration_seconds": round(duration, 2),
                    "start_time": start_time.isoformat(),
                    "end_time": end_time.isoformat()
                }

                additional_info = {
                    "database": {
                        "compression": self.config.settings.compression,
                        "backup_file": backup_name,
                        "pg_dump_version": "pg_dump"
                    }
                }

                metadata = self._generate_backup_metadata(
                    backup_type="database",
                    backup_name=database.name,
                    source_info=source_info,
                    destination_info=destination_info,
                    statistics=statistics,
                    additional_info=additional_info
                )

                # Save metadata to backup server in .backup-info directory
                # For databases: use base directory (database/name)
                metadata_base_dir = f"{self.config.backup_server.backup_dir}/database/{database.name}"

                # Filename contains database_name and timestamp
                filename_prefix = f"{database.database_name}_{timestamp}"

                self._save_metadata_to_backup_server(metadata, metadata_base_dir, filename_prefix)

            except Exception as meta_error:
                logger.warning(f"Failed to save metadata for database {database.name}: {meta_error}")

            return BackupResult(
                success=True,
                backup_type="database",
                name=database.name,
                timestamp=datetime.now(),
                message=f"Successfully backed up to {remote_path}",
                log=f"Dump: {backup_name}, Size: {file_size} bytes",
                bytes_transferred=file_size
            )

        except Exception as e:
            logger.error(f"Error backing up database {database.name}: {str(e)}")
            return BackupResult(
                success=False,
                backup_type="database",
                name=database.name,
                timestamp=datetime.now(),
                message=f"Error: {str(e)}"
            )
        finally:
            # Always remove local dump (even on error)
            try:
                if 'local_dump' in locals() and local_dump.exists():
                    local_dump.unlink()
                    logger.debug(f"Local dump deleted: {local_dump}")
            except Exception as cleanup_error:
                logger.warning(f"Failed to delete local dump {local_dump}: {cleanup_error}")

    def backup_gitea(self, gitea):
        """Backs up Gitea using gitea dump"""
        # Start of backup - start progress thread for the entire process
        start_time = datetime.now()
        stop_progress_thread = threading.Event()
        current_progress = [5]  # List so we can modify from thread function
        current_message = ["Starting Gitea backup"]
        current_speed = [""]  # Current speed (for downloading)
        current_eta = [""]    # Current ETA (for downloading)

        # Thread for sending progress updates during the ENTIRE process
        def send_progress_updates():
            try:
                logger.info("========== Gitea Progress thread STARTING ==========")
                last_update = -1.0
                iteration = 0
                while not stop_progress_thread.is_set():
                    iteration += 1
                    elapsed = (datetime.now() - start_time).total_seconds()

                    if elapsed - last_update >= 1.0:
                        last_update = elapsed
                        elapsed_str = self._format_time(elapsed)

                        # Prepare kwargs
                        kwargs = {"elapsed": elapsed_str}
                        if current_speed[0]:
                            kwargs["speed"] = current_speed[0]
                        if current_eta[0]:
                            kwargs["eta"] = current_eta[0]

                        logger.info(f"[Gitea Thread {iteration}] Progress: {current_progress[0]}%, elapsed={elapsed_str}, speed={current_speed[0]}, eta={current_eta[0]}")

                        try:
                            self._send_progress(
                                current_progress[0],
                                current_message[0],
                                "running",
                                **kwargs
                            )
                        except Exception as e:
                            logger.error(f"[Gitea Thread {iteration}] Error: {e}")

                    time.sleep(0.5)
                logger.info(f"========== Gitea Progress thread ENDING ==========")
            except Exception as e:
                logger.error(f"FATAL in Gitea progress thread: {e}")

        # Start progress thread RIGHT at the beginning
        logger.info("Starting Gitea progress thread...")
        progress_thread = threading.Thread(target=send_progress_updates, daemon=True)
        progress_thread.start()
        time.sleep(0.1)
        logger.info(f"Gitea progress thread started, alive={progress_thread.is_alive()}")

        try:
            # DEBUG: Test if progress is being sent
            logger.info(f"DEBUG Gitea: task_id={self.task_id}, progress_callback={self.progress_callback is not None}")

            current_message[0] = f"Connecting to Gitea server {gitea.ssh_host}"

            # SSH connection to Gitea server (with SSH key)
            ssh = self._create_ssh_client(
                gitea.ssh_host,
                gitea.ssh_port,
                gitea.ssh_username,
                gitea.ssh_password,
                gitea.ssh_key_path
            )

            logger.info(f"Backing up Gitea {gitea.name} from {gitea.ssh_host}")

            # Create temporary directory (sudo with password)
            current_progress[0] = 10
            current_message[0] = "Creating temporary directory"
            stdin, stdout, stderr = ssh.exec_command(f"echo '{gitea.sudo_password}' | sudo -S -u {gitea.gitea_user} mkdir -p {gitea.backup_temp_dir}")
            stdout.channel.recv_exit_status()

            # Run gitea dump (sudo with password - NO sudoers!)
            current_progress[0] = 15
            current_message[0] = "Starting gitea dump (may take several minutes)"

            dump_cmd = (
                f"cd {gitea.backup_temp_dir} && "
                f"echo '{gitea.sudo_password}' | sudo -S -u {gitea.gitea_user} {gitea.gitea_path} dump -c {gitea.config_path}"
            )

            logger.info(f"Starting gitea dump as user {gitea.gitea_user}")
            # Set timeout for SSH session (to prevent expiration)
            ssh.get_transport().set_keepalive(30)  # keepalive every 30 seconds
            stdin, stdout, stderr = ssh.exec_command(dump_cmd, timeout=3600)

            # Read output
            current_progress[0] = 20
            current_message[0] = "Gitea dump running..."

            logger.info(f"Gitea dump started, reading output...")

            # Read output in main thread (blocking is OK)
            output_lines = []
            for line in iter(stdout.readline, ''):
                if not line:
                    break
                output_lines.append(line)
                logger.debug(f"Gitea dump output: {line.rstrip()}")

                # Progress grows with time (20% - 70%)
                elapsed = (datetime.now() - start_time).total_seconds()
                current_progress[0] = min(20 + int(elapsed / 10), 70)

            exit_status = stdout.channel.recv_exit_status()
            stderr_text = stderr.read().decode()
            logger.info(f"Gitea dump completed with exit status {exit_status}, output lines: {len(output_lines)}")

            if exit_status != 0:
                raise Exception(f"gitea dump failed: {stderr_text}")

            # Continue
            current_progress[0] = 75
            current_message[0] = "Gitea dump completed, looking for ZIP file"

            # Find created ZIP file
            stdin, stdout, stderr = ssh.exec_command(
                f"ls -t {gitea.backup_temp_dir}/gitea-dump-*.zip | head -1"
            )
            zip_path = stdout.read().decode().strip()

            if not zip_path:
                raise Exception("Gitea dump ZIP file was not created")

            logger.info(f"Found Gitea dump: {zip_path}")

            # ZIP file size
            stdin, stdout, stderr = ssh.exec_command(f"stat -f%z {zip_path} 2>/dev/null || stat -c%s {zip_path}")
            file_size = int(stdout.read().decode().strip())

            logger.info(f"Gitea dump size: {file_size} bytes")

            # Change permissions so SSH user can read the file via SFTP
            # Using sudo with password (NO sudoers!)
            stdin, stdout, stderr = ssh.exec_command(f"echo '{gitea.sudo_password}' | sudo -S -u {gitea.gitea_user} chmod 640 {zip_path}")
            chmod_status = stdout.channel.recv_exit_status()
            if chmod_status != 0:
                logger.warning(f"chmod with sudo failed, trying directly")
                stdin, stdout, stderr = ssh.exec_command(f"chmod 640 {zip_path}")
                stdout.channel.recv_exit_status()
            logger.info(f"Permissions changed to 640 (rw-r-----) for SFTP access")

            # Download ZIP file
            current_progress[0] = 80
            current_message[0] = f"Downloading Gitea dump ({file_size} bytes)"

            sftp = ssh.open_sftp()
            local_zip = Path("backups/temp") / Path(zip_path).name
            local_zip.parent.mkdir(parents=True, exist_ok=True)

            # Callback for tracking download progress
            download_start = datetime.now()
            last_bytes = [0]
            last_speed_update = [download_start]

            def download_callback(transferred, total):
                """Callback called during SFTP download"""
                now = datetime.now()
                elapsed_download = (now - download_start).total_seconds()

                # Update progress (80-85%)
                if total > 0:
                    download_pct = (transferred / total) * 100
                    current_progress[0] = int(80 + (download_pct * 0.05))  # 80% - 85%

                # Calculate speed every second
                time_since_last = (now - last_speed_update[0]).total_seconds()
                if time_since_last >= 0.5:  # Update every 0.5s
                    bytes_diff = transferred - last_bytes[0]
                    speed_bps = bytes_diff / time_since_last if time_since_last > 0 else 0

                    # Format speed
                    if speed_bps > 1024*1024:
                        speed_str = f"{speed_bps/(1024*1024):.1f} MB/s"
                    elif speed_bps > 1024:
                        speed_str = f"{speed_bps/1024:.1f} KB/s"
                    else:
                        speed_str = f"{speed_bps:.0f} B/s"

                    # Calculate ETA
                    remaining = total - transferred
                    if speed_bps > 0:
                        eta_seconds = remaining / speed_bps
                        eta_str = self._format_time(eta_seconds)
                    else:
                        eta_str = "-"

                    # Update global variables for progress thread
                    current_message[0] = f"Downloading Gitea dump ({transferred}/{total} bytes)"
                    current_speed[0] = speed_str  # Set speed
                    current_eta[0] = eta_str      # Set ETA

                    last_bytes[0] = transferred
                    last_speed_update[0] = now

            logger.info(f"Starting to download Gitea dump: {file_size} bytes")
            sftp.get(zip_path, str(local_zip), callback=download_callback)
            sftp.close()
            logger.info(f"Gitea dump downloaded: {local_zip}")

            # Upload to backup server (clear speed and ETA)
            current_progress[0] = 85
            current_message[0] = "Copying to backup server"
            current_speed[0] = ""
            current_eta[0] = ""

            backup_ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            # Directory for Gitea backups
            remote_dir = f"{self.config.backup_server.backup_dir}/gitea/{gitea.name}"
            sftp_backup = backup_ssh.open_sftp()

            try:
                sftp_backup.stat(remote_dir)
            except FileNotFoundError:
                # Create directory including parent directories
                dirs_to_create = remote_dir.split('/')
                current_path = ""
                for dir_name in dirs_to_create:
                    if not dir_name:
                        continue
                    current_path += f"/{dir_name}"
                    try:
                        sftp_backup.stat(current_path)
                    except FileNotFoundError:
                        sftp_backup.mkdir(current_path)

            remote_path = f"{remote_dir}/{local_zip.name}"
            sftp_backup.put(str(local_zip), remote_path)
            sftp_backup.close()
            backup_ssh.close()

            logger.info(f"Gitea dump uploaded: {remote_path}")

            # Clean up temporary files
            current_progress[0] = 95
            current_message[0] = "Cleaning up temporary files"

            # Remove ZIP from Gitea server
            stdin, stdout, stderr = ssh.exec_command(f"rm -f {zip_path}")
            stdout.channel.recv_exit_status()

            # Remove local ZIP
            local_zip.unlink()

            ssh.close()

            # Generate metadata
            try:
                end_time = datetime.now()
                duration = (end_time - start_time).total_seconds()

                source_info = {
                    "host": gitea.ssh_host,
                    "gitea_name": gitea.name,
                    "gitea_user": gitea.gitea_user
                }

                destination_info = {
                    "server": self.config.backup_server.host,
                    "path": remote_dir
                }

                statistics = {
                    "backup_file": local_zip.name,
                    "total_size_bytes": file_size,
                    "duration_seconds": round(duration, 2),
                    "start_time": start_time.isoformat(),
                    "end_time": end_time.isoformat(),
                    "note": "Complete Gitea backup created using 'gitea dump'"
                }

                additional_info = {
                    "gitea": {
                        "config_path": gitea.config_path,
                        "gitea_path": gitea.gitea_path,
                        "backup_method": "gitea dump"
                    }
                }

                metadata = self._generate_backup_metadata(
                    backup_type="gitea",
                    backup_name=gitea.name,
                    source_info=source_info,
                    destination_info=destination_info,
                    statistics=statistics,
                    additional_info=additional_info
                )

                # Save metadata
                filename_prefix = f"{gitea.name}_{datetime.now().strftime(self.config.settings.timestamp_format)}"
                self._save_metadata_to_backup_server(metadata, remote_dir, filename_prefix)

            except Exception as meta_error:
                logger.warning(f"Failed to save metadata for Gitea {gitea.name}: {meta_error}")

            current_progress[0] = 100
            current_message[0] = "Gitea backup completed"

            # Stop progress thread
            logger.info("Gitea backup completed, stopping progress thread")
            stop_progress_thread.set()
            progress_thread.join(timeout=2.0)

            return BackupResult(
                success=True,
                backup_type="gitea",
                name=gitea.name,
                timestamp=datetime.now(),
                message=f"Successfully backed up to {remote_path}",
                log=f"Gitea dump: {local_zip.name}, Size: {file_size} bytes",
                bytes_transferred=file_size
            )

        except Exception as e:
            logger.error(f"Error backing up Gitea {gitea.name}: {str(e)}")
            # Stop progress thread also on error
            stop_progress_thread.set()
            progress_thread.join(timeout=1.0)
            return BackupResult(
                success=False,
                backup_type="gitea",
                name=gitea.name,
                timestamp=datetime.now(),
                message=f"Error: {str(e)}"
            )

    def backup_all(self) -> List[BackupResult]:
        """Backs up everything (files, databases, Gitea)"""
        results = []

        # Back up files
        for file_backup in self.config.file_backups:
            if file_backup.enabled:
                result = self.backup_files(file_backup)
                results.append(result)

        # Back up databases
        for database in self.config.databases:
            if database.enabled:
                result = self.backup_database(database)
                results.append(result)

        # Back up Gitea
        for gitea in self.config.giteas:
            if gitea.enabled:
                result = self.backup_gitea(gitea)
                results.append(result)

        return results

    def backup_selected(self, selected_files: List[str], selected_databases: List[str], selected_giteas: List[str]) -> List[BackupResult]:
        """Backs up only selected items"""
        results = []

        # Back up selected files
        for file_backup in self.config.file_backups:
            if file_backup.enabled and file_backup.name in selected_files:
                result = self.backup_files(file_backup)
                results.append(result)

        # Back up selected databases
        for database in self.config.databases:
            if database.enabled and database.name in selected_databases:
                result = self.backup_database(database)
                results.append(result)

        # Back up selected Gitea
        for gitea in self.config.giteas:
            if gitea.enabled and gitea.name in selected_giteas:
                result = self.backup_gitea(gitea)
                results.append(result)

        return results

    def list_file_backups(self, file_backup_name: str) -> dict:
        """List available backups for given file backup"""
        try:
            ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            remote_base = f"{self.config.backup_server.backup_dir}/files/{file_backup_name}"

            # Check if it's incremental or sync
            stdin, stdout, stderr = ssh.exec_command(f"ls -ld {remote_base}")
            output = stdout.read().decode().strip()

            if not output:
                ssh.close()
                return {'success': False, 'message': 'Backup not found'}

            # Check if it's a directory or contains snapshots
            stdin, stdout, stderr = ssh.exec_command(f"ls -1 {remote_base} 2>/dev/null | head -1")
            first_item = stdout.read().decode().strip()

            # If first item is timestamp (YYYYMMDD_HHMMSS), it's incremental
            if first_item and len(first_item) == 15 and '_' in first_item:
                # Incremental - list of snapshots
                stdin, stdout, stderr = ssh.exec_command(f"ls -1t {remote_base}")
                snapshots = stdout.read().decode().strip().split('\n')
                ssh.close()
                return {
                    'success': True,
                    'mode': 'incremental',
                    'snapshots': [s for s in snapshots if s],
                    'message': f'Found {len(snapshots)} snapshots'
                }
            else:
                # Sync - single directory
                ssh.close()
                return {
                    'success': True,
                    'mode': 'sync',
                    'snapshots': ['current'],
                    'message': 'Sync backup (single version)'
                }

        except Exception as e:
            logger.error(f"Error listing backups: {str(e)}")
            return {'success': False, 'message': f'Error: {str(e)}'}

    def restore_files(self, file_backup: FileBackup, snapshot: str = None, restore_path: str = None) -> BackupResult:
        """
        Restores files from backup

        Args:
            file_backup: File backup configuration
            snapshot: For incremental - snapshot name (timestamp), for sync - None or 'current'
            restore_path: Where to restore (if None, restores to original location)
        """
        logger.info(f"Starting file restore: {file_backup.name}")
        self._send_progress(5, f"Preparing restore of {file_backup.name}")

        try:
            # Determine source directory on backup server
            if file_backup.backup_mode == "incremental" and snapshot:
                remote_source = f"{self.config.backup_server.backup_dir}/files/{file_backup.name}/{snapshot}/"
            else:
                remote_source = f"{self.config.backup_server.backup_dir}/files/{file_backup.name}/"

            # Determine target directory
            if restore_path:
                target_path = restore_path
            else:
                target_path = file_backup.source_path

            backup_host = f"{self.config.backup_server.username}@{self.config.backup_server.host}"

            # Determine if restoring locally or remotely
            is_remote_target = file_backup.ssh_host is not None

            if is_remote_target:
                # Restore to remote server
                logger.info(f"Restoring to remote server {file_backup.ssh_host}:{target_path}")

                # Connect to target server
                target_ssh = self._create_ssh_client(
                    file_backup.ssh_host,
                    file_backup.ssh_port,
                    file_backup.ssh_username,
                    file_backup.ssh_password
                )

                # Create target directory
                stdin, stdout, stderr = target_ssh.exec_command(f"mkdir -p {target_path}")
                stdout.channel.recv_exit_status()

                self._send_progress(20, "Starting rsync for restore")

                # rsync command on target server (downloads from backup server)
                # --no-owner --no-group --no-perms --no-times: don't transfer metadata (prevents Read-only errors)
                # -rlv: recursive, symlinks, verbose
                # --progress: show progress (needed for file counting)
                # SSHPASS env var for password
                remote_rsync_cmd = (
                    f"SSHPASS='{self.config.backup_server.password}' "
                    f"/usr/bin/rsync -rlv --no-owner --no-group --no-perms --no-times --progress --stats "
                    f"-e '/usr/bin/sshpass -e /usr/bin/ssh -p {self.config.backup_server.port} -o StrictHostKeyChecking=no' "
                    f"'{backup_host}:{remote_source}' "
                    f"'{target_path}/'"
                )

                stdin, stdout, stderr = target_ssh.exec_command(remote_rsync_cmd, timeout=3600)

                # Read output
                stats_output = ""
                transferred = 0
                for line in iter(stdout.readline, ''):
                    if not line:
                        break
                    stats_output += line
                    if 'to-chk=' in line or 'to-check=' in line:
                        transferred += 1
                        if transferred % 100 == 0:
                            self._send_progress(min(20 + transferred * 0.5, 90), f"Restored {transferred} files")

                exit_status = stdout.channel.recv_exit_status()
                target_ssh.close()

                if exit_status != 0:
                    raise Exception(f"rsync failed: {stderr.read().decode()}")

            else:
                # Restore locally
                logger.info(f"Restoring locally to {target_path}")

                # Create local target directory
                Path(target_path).mkdir(parents=True, exist_ok=True)

                # Set permissions so rsync can write
                try:
                    os.chmod(target_path, 0o777)
                except Exception as e:
                    logger.warning(f"Could not set permissions on {target_path}: {e}")

                self._send_progress(20, "Starting rsync for restore")

                # --no-owner --no-group --no-perms --no-times: don't transfer metadata (prevents Read-only errors)
                # -rlv: recursive, symlinks, verbose
                # --chmod=ugo=rwX: set permissions to read/write/execute for all
                # SSHPASS env var instead of -p parameter (better for permissions)
                rsync_cmd = (
                    f"rsync -rlv --no-owner --no-group --no-perms --no-times --chmod=ugo=rwX --progress --stats "
                    f"-e 'sshpass -e ssh -p {self.config.backup_server.port} -o StrictHostKeyChecking=no' "
                    f"'{backup_host}:{remote_source}' "
                    f"'{target_path}/'"
                )

                # Set SSHPASS environment variable
                env = os.environ.copy()
                env['SSHPASS'] = self.config.backup_server.password

                logger.info(f"Starting rsync command: {rsync_cmd}")

                process = subprocess.Popen(
                    rsync_cmd,
                    shell=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                    env=env
                )

                stats_output = ""
                transferred = 0
                for line in iter(process.stdout.readline, ''):
                    if not line:
                        break
                    stats_output += line
                    if 'to-chk=' in line or 'to-check=' in line:
                        transferred += 1
                        if transferred % 100 == 0:
                            self._send_progress(min(20 + transferred * 0.5, 90), f"Restored {transferred} files")

                process.wait()

                if process.returncode != 0:
                    raise Exception(f"rsync failed: {process.stderr.read()}")

            # Parse statistics from rsync output for exact file count
            files_transferred = 0
            total_size = 0

            logger.debug(f"Parsing rsync statistics from restore")
            for line in stats_output.split('\n'):
                # "Number of regular files transferred: 123"
                if 'Number of regular files transferred:' in line or 'Number of files transferred:' in line:
                    try:
                        files_transferred = int(line.split(':')[1].strip().split()[0])
                        logger.debug(f"Found files_transferred: {files_transferred}")
                    except Exception as e:
                        logger.warning(f"Error parsing files_transferred: {e}")
                # "Total transferred file size: 1,234 bytes"
                elif 'Total transferred file size:' in line:
                    try:
                        size_str = line.split(':')[1].strip().split()[0]
                        total_size = int(size_str.replace(',', '').replace('.', ''))
                        logger.debug(f"Found total_size: {total_size}")
                    except Exception as e:
                        logger.warning(f"Error parsing total_size: {e}")

            # If parsing failed, use counter from real-time
            if files_transferred == 0 and transferred > 0:
                files_transferred = transferred

            self._send_progress(100, "Restore completed")
            logger.info(f"Restore of {file_backup.name} completed: {target_path}, {files_transferred} files")

            return BackupResult(
                success=True,
                backup_type="files",
                name=file_backup.name,
                timestamp=datetime.now(),
                message=f"Successfully restored to {target_path} ({files_transferred} files)",
                bytes_transferred=total_size if total_size > 0 else None
            )

        except Exception as e:
            logger.error(f"Error restoring files {file_backup.name}: {str(e)}")
            return BackupResult(
                success=False,
                backup_type="files",
                name=file_backup.name,
                timestamp=datetime.now(),
                message=f"Error: {str(e)}"
            )

    def list_database_backups(self, database_name: str) -> dict:
        """List available database backups"""
        try:
            ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            remote_dir = f"{self.config.backup_server.backup_dir}/database/{database_name}"

            # List SQL files
            stdin, stdout, stderr = ssh.exec_command(f"ls -1t {remote_dir}/*.sql* 2>/dev/null")
            files = stdout.read().decode().strip().split('\n')
            ssh.close()

            backups = [f.split('/')[-1] for f in files if f]

            return {
                'success': True,
                'backups': backups,
                'message': f'Found {len(backups)} database backups'
            }

        except Exception as e:
            logger.error(f"Error listing database backups: {str(e)}")
            return {'success': False, 'message': f'Error: {str(e)}'}

    def list_gitea_backups(self, gitea_name: str) -> dict:
        """Returns list of available Gitea backups"""
        try:
            ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            remote_dir = f"{self.config.backup_server.backup_dir}/gitea/{gitea_name}"

            # List ZIP files
            stdin, stdout, stderr = ssh.exec_command(f"ls -1t {remote_dir}/gitea-dump-*.zip 2>/dev/null")
            files = stdout.read().decode().strip().split('\n')
            ssh.close()

            backups = [f.split('/')[-1] for f in files if f]

            return {
                'success': True,
                'backups': backups,
                'message': f'Found {len(backups)} Gitea backups'
            }

        except Exception as e:
            logger.error(f"Error listing Gitea backups: {str(e)}")
            return {'success': False, 'message': f'Error: {str(e)}'}

    def restore_gitea(self, gitea, backup_file: str, restore_path: str = None) -> BackupResult:
        """
        Restores Gitea from backup

        Args:
            gitea: Gitea configuration
            backup_file: Backup file name
            restore_path: Target path for extraction (if None, uses gitea.backup_temp_dir)

        WARNING: This will overwrite existing Gitea instance!
        """
        # Use restore_path if provided, otherwise original backup_temp_dir
        target_path = restore_path or gitea.backup_temp_dir
        logger.info(f"Starting Gitea restore: {gitea.name} from {backup_file} to {target_path}")
        self._send_progress(5, f"Preparing Gitea restore {gitea.name} to {target_path}")

        try:
            # Download ZIP from backup server
            self._send_progress(10, "Downloading Gitea backup from backup server")

            backup_ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            remote_path = f"{self.config.backup_server.backup_dir}/gitea/{gitea.name}/{backup_file}"
            sftp_backup = backup_ssh.open_sftp()

            local_zip = Path("backups/temp") / backup_file
            local_zip.parent.mkdir(parents=True, exist_ok=True)

            sftp_backup.get(remote_path, str(local_zip))
            sftp_backup.close()
            backup_ssh.close()

            logger.info(f"Gitea backup downloaded: {local_zip}")

            # Upload to Gitea server (SSH key)
            self._send_progress(30, "Copying backup to Gitea server")

            gitea_ssh = self._create_ssh_client(
                gitea.ssh_host,
                gitea.ssh_port,
                gitea.ssh_username,
                gitea.ssh_password,
                gitea.ssh_key_path
            )

            # Create temporary directory
            stdin, stdout, stderr = gitea_ssh.exec_command(f"mkdir -p {target_path}")
            stdout.channel.recv_exit_status()

            sftp_gitea = gitea_ssh.open_sftp()
            remote_zip_path = f"{target_path}/{backup_file}"
            sftp_gitea.put(str(local_zip), remote_zip_path)
            sftp_gitea.close()

            logger.info(f"Backup uploaded to Gitea server: {remote_zip_path}")

            # Extraction and instructions
            self._send_progress(50, "Backup ready - extracting ZIP")

            # Extract ZIP
            unzip_cmd = f"cd {target_path} && unzip -o {backup_file}"
            stdin, stdout, stderr = gitea_ssh.exec_command(unzip_cmd)
            exit_status = stdout.channel.recv_exit_status()

            if exit_status != 0:
                raise Exception(f"ZIP extraction failed: {stderr.read().decode()}")

            # Manual restore - Gitea doesn't have automatic restore command
            self._send_progress(70, "WARNING: Complete the restore manually!")

            restore_instructions = f"""
GITEA RESTORE - Manual steps:

1. Stop Gitea:
   sudo systemctl stop gitea

2. Restore files (on {gitea.ssh_host}):
   cd {target_path}
   sudo -u {gitea.gitea_user} unzip -o gitea-repo.zip -d /
   sudo cp app.ini {gitea.config_path}
   sudo cp -r data/* /var/lib/gitea/data/ (or your data path)

3. Restore database:
   psql -U gitea gitea < {target_path}/gitea-db.sql

4. Set permissions:
   sudo chown -R {gitea.gitea_user}:{gitea.gitea_user} /var/lib/gitea

5. Start Gitea:
   sudo systemctl start gitea

ZIP extracted in: {target_path}
"""

            logger.warning(restore_instructions)

            # Remove local ZIP
            local_zip.unlink()
            gitea_ssh.close()

            self._send_progress(100, "Backup ready - complete manually!")

            return BackupResult(
                success=True,
                backup_type="gitea",
                name=gitea.name,
                timestamp=datetime.now(),
                message=f"Backup extracted on {gitea.ssh_host}:{target_path}. Complete the restore manually!",
                log=restore_instructions
            )

        except Exception as e:
            logger.error(f"Error restoring Gitea: {str(e)}")
            return BackupResult(
                success=False,
                backup_type="gitea",
                name=gitea.name,
                timestamp=datetime.now(),
                message=f"Error: {str(e)}"
            )

    def verify_gitea_paths(self, gitea) -> dict:
        """
        Verifies existence and accessibility of Gitea paths on server

        SIMPLE SOLUTION:
        - Uses SSH password (NO configuration on server!)
        - Uses sudo with password (NO sudoers changes!)
        - Works everywhere without special setup

        Returns:
            dict: {
                "success": bool,
                "paths": {
                    "gitea_binary": {"exists": bool, "path": str, "message": str},
                    "config_file": {"exists": bool, "path": str, "message": str},
                    "backup_dir": {"exists": bool, "path": str, "message": str}
                },
                "message": str
            }
        """
        ssh = None
        try:
            # SSH connection to Gitea server
            logger.info(f"Creating SSH connection to {gitea.ssh_host}")
            ssh = self._create_ssh_client(
                gitea.ssh_host,
                gitea.ssh_port,
                gitea.ssh_username,
                gitea.ssh_password,
                gitea.ssh_key_path
            )
            logger.info(f"SSH connection successful")

            results = {
                "success": True,
                "paths": {},
                "message": "All paths are OK"
            }

            # 1. Check Gitea binary + test sudo -u git gitea
            logger.info(f"Checking Gitea binary: {gitea.gitea_path}")
            try:
                # Test existence
                stdin, stdout, stderr = ssh.exec_command(f"test -x {gitea.gitea_path} && echo 'EXISTS' || echo 'MISSING'", timeout=10)
                stdout.channel.recv_exit_status()
                test_result = stdout.read().decode().strip()

                if test_result == 'MISSING':
                    results["paths"]["gitea_binary"] = {
                        "exists": False,
                        "path": gitea.gitea_path,
                        "message": f"Gitea binary does not exist or is not executable"
                    }
                    results["success"] = False
                else:
                    # Test sudo -u git gitea dump --help (with sudo password)
                    stdin, stdout, stderr = ssh.exec_command(
                        f"echo '{gitea.sudo_password}' | sudo -S -u {gitea.gitea_user} {gitea.gitea_path} dump --help 2>&1 | head -3",
                        timeout=10
                    )
                    stdout.channel.recv_exit_status()
                    dump_output = stdout.read().decode().strip()

                    if ("dump" in dump_output.lower() and "gitea" in dump_output.lower()) or "name:" in dump_output.lower():
                        results["paths"]["gitea_binary"] = {
                            "exists": True,
                            "path": gitea.gitea_path,
                            "message": f"Gitea dump command works"
                        }
                        logger.info(f"Gitea binary OK: dump command works")
                    else:
                        results["paths"]["gitea_binary"] = {
                            "exists": True,
                            "path": gitea.gitea_path,
                            "message": f"Gitea exists, but dump command test failed: {dump_output[:80]}"
                        }
                        results["success"] = False

            except Exception as e:
                logger.error(f"Error checking binary: {e}")
                results["paths"]["gitea_binary"] = {
                    "exists": False,
                    "path": gitea.gitea_path,
                    "message": f"ERROR: {str(e)[:100]}"
                }
                results["success"] = False

            # 2. Check configuration file
            logger.info(f"Checking config file: {gitea.config_path}")
            try:
                stdin, stdout, stderr = ssh.exec_command(f"test -r {gitea.config_path} && wc -c < {gitea.config_path} || echo 'MISSING'", timeout=10)
                stdout.channel.recv_exit_status()
                size_output = stdout.read().decode().strip()

                if size_output == 'MISSING' or not size_output.isdigit():
                    results["paths"]["config_file"] = {
                        "exists": False,
                        "path": gitea.config_path,
                        "message": f"Config file does not exist or is not readable"
                    }
                    results["success"] = False
                else:
                    results["paths"]["config_file"] = {
                        "exists": True,
                        "path": gitea.config_path,
                        "message": f"{size_output} bytes"
                    }
                    logger.info(f"Config OK: {size_output} bytes")

            except Exception as e:
                logger.error(f"Error checking config: {e}")
                results["paths"]["config_file"] = {
                    "exists": False,
                    "path": gitea.config_path,
                    "message": f"ERROR: {str(e)[:100]}"
                }
                results["success"] = False

            # 3. Check backup directory
            logger.info(f"Checking backup directory: {gitea.backup_temp_dir}")
            try:
                # Test existence
                stdin, stdout, stderr = ssh.exec_command(f"test -d {gitea.backup_temp_dir} && echo 'EXISTS' || echo 'MISSING'", timeout=10)
                stdout.channel.recv_exit_status()
                dir_test = stdout.read().decode().strip()

                if dir_test == 'MISSING':
                    # Directory doesn't exist - recommend creating manually
                    results["paths"]["backup_dir"] = {
                        "exists": False,
                        "path": gitea.backup_temp_dir,
                        "message": f"Directory does not exist! Create it manually: sudo mkdir -p {gitea.backup_temp_dir} && sudo chown {gitea.gitea_user}:{gitea.gitea_user} {gitea.backup_temp_dir} && sudo chmod 775 {gitea.backup_temp_dir}"
                    }
                    results["success"] = False
                else:
                    # Directory exists, test write (via SSH user in git group)
                    test_file = f"{gitea.backup_temp_dir}/.write_test_{int(time.time())}"
                    stdin, stdout, stderr = ssh.exec_command(
                        f"touch {test_file} && rm {test_file} 2>&1",
                        timeout=10
                    )
                    test_status = stdout.channel.recv_exit_status()

                    if test_status == 0:
                        results["paths"]["backup_dir"] = {
                            "exists": True,
                            "path": gitea.backup_temp_dir,
                            "message": f"Directory exists and group {gitea.gitea_user} can write"
                        }
                        logger.info(f"Backup dir OK")
                    else:
                        test_output = stdout.read().decode().strip()
                        results["paths"]["backup_dir"] = {
                            "exists": True,
                            "path": gitea.backup_temp_dir,
                            "message": f"Directory exists, but write failed: {test_output[:60]}"
                        }
                        results["success"] = False

            except Exception as e:
                logger.error(f"Error checking backup dir: {e}")
                results["paths"]["backup_dir"] = {
                    "exists": False,
                    "path": gitea.backup_temp_dir,
                    "message": f"ERROR: {str(e)[:100]}"
                }
                results["success"] = False

            if ssh:
                ssh.close()

            # Final message - detailed overview of problems
            if not results["success"]:
                problems = []
                for key, info in results["paths"].items():
                    if not info["exists"]:
                        problems.append(f"{key}: DOES NOT EXIST")
                    elif "message" in info and ("failed" in info["message"].lower() or "error" in info["message"].lower()):
                        problems.append(f"{key}: {info['message'][:80]}")

                if problems:
                    results["message"] = " | ".join(problems)
                else:
                    results["message"] = "Some checks failed"

            logger.info(f"Path verification completed: success={results['success']}, message={results['message']}")
            return results

        except Exception as e:
            error_msg = f"Critical error verifying Gitea paths: {str(e)}"
            logger.error(error_msg)
            if ssh:
                try:
                    ssh.close()
                except:
                    pass
            return {
                "success": False,
                "paths": {
                    "gitea_binary": {"exists": False, "path": gitea.gitea_path, "message": f"Check failed: {str(e)[:50]}"},
                    "config_file": {"exists": False, "path": gitea.config_path, "message": "Check was not performed"},
                    "backup_dir": {"exists": False, "path": gitea.backup_temp_dir, "message": "Check was not performed"}
                },
                "message": error_msg
            }

    def restore_database(self, database, backup_file: str, target_database: str = None) -> BackupResult:
        """
        Restores database from backup

        Args:
            database: Database configuration
            backup_file: Backup file name (e.g. "dbname_20260117_143000.sql.gz")
            target_database: Target database (if None, uses original database)
        """
        # Use target_database if provided, otherwise original database
        db_name = target_database or database.database_name
        logger.info(f"Starting database restore: {database.name} from {backup_file} to {db_name}")
        self._send_progress(5, f"Preparing database restore {database.name} to {db_name}")

        try:
            # Download backup from backup server
            backup_ssh = self._create_ssh_client(
                self.config.backup_server.host,
                self.config.backup_server.port,
                self.config.backup_server.username,
                self.config.backup_server.password
            )

            self._send_progress(10, "Downloading backup from backup server")

            sftp = backup_ssh.open_sftp()
            remote_path = f"{self.config.backup_server.backup_dir}/database/{database.name}/{backup_file}"

            local_backup_dir = Path("backups/restore")
            local_backup_dir.mkdir(parents=True, exist_ok=True)
            local_file = local_backup_dir / backup_file

            sftp.get(remote_path, str(local_file))
            self._send_progress(30, f"Backup downloaded ({local_file.stat().st_size} bytes)")

            sftp.close()
            backup_ssh.close()

            # Restore database
            is_local = database.ssh_host is None or database.ssh_host in ["localhost", "127.0.0.1"]
            is_compressed = backup_file.endswith('.gz')

            if is_local:
                # Local database
                logger.info(f"Restoring local database {db_name}")

                self._send_progress(40, "Restoring database")

                if is_compressed:
                    restore_cmd = (
                        f"gunzip < {local_file} | "
                        f"PGPASSWORD='{database.password}' "
                        f"psql -h {database.host} "
                        f"-p {database.port} "
                        f"-U {database.username} "
                        f"-d {db_name}"
                    )
                else:
                    restore_cmd = (
                        f"PGPASSWORD='{database.password}' "
                        f"psql -h {database.host} "
                        f"-p {database.port} "
                        f"-U {database.username} "
                        f"-d {db_name} "
                        f"< {local_file}"
                    )

                result = subprocess.run(
                    restore_cmd,
                    shell=True,
                    capture_output=True,
                    text=True
                )

                if result.returncode != 0:
                    raise Exception(f"psql restore failed: {result.stderr}")

            else:
                # Remote database - upload file and restore there
                logger.info(f"Restoring remote database on {database.ssh_host}")

                db_ssh = self._create_ssh_client(
                    database.ssh_host,
                    database.ssh_port,
                    database.ssh_username,
                    database.ssh_password
                )

                self._send_progress(40, "Copying backup to DB server")

                # Upload file to DB server
                sftp_db = db_ssh.open_sftp()
                remote_temp = f"/tmp/{backup_file}"
                sftp_db.put(str(local_file), remote_temp)
                sftp_db.close()

                self._send_progress(60, "Restoring database")

                # Restore database
                if is_compressed:
                    restore_cmd = (
                        f"gunzip < {remote_temp} | "
                        f"PGPASSWORD='{database.password}' "
                        f"psql -h {database.host} "
                        f"-p {database.port} "
                        f"-U {database.username} "
                        f"-d {db_name}"
                    )
                else:
                    restore_cmd = (
                        f"PGPASSWORD='{database.password}' "
                        f"psql -h {database.host} "
                        f"-p {database.port} "
                        f"-U {database.username} "
                        f"-d {db_name} "
                        f"< {remote_temp}"
                    )

                stdin, stdout, stderr = db_ssh.exec_command(restore_cmd)
                exit_status = stdout.channel.recv_exit_status()

                # Remove temp file
                db_ssh.exec_command(f"rm {remote_temp}")
                db_ssh.close()

                if exit_status != 0:
                    raise Exception(f"psql restore failed: {stderr.read().decode()}")

            # Remove local file (move to finally block)
            # local_file.unlink() - moved below

            self._send_progress(100, "Database restore completed")
            logger.info(f"Database restore {database.name} completed")

            return BackupResult(
                success=True,
                backup_type="database",
                name=database.name,
                timestamp=datetime.now(),
                message=f"Successfully restored from {backup_file}"
            )

        except Exception as e:
            logger.error(f"Error restoring database {database.name}: {str(e)}")
            return BackupResult(
                success=False,
                backup_type="database",
                name=database.name,
                timestamp=datetime.now(),
                message=f"Error: {str(e)}"
            )
        finally:
            # Always remove local file (even on error)
            try:
                if 'local_file' in locals() and local_file.exists():
                    local_file.unlink()
                    logger.debug(f"Temporary restore file deleted: {local_file}")
            except Exception as cleanup_error:
                logger.warning(f"Failed to delete temporary restore file {local_file}: {cleanup_error}")
