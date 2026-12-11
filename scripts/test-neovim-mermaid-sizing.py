"""Run the Mermaid layout contract with a real sized Neovim RPC UI."""

import argparse
from pathlib import Path

import pynvim


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snacks", type=Path, help="checkout of the locked Snacks plugin")
    args = parser.parse_args()
    script = Path(__file__).with_suffix(".lua").resolve()
    nvim = pynvim.attach("child", argv=["nvim", "--embed", "--headless", "-u", "NONE", "-i", "NONE"])
    try:
        nvim.ui_attach(240, 65, rgb=True)
        nvim.exec_lua("local script, snacks = ...; assert(loadfile(script))(snacks)",
                      str(script), str(args.snacks.resolve()))
    finally:
        nvim.close()
    print("Mermaid sizing: responsive width, gutters, aspect ratio, height, cache and image isolation passed")


if __name__ == "__main__":
    main()
