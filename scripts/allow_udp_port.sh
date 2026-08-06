#!/bin/bash

# Script to assist in allow-listing UDP Port 8001 on macOS

echo "=============================================="
echo "SysAware UDP Port 8001 Allowlist Helper (macOS)"
echo "=============================================="

# 1. Check Application Firewall
echo "Checking macOS Application Firewall..."
FW_STATE=$(/usr/libexec/ApplicationFirewall/socketfilterfw --getglobalstate)
echo "$FW_STATE"

if [[ "$FW_STATE" == *"enabled"* ]]; then
    echo "Firewall is enabled. Checking if python is in the list of allowed apps..."
    /usr/libexec/ApplicationFirewall/socketfilterfw --listapps | grep -i python
    
    echo ""
    echo "If your python executable is blocked or not listed, you can allowlist it by running:"
    echo "  sudo /usr/libexec/ApplicationFirewall/socketfilterfw --add \$(which python3)"
    echo "  sudo /usr/libexec/ApplicationFirewall/socketfilterfw --unblockapp \$(which python3)"
fi

# 2. Check if PF (Packet Filter) is active
echo ""
echo "Checking macOS Packet Filter (pfctl) state..."
echo "This requires sudo privileges to inspect."
PF_STATUS=$(sudo -n pfctl -s info 2>&1)
if [[ "$PF_STATUS" == *"sudo: a password is required"* ]]; then
    echo "Please run this script manually in your terminal with sudo to check PF status, or run:"
    echo "  sudo pfctl -s info"
elif [[ "$PF_STATUS" == *"Status: Enabled"* ]]; then
    echo "Packet Filter (PF) is active!"
    echo "To allow UDP port 8001, add the following line to /etc/pf.conf:"
    echo "  pass in proto udp from any to any port 8001"
    echo ""
    echo "Then reload the rules using:"
    echo "  sudo pfctl -f /etc/pf.conf"
else
    echo "Packet Filter (PF) is not enabled (standard macOS default). No changes needed there."
fi

echo ""
echo "Note: Many modern Wi-Fi routers block UDP broadcasts between clients."
echo "If this is a corporate or public network, you can run the CLI with the explicit --server flag:"
echo "  sysaware --model-path <path> --server http://<server_ip>:<api_port>"
echo "=============================================="
