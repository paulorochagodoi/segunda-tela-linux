#!/usr/bin/python3
"""Install this extracted bundle for the current user; no system dependencies."""
import os
from pathlib import Path
import shutil
import sys


def main():
    root = Path(__file__).resolve().parents[2]
    revision = (root / "SOURCE_COMMIT").read_text().strip()
    if len(revision) != 40 or any(c not in "0123456789abcdef" for c in revision):
        raise SystemExit("SOURCE_COMMIT inválido; use o pacote de release.")
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))
    target = data / "segunda-tela-usb" / revision
    if target.exists():
        raise SystemExit("Esta revisão já está instalada; nenhum arquivo foi alterado.")
    binary = home / ".local/bin/segunda-tela-usb"
    desktop = data / "applications/segunda-tela-usb.desktop"
    # Refuse to overwrite an existing user's launcher, including a dangling symlink.
    if os.path.lexists(binary) or os.path.lexists(desktop):
        raise SystemExit("Atalho já existe; preserve a sessão e veja atualização no README.")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root, target)
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.symlink_to(target / "packaging/usb/segunda-tela-usb")
    desktop.parent.mkdir(parents=True, exist_ok=True)
    # Exec has two decoding layers: Desktop Entry strings, then quoted
    # command arguments. A literal backslash therefore needs four in the file.
    executable = str(binary).replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%")
    executable = executable.replace("\\", "\\\\")
    desktop.write_text('[Desktop Entry]\nType=Application\nName=Segunda Tela USB\n'
                       'Comment=Monitor USB estendido, só imagem\n'
                       f'Exec="{executable}"\nIcon=video-display\nTerminal=false\nCategories=Utility;\nActions=ChooseMode;ForgetDevices;\n'
                       '\n[Desktop Action ChooseMode]\nName=Escolher resolução\n'
                       f'Exec="{executable}" --choose-mode\n'
                       '\n[Desktop Action ForgetDevices]\nName=Esquecer aparelhos\n'
                       f'Exec="{executable}" --forget-devices\n')
    print(f"Instalado: {target}\nAtalho: {desktop}\nNenhuma sessão foi iniciada.")


if __name__ == "__main__":
    main()
