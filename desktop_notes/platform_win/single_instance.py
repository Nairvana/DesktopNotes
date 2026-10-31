"""Single-instance guard using a named local socket."""

from __future__ import annotations

import getpass
import hashlib
import logging
import os

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

logger = logging.getLogger("desktop_notes.single_instance")


def instance_name() -> str:
    override = os.environ.get("DESKTOP_NOTES_INSTANCE")
    if override:
        return override
    try:
        user = getpass.getuser()
    except Exception:
        user = "default"
    digest = hashlib.sha1(user.encode("utf-8", errors="replace")).hexdigest()[:10]
    return f"DesktopNotes-{digest}"


class SingleInstanceGuard(QObject):
    message_received = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._name = instance_name()
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._accept_connection)

    def acquire(self, initial_message: str = "notebook") -> bool:
        if self._send(initial_message):
            return False
        QLocalServer.removeServer(self._name)
        if self._server.listen(self._name):
            return True
        if self._send(initial_message):
            return False
        logger.warning("Could not start single-instance server: %s", self._server.errorString())
        return True

    def _send(self, message: str) -> bool:
        socket = QLocalSocket()
        socket.connectToServer(self._name)
        if not socket.waitForConnected(250):
            return False
        socket.write(message.encode("utf-8"))
        socket.flush()
        socket.waitForBytesWritten(250)
        socket.disconnectFromServer()
        return True

    def _accept_connection(self) -> None:
        while self._server.hasPendingConnections():
            socket = self._server.nextPendingConnection()
            if socket is None:
                continue
            socket.readyRead.connect(lambda s=socket: self._read_socket(s))
            socket.disconnected.connect(socket.deleteLater)
            if socket.bytesAvailable():
                self._read_socket(socket)

    def _read_socket(self, socket: QLocalSocket) -> None:
        data = bytes(socket.readAll()).decode("utf-8", errors="replace").strip()
        if data:
            logger.info("Received instance command: %s", data)
            self.message_received.emit(data)

    def shutdown(self) -> None:
        self._server.close()
        QLocalServer.removeServer(self._name)
