import argparse
import shutil
import sys
from pathlib import Path

import PyInstaller.__main__


class Builder:
    def __init__(self, build_dir: Path, skip_ext_copies: bool = False):
        self._ressources: list[Path] = []
        self._copies: list[tuple[Path, Path]] = []
        self._namespace = ""
        self.build_dir = build_dir
        self.skip_ext_copies = skip_ext_copies

    def set_namespace(self, namespace: str):
        self._namespace = namespace

    def add_ressource(self, path: Path | str, rename: str = ""):
        path = self._to_path(path)
        if rename:
            new_path = self.build_dir / rename
            self._copies.append((path, new_path))
            return

        self._ressources.append(path)

    def add_copy(self, src: Path | str, dst: Path | str):
        self._copies.append((self._to_path(src), self._to_path(dst)))

    def add_ext_copy(self, src: Path | str, dst: Path | str):
        if self.skip_ext_copies:
            print(f"skipped external copy: {src} to: {dst}")
            return
        self.add_copy(src, dst)

    def _to_path(self, path: str | Path) -> Path:
        if isinstance(path, Path):
            return path
        return Path(path)

    def _handle_namespace(self, path: Path) -> Path:
        if path.parent.name == self.build_dir.name:
            return path.parent / self._namespace / path.name
        return path

    def _copy(self, src: Path, dst: Path):
        dst = self._handle_namespace(dst)
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copytree(
                    src,
                    dst,
                    dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
                )
                print(f"copied directory: {src} to: {dst}")
            except Exception as e:
                print(src, dst, e)
            return

        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(src, self._handle_namespace(dst))
            print(f"copied file: {src} to: {dst}")
        except Exception as e:
            print(src, dst, e)

    def build(self):
        for r in self._ressources:
            self._copy(r, self.build_dir / r.name)

        for s, d in self._copies:
            self._copy(s, d)

        print("build complete!")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Apic Studio")
    parser.add_argument(
        "--ci",
        action="store_true",
        help="CI build: skip copying build outputs to the local pipeline drives",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    CWD = Path(__file__).parent
    icon = (
        str(CWD / "src/apic_studio/resources/icons/apic_logo.ico")
        if sys.platform == "win32"
        else str(CWD / "src/apic_studio/resources/icons/apic_logo.icns")
    )

    PyInstaller.__main__.run(
        [
            "src/apic_studio.py",
            "--onefile",
            "--noupx",
            "--optimize",
            "2",
            "--name",
            "Apic Studio",
            "--noconsole",
            "--noconfirm",
            "--specpath",
            str(CWD / "build/"),
            "--icon",
            icon,
        ]
    )

    b = Builder(CWD / "dist", skip_ext_copies=args.ci)

    b.set_namespace("apic_connector_plugin")
    b.add_ressource(CWD / "src" / "c4d_connector.py", rename="apic_connector.pyp")
    b.add_ressource(CWD / "src" / "shared")
    b.add_ressource(CWD / "src" / "apic_connector")

    b.add_copy(
        CWD / "src" / "apic_studio" / "scripts",
        CWD / "dist" / "scripts",
    )

    b.add_ext_copy(
        CWD / "dist" / "apic_connector_plugin" / "apic_connector" / "c4d",
        Path("W:/Pipeline/Apic_Cinema_Pipeline/Dependencies/apic_connector/c4d"),
    )

    b.add_ext_copy(
        CWD / "dist" / "apic_connector_plugin" / "shared",
        Path("W:/Pipeline/Apic_Cinema_Pipeline/Dependencies/shared"),
    )

    b.add_ext_copy(
        CWD / "dist" / "apic_connector_plugin" / "apic_connector.pyp",
        Path("W:/Pipeline/Apic_Cinema_Pipeline/Plugins/apic_connector"),
    )

    b.add_ext_copy(
        CWD / "src" / "apic_studio" / "scripts",
        Path("W:/Pipeline/Apic Studio/scripts"),
    )

    b.add_ext_copy(
        CWD / "dist" / "Apic Studio.exe",
        Path("W:/Pipeline/Apic Studio/Apic Studio.exe"),
    )

    # nuke
    b.add_ext_copy(
        CWD / "dist" / "apic_connector_plugin" / "apic_connector" / "nuke",
        Path("W:/Pipeline/Apic_Nuke_Pipeline/apic_connector/nuke"),
    )

    b.build()


if __name__ == "__main__":
    main()
