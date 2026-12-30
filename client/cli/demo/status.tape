# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0
#
# kumoss status and kumoss doctor against the fake docker. See README.md.
Output demo/status.gif
Set Shell bash
Set FontSize 14
Set Width 1200
Set Height 760
Set Padding 16
Set Theme "Catppuccin Mocha"
Set TypingSpeed 60ms
Env COLORTERM "truecolor"

Hide
Type "export PATH=/vhs/demo/bin:$PATH KUMOSS_THEME=dark KUMOSS_HOME=/tmp/demo-home FAKE_DOCKER_STATE=/tmp/fd-status"
Enter
Type "mkdir -p /tmp/demo-home/src /tmp/fd-status && touch /tmp/demo-home/src/docker-compose.yml && echo 1 > /tmp/fd-status/up && echo 5 > /tmp/fd-status/polls && clear"
Enter
Sleep 500ms
Show

Type "kumoss status"
Sleep 300ms
Enter
Sleep 4s
Type "clear && kumoss status --json | head -n 16"
Sleep 300ms
Enter
Sleep 4s
