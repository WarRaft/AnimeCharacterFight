#!/usr/bin/env python3
"""Собирает build/map.w3x из root/: проверка кода, архив (MCP mpq_create),
заголовок HM3W из war3map.w3i, сверка с root/. Замена project_build, который
теряет код AngelScript-карт (README, «Критика», п. 1); научится - этот файл
не нужен."""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WC3 = os.environ.get("WC3", str(Path.home() / ".wc3/bin/wc3"))
OUT = ROOT / "build/map.w3x"


class Mcp:
    def __init__(self):
        self.p = subprocess.Popen([WC3, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.id = 0
        self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                    "clientInfo": {"name": "build", "version": "1"}})
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def send(self, message):
        self.p.stdin.write(json.dumps(message) + "\n")
        self.p.stdin.flush()

    def request(self, method, params):
        self.id += 1
        self.send({"jsonrpc": "2.0", "id": self.id, "method": method, "params": params})
        for line in self.p.stdout:
            answer = json.loads(line)
            if answer.get("id") == self.id:
                if "error" in answer:
                    sys.exit(f"{method}: {answer['error']}")
                return answer["result"]
        sys.exit("wc3 mcp закрылся")

    def text(self, tool, **arguments):
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        text = "".join(c.get("text", "") for c in result["content"])
        if result.get("isError"):
            sys.exit(f"{tool}: {text}")
        return text

    def call(self, tool, **arguments):
        return json.loads(self.text(tool, **arguments))


def files(folder):
    """Имя в карте в нижнем регистре (MPQ его не различает) -> файл."""
    return {str(p.relative_to(folder)).lower(): p for p in folder.rglob("*")
            if p.is_file() and p.name != ".DS_Store" and not p.name.startswith("(")}


def header(w3i):
    """512 байт перед архивом: HM3W, 0, имя, флаги, число игроков-людей."""
    name = re.search(r'^name="(.*)"\r?$', w3i, re.M).group(1)
    if "TRIGSTR_" in name or "\\" in name:
        sys.exit(f"имя карты {name!r}: раскрыть TRIGSTR и экранирование этот скрипт не умеет")
    flags = int(re.search(r"^flags=(\w+)", w3i, re.M).group(1), 0)
    players = len(re.findall(r"^\[player\]\r?\nnumber=\d+\r?\ntype=1\b", w3i, re.M))
    data = b"HM3W" + bytes(4) + name.encode() + b"\0" + struct.pack("<II", flags, players)
    return data.ljust(512, b"\0")


def main():
    mcp = Mcp()
    check = mcp.call("code_check", path=str(ROOT), errors=True)
    if check["total"]:
        sys.exit("ошибки в коде:\n" + "\n".join(f"{p['file']}:{p['line']}: {p['message']}" for p in check["problems"]))

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copytree(ROOT / "root", tmp / "root", ignore=shutil.ignore_patterns(".DS_Store"))
        mcp.call("mpq_create", path=str(tmp / "map.mpq"), dir=str(tmp / "root"))
        made = tmp / "map.w3x"
        made.write_bytes(header(mcp.text("w3i_text", path=str(ROOT / "root/war3map.w3i"))) + (tmp / "map.mpq").read_bytes())

        bad = mcp.call("mpq_verify", path=str(made))["bad"]
        mcp.call("mpq_extract", path=str(made), dir=str(tmp / "back"))
        source, built = files(ROOT / "root"), files(tmp / "back")
        wrong = sorted(n for n in source.keys() | built.keys()
                       if n not in source or n not in built or source[n].read_bytes() != built[n].read_bytes())
        if bad or wrong:
            sys.exit(f"карта не равна root/: отличаются {wrong}, контрольные суммы {bad}")
        OUT.parent.mkdir(exist_ok=True)
        shutil.copyfile(made, OUT)
    print(f"{OUT}: файлов {len(source)}, карта равна root/")


if __name__ == "__main__":
    main()
