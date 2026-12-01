#!/usr/bin/python3
"""Install this extracted bundle for the current user; no system dependencies."""
import os
from pathlib import Path
import shutil
import sys


MARKER = "X-SegundaTela-Installer=usb"


def owns_binary(binary, data):
    """True only for a symlink into a revision directory this installer created."""
    if not binary.is_symlink():
        return False
    target = Path(os.readlink(binary))
    base = data / "segunda-tela-usb"
    revision = target.parent.parent.parent.name if len(target.parts) > 4 else ""
    return (target.is_absolute() and target.name == "segunda-tela-usb"
            and target.parent.name == "usb" and target.parent.parent.name == "packaging"
            and target.parent.parent.parent.parent == base
            and len(revision) == 40 and all(c in "0123456789abcdef" for c in revision))


def desktop_text(executable, legacy=False):
    """The entry as installed now, or exactly as the first release (v0.5.0) wrote it."""
    if legacy:
        return ('[Desktop Entry]\nType=Application\nName=Segunda Tela USB\n'
                'Comment=Monitor USB estendido, só imagem\n'
                f'Exec="{executable}"\nIcon=video-display\nTerminal=false\nCategories=Utility;\nActions=ChooseMode;\n'
                '\n[Desktop Action ChooseMode]\nName=Escolher resolução\n'
                f'Exec="{executable}" --choose-mode\n')
    return ('[Desktop Entry]\nType=Application\nName=Segunda Tela USB\n'
            'Comment=Monitor USB estendido, só imagem\n'
            f'Exec="{executable}"\nIcon=video-display\nTerminal=false\nCategories=Utility;\n'
            f'{MARKER}\nActions=ChooseMode;ForgetDevices;\n'
            '\n[Desktop Action ChooseMode]\nName=Escolher resolução\n'
            f'Exec="{executable}" --choose-mode\n'
            '\n[Desktop Action ForgetDevices]\nName=Esquecer aparelhos\n'
            f'Exec="{executable}" --forget-devices\n')


def owns_desktop(desktop, executable):
    """Ours only if byte-identical to an entry this installer wrote; a user's edits are never overwritten."""
    if desktop.is_symlink() or not desktop.is_file():
        return False
    try:
        text = desktop.read_text()
    except (OSError, UnicodeDecodeError):
        return False
    return text in (desktop_text(executable), desktop_text(executable, legacy=True))


def swap_symlink(link, target):
    temporary = link.with_name(f".{link.name}.new")
    if os.path.lexists(temporary):
        temporary.unlink()
    temporary.symlink_to(target)
    os.replace(temporary, link)


def swap_file(path, text):
    temporary = path.with_name(f".{path.name}.new")
    temporary.write_text(text)
    os.replace(temporary, path)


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
    # Exec has two decoding layers: Desktop Entry strings, then quoted
    # command arguments. A literal backslash therefore needs four in the file.
    executable = str(binary).replace("\\", "\\\\").replace('"', '\\"').replace("`", "\\`").replace("$", "\\$").replace("%", "%%")
    executable = executable.replace("\\", "\\\\")
    # Refuse to overwrite a launcher this installer did not create, including
    # a dangling symlink. Our own earlier shortcut is upgraded in place.
    replacing_binary = os.path.lexists(binary)
    replacing_desktop = os.path.lexists(desktop)
    if (replacing_binary and not owns_binary(binary, data)) or (
            replacing_desktop and not owns_desktop(desktop, executable)):
        raise SystemExit("Atalho já existe; preserve a sessão e veja atualização no README.")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root, target)
    binary.parent.mkdir(parents=True, exist_ok=True)
    swap_symlink(binary, target / "packaging/usb/segunda-tela-usb")
    desktop.parent.mkdir(parents=True, exist_ok=True)
    swap_file(desktop, desktop_text(executable))
    action = "Atalho atualizado" if replacing_binary or replacing_desktop else "Atalho"
    print(f"Instalado: {target}\n{action}: {desktop}\nNenhuma sessão foi iniciada.")


if __name__ == "__main__":
    main()
