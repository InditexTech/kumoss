# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0
#
# The full-screen dashboard: status, a confirmed stop, logs with a filter,
# doctor, config and the help. See README.md.
Output demo/dashboard.gif
Set Shell bash
Set FontSize 14
Set Width 1200
Set Height 760
Set Padding 16
Set Theme "Catppuccin Mocha"
Set TypingSpeed 60ms
Env COLORTERM "truecolor"

Hide
Type "export PATH=/vhs/demo/bin:$PATH KUMOSS_THEME=dark KUMOSS_HOME=/tmp/demo-home FAKE_DOCKER_STATE=/tmp/fd-dash"
Enter
Type "mkdir -p /tmp/demo-home/src /tmp/fd-dash && touch /tmp/demo-home/src/docker-compose.yml && echo 5 > /tmp/fd-dash/polls && clear"
Enter
Sleep 500ms
# A real install, off camera: the dashboard shows an installed home only.
# It downloads the stack's config.yaml, so this tape needs network; the
# compose file is the empty one above, which the fake docker never reads.
Type "kumoss init"
Enter
Wait+Screen@30s /1\/6/
Space
Enter
Wait+Screen /Temperature/
Enter
Wait+Screen /Primary model/
Enter
Sleep 500ms
Enter
Sleep 500ms
Type "sk-ant-demo"
Enter
Wait+Screen /2\/6/
Enter
Sleep 1s
Enter
Sleep 1s
Enter
Wait+Screen /4\/6/
Down 4
Space
Enter
Wait+Screen /Kubeconfig path/
Type "/tmp/kubeconfig"
Enter
Wait+Screen /5\/6/
Enter
Wait+Screen /6\/6/
Enter
Wait+Screen@20s /Write the files/
Enter
Wait+Screen@20s /Start the Kumoss stack now/
Type "n"
Sleep 2s
# Older than the fake containers, so nothing reads as pending a recreate.
Type "find /tmp/demo-home -type f -exec touch -d '-1 day' {} + && echo 1 > /tmp/fd-dash/up && clear"
Enter
Sleep 500ms
Show

Type "kumoss"
Sleep 300ms
Enter
Sleep 3s
Down@400ms 2
Sleep 800ms
Type "x"
Sleep 1.5s
Type "y"
Sleep 3s
Type "2"
Sleep 3s
Type "/"
Sleep 300ms
Type@80ms "POST"
Sleep 2s
Escape
Sleep 500ms
Type "3"
Sleep 3s
Type "4"
Sleep 2s
Type "?"
Sleep 2.5s
Type "q"
Sleep 500ms
