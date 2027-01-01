"""``xerscope app``: start the web app.

The user asks for the app, with the folder of the weekly files, the baseline and their own standards if they
wish, and gets Streamlit on ``--host`` (this computer by default) and ``--port``. The settings reach the app as
environment variables. Read ``run_app``, then the environment, the command and the server.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import subprocess
import sys
import time
from pathlib import Path

from .common import flush_streams, whole_number

APP_PATH = Path(__file__).parent.parent / "app" / "streamlit_app.py"
REMOTE_APP_PATH = APP_PATH.with_name("remote_server.py")


def add_app_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the arguments of ``xerscope app``."""
    parser.add_argument("--data", help="folder of weekly .xer files listed at start (tick them in Files to read)")
    parser.add_argument("--baseline", help="baseline .xer, or a P6 XML export holding the baseline")
    parser.add_argument("--standards", help="folder of your own standard .toml files")
    parser.add_argument("--port", type=whole_number(1, 65535), default=8501)
    parser.add_argument(
        "--host",
        default="localhost",
        help="interface to listen on; default localhost. 0.0.0.0 exposes your schedules to the network; with another "
        "interface than this computer's own, the app starts without folder field nor upload (XERSCOPE_DATA_LOCKED)",
    )


def run_app(args: argparse.Namespace) -> int:
    """Run the app and return the exit code of its server."""
    env = _app_environment(args)
    command = _streamlit_command(env, args.host, args.port)
    # Streamlit reads .streamlit/config.toml from the working directory: run from the app
    # folder so the packaged theme and server settings apply wherever xerscope is started.
    return _serve(command, env=env, cwd=APP_PATH.parent)


def _app_environment(args: argparse.Namespace) -> dict[str, str]:
    """Return the environment the app starts in: this one, plus what the arguments say."""
    env = dict(os.environ)
    _add_given_paths(env, args)
    # The start of the app for the sign-in (app/access/sign_in.py), taken here because Streamlit imports
    # that module only at the first page run, after the first reader signed in.
    env["XERSCOPE_STARTED"] = str(int(time.time()))
    _name_this_computer(env, args.host)
    _lock_off_this_computer(env, args.host)
    return env


def _add_given_paths(env: dict[str, str], args: argparse.Namespace) -> None:
    """Set the variables of ``--data``, ``--baseline`` and ``--standards``, as absolute paths."""
    variables = (
        ("data", "XERSCOPE_DATA"),
        ("baseline", "XERSCOPE_BASELINE"),
        ("standards", "XERSCOPE_STANDARDS"),
    )
    for option, variable in variables:
        if getattr(args, option):
            env[variable] = str(Path(getattr(args, option)).expanduser().resolve())


def _name_this_computer(env: dict[str, str], host: str) -> None:
    """Tell Streamlit the names it answers to when it listens on this computer only.

    Without this list Streamlit accepts a WebSocket under any host name, so a web page whose name is made to
    resolve to 127.0.0.1 (DNS rebinding) could drive the app. Streamlit splits the variable on spaces.
    """
    names_of_this_computer = ("localhost", "127.0.0.1", "::1")
    if host in names_of_this_computer:
        env.setdefault("STREAMLIT_SERVER_ALLOWED_HOSTS", " ".join(names_of_this_computer))


def _lock_off_this_computer(env: dict[str, str], host: str) -> None:
    """Start the app locked when others can reach it, unless the variable is set.

    Locked: ``app.base.session.data_locked`` (docs/engineering-standards.md, ADP-15).
    """
    if env.get("XERSCOPE_DATA_LOCKED", "").strip() or _is_loopback(host):  # empty says nothing: locked
        return
    env["XERSCOPE_DATA_LOCKED"] = "true"
    print(
        f"xerscope: {host} may be reached from other computers: no folder field, no upload, no Debug page. "
        "Set XERSCOPE_DATA_LOCKED=false to keep them.",
        file=sys.stderr,
    )


def _is_loopback(host: str) -> bool:
    """Say whether only this computer can reach ``host``; a name other than localhost may be any interface."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _streamlit_command(env: dict[str, str], host: str, port: int) -> list[str]:
    """Return the command that starts Streamlit on the app."""
    # with a sign-in, the same app behind a check of every HTTP request (app/remote_server.py)
    script = REMOTE_APP_PATH if env.get("XERSCOPE_SIGN_IN", "").strip() else APP_PATH
    return [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(script),
        "--server.address",
        host,
        "--server.port",
        str(port),
        "--browser.gatherUsageStats",
        "false",
    ]


def _serve(command: list[str], env: dict[str, str], cwd: Path) -> int:
    """Run the server ``command`` and return its exit code.

    On POSIX it takes the place of this process, so a signal sent to ``xerscope app`` (kill, ``docker stop``,
    where it is process 1) reaches Streamlit, which stops. On Windows it runs as a child: exec returns at once there.
    """
    if os.name == "posix":
        flush_streams()
        os.chdir(cwd)
        os.execve(command[0], command, env)
    return subprocess.call(command, env=env, cwd=cwd)
