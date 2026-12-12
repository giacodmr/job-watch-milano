"""Run unittest with a network tripwire, including caught attempts."""
import socket
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch


def run(argv):
    attempted = []

    def reject(*args, **kwargs):
        attempted.append(True)
        raise OSError("network is disabled in offline tests")

    with (
        patch.object(socket.socket, "connect", reject),
        patch.object(socket.socket, "connect_ex", reject),
        patch.object(socket.socket, "sendto", reject),
        patch.object(socket, "getaddrinfo", reject),
    ):
        result = unittest.main(module=None, argv=argv, exit=False).result
    if attempted:
        print("ERROR: offline tests attempted network access", file=sys.stderr)
    return int(bool(attempted) or not result.wasSuccessful())


if __name__ == "__main__":
    sys.exit(run(sys.argv))
