#!/usr/bin/env python3
"""Regression checks for firmware build configuration and verification."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

import validate


class ConfigurationRegressionTests(unittest.TestCase):
    def test_bbr_required_in_seed_and_manifest(self):
        seed = Path(__file__).resolve().parent.parent / "immortalwrt-netcore-n60-pro-honk.config"
        option = "CONFIG_PACKAGE_kmod-tcp-bbr"
        self.assertEqual(validate.read_config(seed)[option], "y")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "firmware.config"
            path.write_text(seed.read_text().replace(f"{option}=y", f"{option}=m"))
            with self.assertRaisesRegex(ValueError, f"Expected {option}=y"):
                validate.check_config(path, False)
            path.write_text("kernel - 6.12.1\n" + "".join(
                f"{name} - 1\n" for name in validate.REQUIRED_PACKAGES if name != "kmod-tcp-bbr"
            ))
            with self.assertRaisesRegex(ValueError, "missing package: kmod-tcp-bbr"):
                validate.check_manifest(path)

    def test_kernel_must_support_bbr(self):
        symbols = ("BPF BPF_SYSCALL BPF_JIT DEBUG_INFO_BTF CGROUP_BPF BPF_EVENTS NET_NS "
                   "NET_SCH_INGRESS NET_CLS_BPF VETH NFT_QUEUE INET_DIAG NFT_TPROXY TUN")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "kernel.config"
            config = "".join(f"CONFIG_{symbol}=y\n" for symbol in symbols.split())
            path.write_text(config)
            with self.assertRaisesRegex(ValueError, "CONFIG_TCP_CONG_BBR"):
                validate.check_kernel(path)
            path.write_text(config + "CONFIG_TCP_CONG_BBR=m\n")
            validate.check_kernel(path)

    def test_kconfig_cycle_is_rejected_despite_written_configuration(self):
        # This diagnostic was followed by a successful make exit in the real run.
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "defconfig.log"
            log.write_text(
                "tmp/.config-package.in:68803:error: recursive dependency detected!\n"
                "tmp/.config-package.in:68803: symbol PACKAGE_luci-app-weechat "
                "depends on PACKAGE_luci-app-weechat\n"
                "# configuration written to .config\n"
            )
            with self.assertRaisesRegex(ValueError, "Kconfig reported errors"):
                validate.check_defconfig_log(log)

    def test_warnings_do_not_hide_successful_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "defconfig.log"
            log.write_text(
                "WARNING: optional package has a dependency which does not exist\n"
                "# configuration written to .config\n"
            )
            validate.check_defconfig_log(log)

    def test_version_stamping_enables_image_options(self):
        spec = importlib.util.spec_from_file_location(
            "stamp_version", Path(__file__).with_name("stamp-version.py")
        )
        stamp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(stamp)
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            (source / "scripts").mkdir()
            (source / "scripts/getver.sh").write_text("printf '%s\\n' r1-abcdef\n")
            (source / ".config").write_text(
                "# CONFIG_IMAGEOPT is not set\nCONFIG_VERSIONOPT=y\n"
            )
            stamp.stamp_version(source)
            config = validate.read_config(source / ".config")
            self.assertEqual(config["CONFIG_IMAGEOPT"], "y")
            self.assertEqual(config["CONFIG_VERSIONOPT"], "y")

    def test_istore_tar_xz_provider_is_explicitly_selected(self):
        # Generated Kconfig requires PACKAGE_xz-utils when PACKAGE_TAR_XZ is on,
        # including for applications such as iStore that transitively select tar.
        seed = Path(__file__).resolve().parent.parent / "immortalwrt-netcore-n60-pro-honk.config"
        config = validate.read_config(seed)
        self.assertEqual(config["CONFIG_PACKAGE_luci-app-store"], "y")
        self.assertEqual(config["CONFIG_PACKAGE_tar"], "y")
        self.assertEqual(config["CONFIG_PACKAGE_xz-utils"], "y")

    def test_openclash_keeps_ruby_and_yaml_with_yjit_disabled(self):
        seed = Path(__file__).resolve().parent.parent / "immortalwrt-netcore-n60-pro-honk.config"
        config = validate.read_config(seed)
        self.assertEqual(config["CONFIG_PACKAGE_luci-app-openclash"], "y")
        self.assertEqual(config["CONFIG_PACKAGE_ruby"], "y")
        self.assertEqual(config["CONFIG_PACKAGE_ruby-yaml"], "y")
        self.assertEqual(config["CONFIG_RUBY_ENABLE_YJIT"], "n")
        with tempfile.TemporaryDirectory() as directory:
            reenabled = Path(directory) / "firmware.config"
            reenabled.write_text(seed.read_text().replace(
                "# CONFIG_RUBY_ENABLE_YJIT is not set", "CONFIG_RUBY_ENABLE_YJIT=y"
            ))
            with self.assertRaisesRegex(ValueError, "Expected CONFIG_RUBY_ENABLE_YJIT=n"):
                validate.check_config(reenabled, False)

    def test_disabled_proxy_feature_toggle_is_not_a_package(self):
        validate.check_proxy_packages(
            {"CONFIG_PACKAGE_honk": "y", "CONFIG_PACKAGE_luci-app-passwall": "n",
             "CONFIG_PACKAGE_luci-app-passwall_INCLUDE_Haproxy": "y"},
            {"honk", "luci-app-passwall"},
        )

    def test_actual_proxy_packages_are_still_rejected(self):
        for name, mode in (("luci-app-passwall", "y"), ("sing-box", "m")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "Unexpected proxy package"):
                validate.check_proxy_packages({f"CONFIG_PACKAGE_{name}": mode}, {name})


class ArgonRegressionTests(unittest.TestCase):
    def test_manifest_requires_theme_and_translation_without_standalone_settings_package(self):
        with tempfile.TemporaryDirectory() as directory:
            manifest = Path(directory) / "firmware.manifest"
            packages = set(validate.REQUIRED_PACKAGES) - {"luci-app-argon-config"}
            for missing in (None, "luci-theme-argon", "luci-i18n-argon-config-zh-cn"):
                with self.subTest(missing=missing):
                    manifest.write_text("kernel - 6.12.1\n" + "".join(
                        f"{name} - 1\n" for name in sorted(packages - {missing})
                    ))
                    if missing is None:
                        validate.check_manifest(manifest)
                    else:
                        with self.assertRaisesRegex(ValueError, f"missing package: {missing}"):
                            validate.check_manifest(manifest)

    def test_rootfs_requires_argon_settings_and_translation(self):
        with tempfile.TemporaryDirectory() as directory:
            rootfs = Path(directory)
            required_files = {
                "www/luci-static/argon/css/cascade.css": "theme assets are missing",
                "etc/config/argon": "settings file is missing",
                "www/luci-static/resources/view/argon-config.js": "settings file is missing",
                "usr/share/luci/menu.d/luci-app-argon-config.json": "settings file is missing",
                "usr/share/rpcd/acl.d/luci-app-argon-config.json": "settings file is missing",
                "usr/lib/lua/luci/i18n/argon-config.zh-cn.lmo": "Chinese translation is missing",
                "etc/uci-defaults/zz-honk-ui": "Default Argon theme setup is missing",
            }
            for name in required_files:
                path = rootfs / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            validate.check_argon(rootfs)
            for name, error in required_files.items():
                with self.subTest(missing=name):
                    path = rootfs / name
                    path.unlink()
                    try:
                        with self.assertRaisesRegex(ValueError, error):
                            validate.check_argon(rootfs)
                    finally:
                        path.touch()


if __name__ == "__main__":
    unittest.main()
