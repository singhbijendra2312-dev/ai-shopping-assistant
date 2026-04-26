#!/bin/bash
# setup.sh — auto-detects Python and sets up the project
# Usage: bash setup.sh

set -e

echo ""
echo "🔍 Finding Python on your system..."

# Try common Python locations in order of preference
PYTHON=""
for candidate in \
    python3.12 python3.11 python3.10 python3.9 python3 \
    /opt/homebrew/bin/python3 \
    /usr/local/bin/python3 \
    /usr/bin/python3 \
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3"; do
    if command -v "$candidate" &>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [ -z "$PYTHON" ]; then
    echo ""
    echo "❌ Python not found in PATH."
    echo ""
    echo "Install it with Homebrew:"
    echo "  /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
    echo "  brew install python@3.11"
    echo ""
    exit 1
fi

VERSION=$("$PYTHON" --version 2>&1)
echo "✅ Found: $PYTHON  ($VERSION)"
echo ""

# Create virtual environment
echo "📦 Creating virtual environment..."
"$PYTHON" -m venv venv
source venv/bin/activate
echo "✅ Virtual environment activated"
echo ""

# Upgrade pip silently
pip install --upgrade pip --quiet

# Install dependencies
echo "📥 Installing dependencies (this takes 2–5 min on first run — downloading embedding model ~500 MB)..."
pip install -r requirements.txt
echo ""
echo "✅ All dependencies installed"
echo ""

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🚀 Setup complete! Start the server with:"
echo ""
echo "   source venv/bin/activate"
echo "   uvicorn app.main:app --reload"
echo ""
echo "   Then open: http://localhost:8000/docs"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
