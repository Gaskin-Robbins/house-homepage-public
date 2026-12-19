import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "posix", "Requires a POSIX shell")
class StartTests(unittest.TestCase):
    def test_launcher_uses_available_python_and_venv_layout(self):
        for candidates, interpreter, layout in (
            (("python3", "python", "py"), "python3", "bin/python"),
            (("python", "py"), "python", "Scripts/python.exe"),
            (("py",), "py", "Scripts/python.exe"),
        ):
            with self.subTest(interpreter=interpreter), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                script = root / "start.sh"
                shutil.copy2(Path(__file__).resolve().parents[1] / "start.sh", script)
                commands = root / "commands"
                commands.mkdir()
                (commands / "dirname").symlink_to(shutil.which("dirname"))
                venv_python = root / ".venv" / layout
                venv_python.parent.mkdir(parents=True)

                def executable(path, body):
                    path.write_text("#!/bin/sh\nset -eu\n" + body)
                    path.chmod(0o755)

                stub = root / "venv-python"
                executable(stub, 'printf "%s: %s\\n" "$0" "$*"\n')
                for candidate in candidates:
                    prefix = 'test "$1" = -3\nshift\n' if candidate == "py" else ""
                    executable(
                        commands / candidate,
                        prefix
                        + 'if [ "$1" = -c ]; then exit 0; fi\n'
                        + f'printf "{candidate}: %s\\n" "$*"\n'
                        + '/bin/cp -p "$STUB" "$VENV_PYTHON"\n',
                    )
                if interpreter == "py":
                    executable(commands / "python3", "exit 1\n")

                env = {
                    **os.environ,
                    "PATH": str(commands),
                    "STUB": str(stub),
                    "VENV_PYTHON": str(venv_python),
                }
                expected = [
                    f".venv/{layout}: -m pip install --quiet -r requirements.txt",
                    f".venv/{layout}: app.py",
                ]
                result = subprocess.check_output([str(script)], env=env, text=True)
                self.assertEqual(result.splitlines(), [f"{interpreter}: -m venv .venv", *expected])

                (commands / interpreter).unlink()
                result = subprocess.check_output([str(script)], env=env, text=True)
                self.assertEqual(result.splitlines(), expected)
