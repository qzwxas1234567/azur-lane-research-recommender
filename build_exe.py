"""Package the Windows application and its runtime data into a single EXE."""

from pathlib import Path
import subprocess
import sys

from app import APP_NAME, BACKGROUND_IMAGES


def main():
    if sys.platform != "win32":
        raise SystemExit("請在 Windows 上打包科研推薦器.exe。")

    root = Path(__file__).resolve().parent
    build_dir = root / ".local" / "pyinstaller"
    build_dir.mkdir(parents=True, exist_ok=True)
    background_args = []
    for path in BACKGROUND_IMAGES.values():
        background_args.extend(("--add-data", f"{path}:assets"))
    command = [
        sys.executable, "-m", "PyInstaller",
        "--name", APP_NAME,
        "--onefile", "--windowed", "--noupx", "--noconfirm",
        "--exclude-module", "numpy",
        "--icon", str(root / "assets" / "app.ico"),
        "--add-data", f"{root / 'assets' / 'app.png'}:assets",
        *background_args,
        "--add-data", f"{root / 'data' / 'development.json'}:data",
        "--add-data", f"{root / 'data' / 'legacy.json'}:data",
        "--add-data", f"{root / 'data' / 'projects.json'}:data",
        "--add-data", f"{root / 'data' / 'seasons.json'}:data",
        "--distpath", str(root),
        "--workpath", str(build_dir / "work"),
        "--specpath", str(build_dir),
        str(root / "app.py"),
    ]
    subprocess.run(command, cwd=root, check=True)


if __name__ == "__main__":
    main()
