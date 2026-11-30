"""Punto de entrada de SwiftPlay con bloqueo de instancia única (QLocalServer)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QIcon, QPixmapCache
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from swiftplay.paths import (
    APP_NAME,
    APP_ROOT,
    ICON_ICO_PATH,
    IS_ISOLATED_PROFILE,
    LAUNCH_SCRIPT_PATH,
    PROFILE_NAME,
    RESTART_EXIT_CODE,
    UPDATER_BAT_PATH,
)
from swiftplay.ui.main_window import MainWindow
from swiftplay.windows_os import (
    allow_set_foreground_window,
    set_process_app_user_model_id,
)

IPC_SERVER_NAME = (
    f"SwiftPlaySingleInstanceIPC_{PROFILE_NAME}"
    if IS_ISOLATED_PROFILE
    else "SwiftPlaySingleInstanceIPC"
)


def _build_launch_command(extra_args: Sequence[str] = ()) -> list[str]:
    """Construye el comando base de lanzamiento sin consola preservando argumentos."""
    exe_path = Path(sys.executable)
    if sys.platform == "win32" and exe_path.name.lower() == "python.exe":
        cand = exe_path.with_name("pythonw.exe")
        if cand.exists():
            exe_path = cand
    if LAUNCH_SCRIPT_PATH.exists():
        return [str(exe_path), str(LAUNCH_SCRIPT_PATH), *extra_args]
    return [str(exe_path), "-m", "swiftplay.main", *extra_args]


def build_restart_command(argv: Sequence[str] | None = None) -> list[str]:
    """Construye el comando para relanzar SwiftPlay preservando perfil y modo sin consola."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    kept_args: list[str] = []
    skip_next = False
    for idx, arg in enumerate(raw_args):
        if skip_next:
            skip_next = False
            continue
        s = str(arg or "").strip()
        if s == "--quit":
            continue
        if s == "--profile" and idx + 1 < len(raw_args):
            kept_args.extend([s, str(raw_args[idx + 1])])
            skip_next = True
            continue
        if s.startswith("--profile="):
            kept_args.append(s)

    return _build_launch_command(kept_args)


def build_test_instance_command(
    profile_name: str = "test", initial_page: str = "watchparty"
) -> list[str]:
    """Construye el comando para abrir una instancia aislada de prueba (--profile)."""
    clean_prof = "".join(
        ch for ch in str(profile_name or "").strip() if ch.isalnum() or ch in ("-", "_")
    ).strip("_-")[:32] or "test"
    page = str(initial_page or "watchparty").strip().lower() or "watchparty"
    return _build_launch_command(["--profile", clean_prof, "--page", page])


def build_updater_restart_command(argv: Sequence[str] | None = None) -> tuple[list[str], int]:
    """Ejecuta Actualizar_Ruta.bat al reiniciar (o relanza directo en perfiles aislados)."""
    raw_args = list(sys.argv[1:] if argv is None else argv)
    has_profile_arg = any(
        str(a or "").strip() == "--profile" or str(a or "").strip().startswith("--profile=")
        for a in raw_args
    )
    if sys.platform == "win32" and not has_profile_arg and not IS_ISOLATED_PROFILE and UPDATER_BAT_PATH.is_file():
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
        return (["cmd.exe", "/c", str(UPDATER_BAT_PATH)], flags)

    flags = 0
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0x00000008) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200
        )
    return (build_restart_command(raw_args), flags)


def _parse_initial_page(argv: list[str]) -> int | None:
    raw = ""
    for i, arg in enumerate(argv):
        s = str(arg or "").strip()
        if s.startswith("--page="):
            raw = s.split("=", 1)[1].strip().lower()
            break
        if s == "--page" and i + 1 < len(argv):
            raw = str(argv[i + 1] or "").strip().lower()
            break
    if raw == "watchparty":
        return MainWindow.PAGE_WATCHPARTY
    return None


def _send_ipc_command(cmd: bytes = b"SHOW") -> bool:
    sock = QLocalSocket()
    sock.connectToServer(IPC_SERVER_NAME)
    if sock.waitForConnected(600):
        if cmd == b"SHOW":
            allow_set_foreground_window()
        sock.write(cmd)
        sock.flush()
        sock.waitForBytesWritten(300)
        sock.disconnectFromServer()
        return True
    return False


def main() -> int:
    if "--quit" in sys.argv[1:]:
        _app = QCoreApplication(sys.argv)
        _send_ipc_command(b"QUIT")
        return 0

    set_process_app_user_model_id()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(bool(IS_ISOLATED_PROFILE))
    QPixmapCache.setCacheLimit(4096)
    if ICON_ICO_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_ICO_PATH)))

    if _send_ipc_command(b"SHOW"):
        return 0

    QLocalServer.removeServer(IPC_SERVER_NAME)
    ipc_server = QLocalServer()
    ipc_server.listen(IPC_SERVER_NAME)

    win = MainWindow(initial_page=_parse_initial_page(sys.argv[1:]))
    app.commitDataRequest.connect(lambda _mgr: win.persist_session_state(force=True))
    app.aboutToQuit.connect(lambda: win.persist_session_state(force=True))

    def _on_new_connection() -> None:
        conn = ipc_server.nextPendingConnection()
        cmd = b"SHOW"
        if conn is not None:
            conn.waitForReadyRead(200)
            raw = bytes(conn.readAll()).strip()
            if raw:
                cmd = raw
            conn.close()
            conn.deleteLater()
        if cmd == b"QUIT":
            win.quit_app()
        else:
            win.restore_window()

    ipc_server.newConnection.connect(_on_new_connection)
    win.show()
    exit_code = app.exec()
    ipc_server.close()
    QLocalServer.removeServer(IPC_SERVER_NAME)

    if exit_code == RESTART_EXIT_CODE:
        cmd, flags = build_updater_restart_command(sys.argv[1:])
        try:
            subprocess.Popen(
                cmd,
                cwd=str(APP_ROOT),
                creationflags=flags,
                close_fds=True,
                env=os.environ.copy(),
            )
        except Exception:
            return 1
        return 0

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
