#!/usr/bin/env python3
"""Sandbox entrypoint: hand the bind receipt to the scorer, nothing else.

Runs offline with no secrets. The live bot is python/main.py and runs on
the entrant's own machine against api.predicted.gg.
"""
import os
import shutil


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.join(here, "PREDICTED.json")
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(source, "/output/PREDICTED.json")
    print("copied PREDICTED.json to /output")


if __name__ == "__main__":
    main()
