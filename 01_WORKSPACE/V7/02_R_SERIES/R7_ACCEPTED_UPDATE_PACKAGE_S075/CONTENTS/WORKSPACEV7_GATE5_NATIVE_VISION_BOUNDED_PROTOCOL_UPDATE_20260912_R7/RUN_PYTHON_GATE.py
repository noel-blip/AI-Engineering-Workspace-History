from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    argv = sys.argv[1:]
    if "--" not in argv:
        print("RUN_PYTHON_GATE_ERROR: missing -- child-argument separator")
        return 125
    split = argv.index("--")
    meta = argv[:split]
    child_args = argv[split + 1:]
    if len(meta) != 4 or meta[0] != "--cwd" or meta[2] != "--log" or not child_args:
        print("RUN_PYTHON_GATE_ERROR: expected --cwd <dir> --log <file> -- <python args...>")
        return 125
    cwd = Path(meta[1]).resolve()
    log_path = Path(meta[3]).resolve()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not cwd.is_dir():
        print(f"RUN_PYTHON_GATE_ERROR: working directory does not exist: {cwd}")
        return 125

    command = [sys.executable, *child_args]
    try:
        with log_path.open("wb") as log:
            process = subprocess.Popen(
                command,
                cwd=str(cwd),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
            assert process.stdout is not None
            while True:
                chunk = process.stdout.read(8192)
                if not chunk:
                    break
                log.write(chunk)
                log.flush()
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
            return int(process.wait())
    except Exception as exc:
        message = f"RUN_PYTHON_GATE_ERROR: {type(exc).__name__}: {exc}\n".encode("utf-8", "replace")
        try:
            log_path.write_bytes(message)
        except Exception:
            pass
        sys.stdout.buffer.write(message)
        sys.stdout.buffer.flush()
        return 125


if __name__ == "__main__":
    raise SystemExit(main())
