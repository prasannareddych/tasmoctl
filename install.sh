#!/bin/bash
# Tasmota Coordinator — Pi Setup Script
# Run as the 'pi' user: bash install.sh

set -e
INSTALL_DIR="$HOME/tasmota-coordinator"
SERVICE_NAME="tasmota-coordinator"

echo ""
echo "══════════════════════════════════════════"
echo "  Tasmota Coordinator — Install"
echo "══════════════════════════════════════════"
echo ""

# 1. Create venv
echo "[1/4] Creating Python virtual environment..."
python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install --quiet --upgrade pip
"$INSTALL_DIR/venv/bin/pip" install --quiet -r "$INSTALL_DIR/requirements.txt"
echo "      ✓ Dependencies installed"

# 2. Init DB (dry run)
echo "[2/4] Initialising database..."
"$INSTALL_DIR/venv/bin/python" -c "
import sys; sys.path.insert(0, '$INSTALL_DIR')
from coordinator import init_db; init_db()
"
echo "      ✓ Database ready"

# 3. Install systemd service
echo "[3/4] Installing systemd service..."
sudo cp "$INSTALL_DIR/$SERVICE_NAME.service" "/etc/systemd/system/$SERVICE_NAME.service"
sudo sed -i "s|/home/pi|$HOME|g" "/etc/systemd/system/$SERVICE_NAME.service"
sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME"
echo "      ✓ Service installed and enabled"

# 4. Start
echo "[4/4] Starting coordinator..."
sudo systemctl start "$SERVICE_NAME"
sleep 2
sudo systemctl status "$SERVICE_NAME" --no-pager

PI_IP=$(hostname -I | awk '{print $1}')
echo ""
echo "══════════════════════════════════════════"
echo "  ✓  Tasmota Coordinator is running!"
echo ""
echo "  Dashboard → http://${PI_IP}:8080"
echo "  Logs      → journalctl -u $SERVICE_NAME -f"
echo "══════════════════════════════════════════"
echo ""
