#!/bin/bash
path=$(jq -r '.tool_input.file_path // empty')
case "$path" in
  "/tmp/vscode-homeassistant/"*) exit 0 ;;
esac
if [[ "$(basename "$path")" == *[Pp][Ll][Aa][Nn]*.md ]]; then
  echo "Plans must be saved under /tmp/vscode-homeassistant/. Retry there." >&2
  exit 2
fi
exit 0