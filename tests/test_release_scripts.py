from pathlib import Path


def test_linux_shell_entrypoints_have_no_crlf_or_bom():
    root = Path(__file__).resolve().parents[1]
    for name in ["bt.sh", "bt-backup.sh", "backup.sh"]:
        script = (root / name).read_bytes()
        assert script.startswith(b"#!/bin/sh\n"), name
        assert b"\r" not in script, name
