# SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
#
# SPDX-License-Identifier: Apache-2.0
#
# The kumoss init wizard: section header, review screen, result tree. Dry run,
# so nothing is written. See README.md.
Output demo/init.gif
Set Shell bash
Set FontSize 14
Set Width 1200
Set Height 760
Set Padding 16
Set Theme "Catppuccin Mocha"
Set TypingSpeed 60ms
Env COLORTERM "truecolor"

Hide
Type "export PATH=/vhs/demo/bin:$PATH KUMOSS_THEME=dark KUMOSS_HOME=/tmp/init-home FAKE_DOCKER_STATE=/tmp/fd-init && clear"
Enter
Sleep 300ms
Show

Type "kumoss init --dry-run"
Sleep 300ms
Enter
Wait+Screen@30s /1\/6/
Sleep 1.5s
# Provider: Anthropic.
Space
Sleep 500ms
Enter
Wait+Screen /Temperature/
Sleep 1s
# Keep the default temperature and models, then the key.
Enter
Wait+Screen /Primary model/
Sleep 1s
Enter
Sleep 800ms
Enter
Sleep 800ms
Type@40ms "sk-ant-demo"
Sleep 300ms
Enter
Wait+Screen /2\/6/
Sleep 1.5s
# Accept the defaults for Git and Storage.
Enter
Sleep 1.2s
Enter
Sleep 1.2s
Enter
Wait+Screen /4\/6/
Sleep 1.5s
# Cloud: pick Kubernetes, then its kubeconfig path.
Down@300ms 4
Sleep 300ms
Space
Sleep 500ms
Enter
Wait+Screen /Kubeconfig path/
Sleep 800ms
Type@40ms "~/.kube/config"
Sleep 300ms
Enter
Wait+Screen /5\/6/
Sleep 1.5s
# Engine: OpenTofu.
Enter
Wait+Screen /6\/6/
Sleep 1.5s
# No Slack, then the review screen.
Enter
Wait+Screen@20s /Write the files/
Sleep 4s
Enter
Sleep 4s
