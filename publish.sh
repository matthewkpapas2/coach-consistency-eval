#!/bin/sh
# Puts this folder on GitHub.
# 1. Make an empty public repository at https://github.com/new (no README, no license).
# 2. Run:  sh publish.sh https://github.com/YOUR-NAME/YOUR-REPO.git
# Safe to run again later to push new changes.
set -e
cd "$(dirname "$0")"

URL="$1"
if [ -z "$URL" ]; then
  echo "Usage: sh publish.sh https://github.com/YOUR-NAME/YOUR-REPO.git"
  exit 1
fi
if ! command -v git >/dev/null 2>&1; then
  echo "git is not installed. Run this first, then try again:  xcode-select --install"
  exit 1
fi

[ -d .git ] || git init -q
git add -A

# Stop if anything that looks like an API key is about to be published.
if git grep --cached -lE 'sk-ant-[A-Za-z0-9_-]{10,}' >/dev/null 2>&1; then
  echo "Stopped. These files contain something that looks like an API key:"
  git grep --cached -lE 'sk-ant-[A-Za-z0-9_-]{10,}'
  exit 1
fi

NAME="$(git config user.name || true)"
EMAIL="$(git config user.email || true)"
if [ -z "$NAME" ] || [ -z "$EMAIL" ]; then
  echo "git does not know who you are yet. Run these two lines, then try again:"
  echo '  git config --global user.name "Your Name"'
  echo '  git config --global user.email "the email on your GitHub account"'
  exit 1
fi
echo "This will be public, signed as: $NAME <$EMAIL>"
echo "Files to publish: $(git ls-files | wc -l | tr -d ' ')"
printf "Press Enter to continue, or Ctrl-C to stop. "
read _answer

if ! git diff --cached --quiet 2>/dev/null || ! git rev-parse HEAD >/dev/null 2>&1; then
  git commit -q -m "${2:-AI coach consistency eval: harness, tests and results}"
fi
git branch -M main
git remote remove origin 2>/dev/null || true
git remote add origin "$URL"
if git push -u origin main; then
  echo
  echo "Done. Open ${URL%.git} in a browser to check it."
else
  echo
  echo "The push did not go through. Copy the lines above and send them over."
  exit 1
fi
