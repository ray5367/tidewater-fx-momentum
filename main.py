#!/usr/bin/env python3
"""Sandbox entrypoint: hand the bind file to the grader, nothing else."""
import os
import shutil


def main():
    src = "/bot/PREDICTED.json"
    if not os.path.exists(src):
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "PREDICTED.json")
    os.makedirs("/output", exist_ok=True)
    shutil.copyfile(src, "/output/PREDICTED.json")
    print("PREDICTED.json copied to /output")


if __name__ == "__main__":
    main()
