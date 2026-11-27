# Clipboard Conformance Experiments

These programs test the requirements in the appendix "A Clipboard Specification for the X Selection Protocol" of the monograph The Obligations of an Operating System. They cover the CLIPBOARD selection of the X Window System and nothing else.

## Requirements

The recorded run used Ubuntu 24.04, Python 3.13, python-xlib 0.33, Xvfb (package 21.1.12), xclip (package 0.13-3) and xsel (package 1.2.1-1). The two utilities are optional; the reference programs are tested without them.

## Running

Execute `python3 run.py > results.json` in this directory. The runner starts its own virtual X server, so the clipboard of the desktop session is not touched. A run takes a few minutes, mostly waiting for deadlines. The exit status is zero when the reference programs pass every applicable requirement and every defective variant fails its target test. Failures reported for xclip or xsel do not affect the exit status.

## Files

The file `x11sel.py` holds a small requestor, `owner.py` holds the reference owner and its injectable defects, and `run.py` holds the experiments. The file `results.json` is the recorded output. The profile parameters, a deadline of 3 seconds and a payload of 4 MiB, are set near the top of `run.py`.

## Reading the Results

A pass is evidence only about the version, server and parameters used. Several requirements are choices of this specification that go beyond the Inter-Client Communication Conventions Manual, and the appendix marks which. The reference programs and the tests were written together, so their agreement does not independently confirm that either reads the manual correctly. Nothing here tests physical devices, Wayland, graphical toolkits, clipboard managers or confidentiality.
