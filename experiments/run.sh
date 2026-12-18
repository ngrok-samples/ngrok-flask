#!/bin/sh
# Run a command with SIGINT at its default disposition, as an interactive terminal would.
exec perl -e '$SIG{INT}="DEFAULT"; exec @ARGV or die' "$@"
