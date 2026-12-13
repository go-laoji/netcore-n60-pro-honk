"""Exercise the TCP control overlay without changing host sysctls."""

import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import validate


FILES = Path(__file__).resolve().parent.parent / "files"


class TcpControlTests(unittest.TestCase):
    def test_overlay_and_boot_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "rootfs"
            shutil.copytree(FILES, root)
            with self.assertRaisesRegex(ValueError, "start after sysctl"):
                validate.check_tcpcc(root)
            boot = root / "etc/rc.d/S12tcpcc"
            boot.parent.mkdir(exist_ok=True)
            boot.symlink_to("../init.d/tcpcc")
            validate.check_tcpcc(root)
            self.assertIn("option algorithm 'bbr'", (root / "etc/config/tcpcc").read_text())

    def test_menu_and_scoped_write_access(self):
        menu = json.loads((FILES / "usr/share/luci/menu.d/luci-app-tcpcc.json").read_text())
        acl = json.loads((FILES / "usr/share/rpcd/acl.d/luci-app-tcpcc.json").read_text())
        entry = menu["admin/network/tcpcc"]
        self.assertEqual(entry["action"], {"type": "view", "path": "tcpcc"})
        self.assertEqual(acl[entry["depends"]["acl"][0]]["write"], {"uci": ["tcpcc"]})

    def test_service_only_applies_registered_algorithms(self):
        script = """
            . "$1"
            requested=$2
            available_list=$3
            config_load() { test "$1" = tcpcc; }
            config_get() { algorithm=$requested; }
            logger() { :; }
            sysctl() {
                case "$1" in
                    -n) echo "$available_list" ;;
                    -qw) echo "$2" ;;
                    *) return 1 ;;
                esac
            }
            start_service
        """
        for choice, available, ok in (("bbr", "reno cubic bbr", True),
                                      ("cubic", "reno cubic bbr", True),
                                      ("bbr", "reno cubic", False),
                                      ("bbr", "reno bbr2", False),
                                      ("reno cubic", "reno cubic", False)):
            with self.subTest(choice=choice, available=available):
                result = subprocess.run(
                    ["sh", "-c", script, "test", FILES / "etc/init.d/tcpcc", choice, available],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode == 0, ok, result.stderr)
                self.assertEqual(result.stdout, f"net.ipv4.tcp_congestion_control={choice}\n" if ok else "")
