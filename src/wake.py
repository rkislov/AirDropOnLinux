"""Bounded Bluetooth requests to a paired Android receiver."""
import socket
import sys

SERVICE = "aba2eb4f-2bc6-4f69-8e04-7d667738bdf1"
REQUEST = b"PL1:HOTSPOT\n"
BT_SECURITY = 4
BT_SECURITY_MEDIUM = 2


def service_port(address, uuid=SERVICE):
    try:
        import bluetooth
    except ImportError:
        from pathlib import Path
        import subprocess
        try:
            result = subprocess.run([sys.executable, '-I', str(Path(__file__).with_name('sdp.py')),
                                     address, uuid], capture_output=True, timeout=9)
            port = int(result.stdout.strip())
            if result.returncode == 0 and 1 <= port <= 30:
                return port
        except (ValueError, subprocess.TimeoutExpired):
            pass
        raise RuntimeError("Служба Phone Link недоступна на телефоне.") from None
    services = bluetooth.find_service(address=address, uuid=uuid)
    ports = {s["port"] for s in services if s.get("protocol") == "RFCOMM"
             and s.get("host", "").upper() == address and s.get("port") in range(1, 31)}
    if len(ports) != 1:
        raise RuntimeError("Откройте «Phone Link Модем» на Android и включите приём команд.")
    return ports.pop()


def secure_socket():
    link = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM)
    try:
        configure(link)
        return link
    except OSError:
        link.close()
        raise


def configure(link):
    link.settimeout(12)
    link.setsockopt(getattr(socket, "SOL_BLUETOOTH", 274), BT_SECURITY,
                    bytes([BT_SECURITY_MEDIUM, 0]))


def request(address):
    port = service_port(address)
    with socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM) as link:
        configure(link)
        link.connect((address, port))
        link.sendall(REQUEST)
        reply = link.recv(1)
    if reply == b"S":
        return "started"
    if reply == b"M":
        return "manual"
    if reply == b"N":
        return "routine"
    if reply == b"B":
        raise RuntimeError("Запустите Shizuku на телефоне и разрешите доступ Phone Link.")
    if reply == b"F":
        raise RuntimeError("Android не подтвердил запуск. Проверьте ограничения раздачи и Shizuku.")
    if reply == b"D":
        raise RuntimeError("Android отклонил запрос. Проверьте выбранный ПК и разрешения.")
    raise RuntimeError("Приёмник Android не подтвердил команду.")


if __name__ == "__main__":
    try:
        if sys.argv[1] == '--port':
            print(service_port(sys.argv[2]))
        elif sys.argv[1] == '--status':
            address = sys.argv[2]
            port = service_port(address)
            with secure_socket() as link:
                link.connect((address, port))
                link.sendall(b'INET0\n')
                sample = link.makefile('rb').read(2)
                if len(sample) == 2:
                    sys.stdout.buffer.write(sample)
        else:
            print(request(sys.argv[1]))
    except (RuntimeError, OSError, ImportError) as error:
        sys.exit(str(error))
