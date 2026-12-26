"""Own one Godot child until completion, parent pipe closure or deadline."""
import select
import subprocess
import sys
import time


def supervise(deadline, command):
    def cancelled(timeout):
        # Only the controller holds the write end. EOF also covers SIGKILL.
        return bool(select.select([sys.stdin], [], [], timeout)[0])

    if time.clock_gettime(time.CLOCK_MONOTONIC) >= deadline or cancelled(0):
        return 1
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=sys.stderr) as worker:
        try:
            print("started", flush=True)
            while worker.poll() is None:
                remaining = deadline - time.clock_gettime(time.CLOCK_MONOTONIC)
                if remaining <= 0 or cancelled(min(0.1, remaining)):
                    return 1
            return worker.returncode
        finally:
            if worker.poll() is None:
                worker.kill()


if __name__ == "__main__":
    sys.exit(supervise(float(sys.argv[1]), sys.argv[2:]))
