#!/usr/bin/env bash
set -e

echo "Setting up voice-to-text..."

cd "$(dirname "$0")"

# Create venv if missing
if [ ! -d "venv" ]; then
  python3 -m venv venv
fi

source venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q

echo ""
echo "✓ Done. Run with:"
echo "  source venv/bin/activate && python3 app.py"
