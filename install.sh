#!/usr/bin/env bash
# ==============================================================================
# tasmoctl installer for Raspberry Pi / Debian / Ubuntu / Termux
# ==============================================================================
set -euo pipefail

INSTALL_DIR="$HOME/.tasmoctl"
SERVICE_NAME="tasmoctl"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "================================================="
echo "  Installing tasmoctl (Tasmota Power Coordinator)"
echo "================================================="

# 1. Prepare installation folder
mkdir -p "$INSTALL_DIR"
cp -r "$REPO_DIR/app" "$INSTALL_DIR/"
cp -r "$REPO_DIR/static" "$INSTALL_DIR/"
cp "$REPO_DIR/requirements.txt" "$INSTALL_DIR/"
cp "$REPO_DIR/pyproject.toml" "$INSTALL_DIR/"

# 2. Virtual Environment
echo "[1/3] Creating virtual environment..."
python3 -m venv "$INSTALL_DIR/.venv"
"$INSTALL_DIR/.venv/bin/pip" install --quiet --upgrade pip
"$INSTALL_DIR/.venv/bin/pip" install --quiet -r "$INSTALL_DIR/requirements.txt"
"$INSTALL_DIR/.venv/bin/pip" install --quiet --no-deps -e "$INSTALL_DIR"
echo "      ✓ Dependencies installed"

# 3. Systemd service (skip if systemd is not present, e.g., Termux or containers)
if command -v systemctl >/dev/null 2>&1 && [ -d "/etc/systemd/system" ]; then
    echo "[2/3] Configuring systemd service..."
    sudo cp "$REPO_DIR/$SERVICE_NAME.service" "/etc/systemd/system/$SERVICE_NAME.service"
    sudo sed -i "s|/home/pi|$HOME|g" "/etc/systemd/system/$SERVICE_NAME.service"
    sudo sed -i "s|User=pi|User=$USER|g" "/etc/systemd/system/$SERVICE_NAME.service"
    sudo systemctl daemon-reload
    sudo systemctl enable "$SERVICE_NAME"
    sudo systemctl restart "$SERVICE_NAME"
    echo "      ✓ Service started: sudo systemctl status $SERVICE_NAME"
else
    echo "[2/3] Skipping systemd (not available in this environment)"
fi

echo "[3/3] Installation complete!"
echo "      tasmoctl is running at http://localhost:8080"
echo "      Interactive API docs: http://localhost:8080/docs"
