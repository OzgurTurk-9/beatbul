"""Prints the key of a WAV file, found by the Keysh model.

Runs as a separate program, because the model's memory (about 200 MB) is only given back when the program that loaded it exits.
"""
import sys

import keysh

if __name__ == "__main__":
    print(keysh.Keysh().analyze(sys.argv[1], tuning=False).key)
