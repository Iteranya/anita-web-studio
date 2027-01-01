#!/usr/bin/env sh
# Rebuilds static/vendor/anita.css from the Studio HTML/JS.
# Dev-time only: needs Node/npx. Running Anita never needs this.
set -e
cd "$(dirname "$0")/.."
npx -y tailwindcss@3.4.17 -c tools/tailwind.config.js -i tools/tailwind.input.css -o static/vendor/anita.css --minify
