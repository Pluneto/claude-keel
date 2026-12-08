import fcntl
import os
import pty
import select
import signal
import struct
import sys
import termios
import time


def drain(fd, out, wait):
    stop = time.time() + 1
    while time.time() < stop:
        ready, _, _ = select.select([fd], [], [], wait)
        if not ready:
            return False
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            return True
        if not chunk:
            return True
        out.write(chunk)
        out.flush()
    return False


limit = float(sys.argv[1])
output_path = sys.argv[2]
command = sys.argv[3:]
hangup_when = None
type_when = None
while command[:1] in (["--hangup-when"], ["--type-when"]):
    if command[0] == "--hangup-when":
        hangup_when = command[1]
    else:
        type_when = command[1]
    command = command[2:]
out = open(output_path, "wb")
pid, fd = pty.fork()
if pid == 0:
    os.execvp(command[0], command)
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
end = time.time() + limit
status = None
while status is None and time.time() < end:
    closed = False
    if fd is None:
        time.sleep(0.05)
    else:
        closed = drain(fd, out, 0.2)
        if type_when is not None and os.path.exists(type_when):
            with open(type_when, "rb") as keys:
                os.write(fd, keys.read())
            type_when = None
        if hangup_when is not None and os.path.exists(hangup_when):
            os.close(fd)
            fd = None
            closed = False
    if closed:
        os.close(fd)
        fd = None
    finished, code = os.waitpid(pid, os.WNOHANG)
    if finished:
        status = code
if status is None:
    os.kill(pid, signal.SIGKILL)
    status = os.waitpid(pid, 0)[1]
    out.write(b"\n[pty_run: killed after the time limit]\n")
if fd is not None:
    drain(fd, out, 0.1)
out.close()
sys.exit(os.WEXITSTATUS(status) if os.WIFEXITED(status) else 128 + os.WTERMSIG(status))
