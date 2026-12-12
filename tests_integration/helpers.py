import os
import re
import subprocess
import sys
from contextlib import contextmanager
from operator import itemgetter

from pytest import fixture

from bt_dualboot import __version__


@fixture(scope="session")
def debug_shell(request):
    """Spawn debug /bin/bash in middle of pytest session.
    Useful to debug Docker context between setup and teardown states.
    """

    @contextmanager
    def runner(shell="/bin/bash", cmd_opts=[], *subprocess_args, **subprocess_kwrd):
        """Invokes shell using subprocess.run

        Usage:
            def test_foo(debug_shell):
                ...
                with debug_shell():   # /bin/bash by default
                  pass
                ...
                with debug_shell('/bin/sh', ['-c', 'echo foo'], capture_output=False):
                  pass
                ...
                with debug_shell():
                  print(some_context)       # yields between disabling capturing
                                            # and spaning shell

        Args:
            shell (str): [default: /bin/bash] path to shell
            cmd_opts (list): list of command line options in subprocess.run format
            subprocess_args (list)
            subprocess_kwrd (dict)
        """
        capman = request.config.pluginmanager.getplugin("capturemanager")
        capman.suspend_global_capture(in_=True)
        print("\n\nDEBUG: CAPTURE DISABLED")
        yield
        print("\nPYTEST SYSTEM SHELL STARTED")
        subprocess.run([shell, *cmd_opts], *subprocess_args, **subprocess_kwrd)
        print("\n\nPYTEST SYSTEM SHELL EXIT")
        capman.resume_global_capture()

    return runner


def cli_result(cmd_opts, sudo=False, fake_time=None, launcher=None):
    """
    Invokes cli with given comand line options
    Captures and yield's return code, stdout and stderr

    Args:
        cmd_opts (list): list of command options for subprocess.run
        sudo (bool): invoke with sudo
        fake_time (str): expression for libfaketime FAKETIME= variable
            @see details:
                https://github.com/wolfcw/libfaketime
                https://github.com/simon-weber/python-libfaketime
        launcher (str|list): [default: [sys.executable, "-m", "bt_dualboot"]] way to launch application
            overrides PYTEST_CLI_CMD=
            examples:
                "bt-dualboot"
                ["python3", "-m", "bt_dualboot"]

    ENV:
        PYTEST_CLI_CMD= (str): command to invoke cli
            allows substitute for various test environments

    Returns:
        dict:
            retcode (int): exit code of the command
            stdout (str)
            stderr (str)
            cmd (str): invoked command

    """
    cli_cmd = launcher

    if cli_cmd is None:
        cli_cmd = os.environ.get("PYTEST_CLI_CMD")

    if cli_cmd is None:
        cli_cmd = [sys.executable, "-m", "bt_dualboot"]

    if isinstance(cli_cmd, str):
        cli_cmd = [ cli_cmd ]

    cmd = [*cli_cmd, *cmd_opts]

    if fake_time is not None:
        # NOTE: absolute path, since `sudo`'s secure_path strips the venv's bin dir from PATH
        python_libfaketime = os.path.join(os.path.dirname(sys.executable), "python-libfaketime")
        cmd = f"eval $({python_libfaketime}); FAKETIME='{fake_time}' {' '.join(cmd)}"
        cmd = ["sh", "-c", cmd]

    width_env = {"COLUMNS": "80"}

    if sudo is True:
        cmd = ["sudo", "PYTHONDONTWRITEBYTECODE=1", *[f"{k}={v}" for k, v in width_env.items()], *cmd]

    res = subprocess.run(
        cmd,
        capture_output=True,
        env={**os.environ, **width_env},
    )

    stdout = res.stdout.decode(sys.stdout.encoding)
    stderr = res.stderr.decode(sys.stderr.encoding)
    # fmt: off
    return {
        "retcode": res.returncode,
        "stdout":  stdout,
        "stderr":  stderr,
        "cmd":     cmd
    }
    # fmt: on


def snapshot_cli_result(snapshot_tool, cmd_opts, sudo=False, context=None, **kwrd):
    """
    Invokes cli with given comand line options
    Captures and yield's return code, stdout and stderr
    Saves snapshot for stdout and returncode+stderr

    Args:
        snapshot_tool (pytest_snapshot.plugin.Snapshot): `snapshot` fixture from pytest-snapshot
        cmd_opts (list): list of command options for subprocess.run
        sudo (bool): invoke with sudo

    Yields:
        dict: @see cli_result
            retcode (int): exit code of the command
            stdout (str)
            stderr (str)
            cmd (str): invoked command
    """
    res = cli_result(cmd_opts, sudo, **kwrd)
    retcode, stdout, stderr = itemgetter("retcode", "stdout", "stderr")(res)

    # NOTE: the invoked command (`res["cmd"]`) is intentionally left out of the
    # snapshot - it carries absolute, environment-specific paths (venv bin,
    # libfaketime) that differ per machine and are never asserted.
    output = [
        f"RETCODE={retcode}",
        "STDOUT:\n=======",
        stdout,
        "-------------------------------------------------------------",
        "STDERR:\n=======",
        stderr,
        "-------------------------------------------------------------",
    ]

    if context is not None:
        output.insert(0, f"CONTEXT: {context}")

    output = "\n".join(output)

    # NOTE: the app version appears in --help and --version output; mask it so a
    # release bump doesn't invalidate snapshots (test_version asserts the real value)
    output = output.replace(__version__, "{VERSION}")
    # NOTE: pytest's tmp_path embeds the user running the tests (the container user is
    # named after the host user, e.g. `runner` on GitHub) and a per-session counter
    output = re.sub(r"pytest-of-[^/]+/pytest-\d+", "pytest-of-{USER}/pytest-{N}", output)

    try:
        yield res
        snapshot_tool.assert_match(output, "output")
    except Exception as err:
        message = err.args[0] or ""
        print("SNAPSHOT CONTENT:")
        print(output)
        print(f"\n{err.__class__.__name__}: {message}\n{err.args[1:]}")
        raise err


def sudo_unlink(filename):
    res = subprocess.run(["sudo", "rm", filename], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode(sys.stderr.encoding))


def sudo_exists(filename):
    """os.path.exists as root: backups live in a directory only root may enter"""
    return subprocess.run(["sudo", "test", "-e", filename]).returncode == 0


def sudo_cmp(filename_a, filename_b):
    """filecmp.cmp(shallow=False) as root"""
    return subprocess.run(["sudo", "cmp", "-s", filename_a, filename_b]).returncode == 0


def sudo_mode(filename):
    """Permission bits of the file as root, kind of 0o600"""
    res = subprocess.run(["sudo", "stat", "-c", "%a", filename], capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.decode(sys.stderr.encoding))
    return int(res.stdout.decode().strip(), 8)
