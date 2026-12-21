import os
import signal
import stat
import sys
import time
from pathlib import Path

OPTIONS = (
    "option name Threads type spin default 1 min 1 max 1024",
    "option name Hash type spin default 16 min 1 max 33554432",
    "option name MultiPV type spin default 1 min 1 max 256",
    "option name UCI_LimitStrength type check default false",
    "option name UCI_Elo type spin default 1320 min 1320 max 3190",
)
BOM = "bom"
MORRE_NO_POSITION = "morre_no_position"
SIGILL = "sigill"
MUDO = "mudo"
MUDO_NO_UCI = "mudo_no_uci"
NOME = "Stockfish 99"


def say(line: str) -> None:
    print(line, flush=True)


def current_mode(mode_file: str) -> str:
    return Path(mode_file).read_text().splitlines()[0]


def engine_name(mode_file: str) -> str:
    return Path(mode_file).read_text().splitlines()[1]


def options_received(mode_file: Path) -> list[str]:
    marker = Path(f"{mode_file}.opcoes")
    return marker.read_text().splitlines() if marker.exists() else []


def starts(mode_file: Path) -> int:
    marker = Path(f"{mode_file}.inicios")
    return len(marker.read_text().splitlines()) if marker.exists() else 0


def die_on_position(command: str) -> None:
    message = f"info string CRITICAL ERROR: invalid FEN {command.removeprefix('position ')}"
    say(message)
    print(message, file=sys.stderr, flush=True)
    sys.exit(1)


def run(mode_file: str) -> None:
    with Path(f"{mode_file}.inicios").open("a") as marker:
        marker.write("x\n")
    if current_mode(mode_file) == SIGILL:
        os.kill(os.getpid(), signal.SIGILL)
    for line in sys.stdin:
        command = line.strip()
        word = command.split(" ", 1)[0]
        mode = current_mode(mode_file)
        if word == "setoption":
            with Path(f"{mode_file}.opcoes").open("a") as marker:
                marker.write(command + "\n")
        if word == "uci" and mode == MUDO_NO_UCI:
            time.sleep(60)
        elif word == "uci":
            say(f"id name {engine_name(mode_file)}")
            for option in OPTIONS:
                say(option)
            say("uciok")
        elif word == "isready":
            say("readyok")
        elif word == "position" and mode == MORRE_NO_POSITION:
            die_on_position(command)
        elif word == "go" and mode == MUDO:
            time.sleep(60)
        elif word == "go":
            say("info depth 1 seldepth 1 multipv 1 score cp 20 nodes 20 nps 20000 time 1 pv e2e4")
            say("bestmove e2e4")
        elif word == "quit":
            return


def install(folder: Path, mode: str = BOM, name: str = "stockfish", engine: str = NOME) -> tuple[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    mode_file = folder / f"{name}.modo"
    mode_file.write_text(f"{mode}\n{engine}\n")
    binary = folder / name
    binary.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).resolve()}" "{mode_file}"\n')
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    return str(binary), mode_file


if __name__ == "__main__":
    run(sys.argv[1])
