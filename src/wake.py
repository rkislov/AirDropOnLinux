"""One fixed request to a paired Android receiver. Run as a bounded child process."""
import socket
import sys

SERVICE = "aba2eb4f-2bc6-4f69-8e04-7d667738bdf1"
REQUEST = b"PL1:HOTSPOT\n"
BT_SECURITY = 4
BT_SECURITY_MEDIUM = 2


def service_port(address):
    import bluetooth
    services = bluetooth.find_service(address=address, uuid=SERVICE)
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
        print(request(sys.argv[1]))
    except (RuntimeError, OSError, ImportError) as error:
        sys.exit(str(error))
