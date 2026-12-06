from __future__ import annotations

import argparse
import os
import re
import shutil
from pathlib import Path


def _cliente(valor: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", valor):
        raise argparse.ArgumentTypeError("CLIENT_ID inválido")
    return valor


def _dono(caminho: Path) -> None:
    uid = int(os.getenv("BRM_UID", "10001"))
    gid = int(os.getenv("BRM_GID", "10001"))
    for item in (caminho, *caminho.rglob("*")):
        os.chown(item, uid, gid)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--client", default=os.getenv("CLIENT_ID", "example"), type=_cliente)
    parser.add_argument("--source", type=Path, default=Path("/seed/clients"))
    parser.add_argument("--target", type=Path, default=Path("/app/clients"))
    args = parser.parse_args()

    origem = args.source / args.client
    if not origem.is_dir():
        parser.error(f"cliente de origem ausente: {args.client}")
    args.target.mkdir(parents=True, exist_ok=True)
    if any(args.target.iterdir()):
        print("volume de cliente já inicializado; sem alterações")
        return 0
    shutil.copytree(origem, args.target / args.client)
    _dono(args.target)
    print(f"cliente {args.client} semeado")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
