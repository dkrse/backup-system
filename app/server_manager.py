import subprocess
import logging
from wakeonlan import send_magic_packet

logger = logging.getLogger(__name__)


class ServerManager:
    """Backup server management - status detection and Wake-on-LAN"""

    @staticmethod
    def check_server_status(host: str, timeout: int = 2) -> dict:
        """
        Checks server status using nmap

        Args:
            host: Server IP address
            timeout: Timeout in seconds

        Returns:
            dict: {'online': bool, 'message': str}
        """
        try:
            logger.info(f"Checking server status {host}...")

            # Use nmap with -sn (ping scan) and -T4 (faster timing)
            cmd = ['nmap', '-sn', '-T4', host]

            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout + 3
            )

            # If nmap found host, output will contain "Host is up"
            if "Host is up" in result.stdout:
                logger.info(f"Server {host} is ONLINE")
                return {
                    'online': True,
                    'message': f'Server {host} is online and reachable'
                }
            else:
                logger.info(f"Server {host} is OFFLINE")
                return {
                    'online': False,
                    'message': f'Server {host} is offline or unreachable'
                }

        except subprocess.TimeoutExpired:
            logger.warning(f"Timeout while checking server {host}")
            return {
                'online': False,
                'message': f'Timeout - server {host} is not responding'
            }
        except FileNotFoundError:
            logger.error("nmap is not installed")
            return {
                'online': False,
                'message': 'Error: nmap is not installed on this system'
            }
        except Exception as e:
            logger.error(f"Error checking server status: {str(e)}")
            return {
                'online': False,
                'message': f'Error checking status: {str(e)}'
            }

    @staticmethod
    def wake_up_server(mac_address: str, host: str) -> dict:
        """
        Wakes up server using Wake-on-LAN

        Args:
            mac_address: Server MAC address
            host: IP address for broadcast (optional)

        Returns:
            dict: {'success': bool, 'message': str}
        """
        try:
            logger.info(f"Sending Wake-on-LAN packet to MAC {mac_address}...")

            # Send magic packet
            send_magic_packet(mac_address)

            logger.info(f"Wake-on-LAN packet successfully sent to {mac_address}")
            return {
                'success': True,
                'message': f'Wake-on-LAN packet sent to {mac_address}. Server should wake up shortly.'
            }

        except Exception as e:
            logger.error(f"Error sending Wake-on-LAN: {str(e)}")
            return {
                'success': False,
                'message': f'Error sending WOL packet: {str(e)}'
            }
