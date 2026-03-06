import subprocess
import os
import logging
import paramiko
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class FileManager:
    """File management - getting information about directories and files"""

    @staticmethod
    def get_directory_info(path: str, ssh_host: Optional[str] = None, ssh_port: int = 22,
                          ssh_username: Optional[str] = None, ssh_password: Optional[str] = None) -> Dict:
        """
        Gets information about a directory - file count, size, etc.
        Supports local and remote directories (via SSH).

        Args:
            path: Directory path
            ssh_host: SSH host (None = local directory)
            ssh_port: SSH port
            ssh_username: SSH username
            ssh_password: SSH password

        Returns:
            dict: Directory information
        """
        try:
            is_remote = ssh_host is not None

            if is_remote:
                logger.info(f"Getting information about remote directory: {ssh_host}:{path}")
                return FileManager._get_remote_directory_info(path, ssh_host, ssh_port, ssh_username, ssh_password)
            else:
                logger.info(f"Getting information about local directory: {path}")
                return FileManager._get_local_directory_info(path)

        except Exception as e:
            logger.error(f"Error getting directory information for {path}: {str(e)}")
            return {
                'success': False,
                'message': f'Error: {str(e)}'
            }

    @staticmethod
    def _get_local_directory_info(path: str) -> Dict:
        """Gets information about local directory"""
        try:
            dir_path = Path(path)

            # Check if path exists
            if not dir_path.exists():
                return {
                    'success': False,
                    'message': f'Path does not exist: {path}',
                    'exists': False
                }

            if not dir_path.is_dir():
                return {
                    'success': False,
                    'message': f'Path is not a directory: {path}',
                    'exists': True,
                    'is_directory': False
                }

            # File count (excluding directories)
            try:
                find_files_cmd = f"find '{path}' -type f | wc -l"
                result = subprocess.run(
                    find_files_cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                file_count = int(result.stdout.strip()) if result.returncode == 0 else 0
            except Exception as e:
                logger.warning(f"Error counting files: {str(e)}")
                file_count = 0

            # Directory count
            try:
                find_dirs_cmd = f"find '{path}' -type d | wc -l"
                result = subprocess.run(
                    find_dirs_cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                # Subtract 1 because find also counts the directory itself
                dir_count = max(0, int(result.stdout.strip()) - 1) if result.returncode == 0 else 0
            except Exception as e:
                logger.warning(f"Error counting directories: {str(e)}")
                dir_count = 0

            # Total size in bytes
            try:
                du_cmd = f"du -sb '{path}'"
                result = subprocess.run(
                    du_cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                if result.returncode == 0:
                    size_bytes = int(result.stdout.split()[0])
                else:
                    size_bytes = 0
            except Exception as e:
                logger.warning(f"Error getting size: {str(e)}")
                size_bytes = 0

            # Convert size to readable format
            size_human = FileManager._format_size(size_bytes)

            # Newest file
            try:
                newest_cmd = f"find '{path}' -type f -printf '%T@ %p\\n' 2>/dev/null | sort -n | tail -1"
                result = subprocess.run(
                    newest_cmd,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                if result.returncode == 0 and result.stdout.strip():
                    parts = result.stdout.strip().split(' ', 1)
                    if len(parts) == 2:
                        newest_file = parts[1]
                    else:
                        newest_file = None
                else:
                    newest_file = None
            except Exception as e:
                logger.warning(f"Error finding newest file: {str(e)}")
                newest_file = None

            logger.info(f"Information about {path}: {file_count} files, {size_human}")

            return {
                'success': True,
                'exists': True,
                'is_directory': True,
                'path': str(path),
                'file_count': file_count,
                'directory_count': dir_count,
                'total_count': file_count + dir_count,
                'size_bytes': size_bytes,
                'size_human': size_human,
                'newest_file': newest_file,
                'message': f'Directory contains {file_count} files in {dir_count} directories, total size: {size_human}'
            }

        except Exception as e:
            logger.error(f"Error getting local directory information for {path}: {str(e)}")
            return {
                'success': False,
                'message': f'Error: {str(e)}'
            }

    @staticmethod
    def _get_remote_directory_info(path: str, ssh_host: str, ssh_port: int,
                                   ssh_username: str, ssh_password: str) -> Dict:
        """Gets information about remote directory via SSH"""
        ssh = None
        try:
            # Connect via SSH
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect(ssh_host, port=ssh_port, username=ssh_username, password=ssh_password, timeout=10)

            # Check if path exists
            stdin, stdout, stderr = ssh.exec_command(f"test -e '{path}' && echo 'exists' || echo 'not_exists'")
            exists_check = stdout.read().decode().strip()

            if exists_check != 'exists':
                return {
                    'success': False,
                    'message': f'Remote path does not exist: {path}',
                    'exists': False
                }

            # Check if it is a directory
            stdin, stdout, stderr = ssh.exec_command(f"test -d '{path}' && echo 'directory' || echo 'not_directory'")
            is_dir_check = stdout.read().decode().strip()

            if is_dir_check != 'directory':
                return {
                    'success': False,
                    'message': f'Remote path is not a directory: {path}',
                    'exists': True,
                    'is_directory': False
                }

            # File count
            stdin, stdout, stderr = ssh.exec_command(f"find '{path}' -type f 2>/dev/null | wc -l")
            file_count = int(stdout.read().decode().strip() or 0)

            # Directory count
            stdin, stdout, stderr = ssh.exec_command(f"find '{path}' -type d 2>/dev/null | wc -l")
            dir_count = max(0, int(stdout.read().decode().strip() or 0) - 1)

            # Total size
            stdin, stdout, stderr = ssh.exec_command(f"du -sb '{path}' 2>/dev/null")
            du_output = stdout.read().decode().strip()
            if du_output:
                size_bytes = int(du_output.split()[0])
            else:
                size_bytes = 0

            size_human = FileManager._format_size(size_bytes)

            # Newest file
            stdin, stdout, stderr = ssh.exec_command(
                f"find '{path}' -type f -printf '%T@ %p\\n' 2>/dev/null | sort -n | tail -1"
            )
            newest_output = stdout.read().decode().strip()
            if newest_output:
                parts = newest_output.split(' ', 1)
                newest_file = parts[1] if len(parts) == 2 else None
            else:
                newest_file = None

            ssh.close()

            logger.info(f"Information about {ssh_host}:{path}: {file_count} files, {size_human}")

            return {
                'success': True,
                'exists': True,
                'is_directory': True,
                'path': f'{ssh_host}:{path}',
                'file_count': file_count,
                'directory_count': dir_count,
                'total_count': file_count + dir_count,
                'size_bytes': size_bytes,
                'size_human': size_human,
                'newest_file': newest_file,
                'message': f'Remote directory contains {file_count} files in {dir_count} directories, total size: {size_human}'
            }

        except Exception as e:
            if ssh:
                ssh.close()
            logger.error(f"Error getting remote directory information for {ssh_host}:{path}: {str(e)}")
            return {
                'success': False,
                'message': f'Error: {str(e)}'
            }

    @staticmethod
    def _format_size(bytes_size: int) -> str:
        """
        Returns size in bytes

        Args:
            bytes_size: Size in bytes

        Returns:
            str: Size in bytes (e.g. "1048576 bytes")
        """
        return f"{bytes_size} bytes"
