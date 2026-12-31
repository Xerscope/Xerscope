"""A sign-in made after `xerscope app` started is not refused as one from before a restart.

Source of the expected value: ADR-0031 and OWASP ASVS 5.0.0 7.3.1, which ask that only the sign-ins
kept in a memory a restart emptied be refused. A reader who signs in after the server started never
had a session in an older memory, so ``refusal`` must return None for them.

Streamlit imports app/access/sign_in.py at the first run of a page, that is after the first reader signed
in; the start of the app is therefore the moment `xerscope app` launches the server, not the import.
"""

import json
import subprocess
import sys
import time

import pytest

from xerscope import cli

# Run in a fresh interpreter, as Streamlit does: app/access/sign_in.py is imported there for the first time.
FIRST_PAGE_RUN = """
import json, sys
from xerscope.app.access import sign_in
now = int(sys.argv[1])
reader = sign_in.Reader("ann@example.com", now, "Firefox", expires=now + 3600, connection="tab")
print(json.dumps(sign_in.refusal(reader, float(now), {"ann@example.com"}, sign_in.Registry())))
"""


@pytest.mark.oracle("standard")
def test_a_sign_in_after_the_server_started_is_not_refused_as_a_restart(monkeypatch):
    launched = {}

    def launch(command, env, cwd):
        launched["env"] = env
        return 0

    monkeypatch.setattr(cli.subprocess, "call", launch)
    assert cli.main(["app"]) == 0

    time.sleep(1.1)  # the reader signs in one second after the start: the token's iat is a whole second
    signed_in = int(time.time())
    time.sleep(1.1)  # and the first page runs one second after the sign-in

    result = subprocess.run(
        [sys.executable, "-c", FIRST_PAGE_RUN, str(signed_in)],
        env=launched["env"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(result.stdout) is None
