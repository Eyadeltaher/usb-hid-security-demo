"""Unit tests for detection.engine.correlation.

Uses temporary fake sysfs trees - no real USB hardware or /sys access.
"""

import tempfile
import unittest
from pathlib import Path

from detection.engine.correlation import (
    SYSFS_INPUT_DIR,
    correlate_input_device,
    resolve_usb_parent,
)


class FakeSysfsMixin:
    """Builds fake sysfs trees under a temporary directory."""

    def setUp(self):
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def make_usb_tree(self):
        """Fake USB device with an input node below it.

        Layout mirrors real sysfs (colons replaced with dots because
        Windows forbids ``:`` in directory names - irrelevant to the
        parent-walk logic under test)::

            <root>/devices/pci0000.00/usb1/1-2/{idVendor,idProduct}
                └── 1-2.1.0/input/input5/event5

        Returns ``(usb_device_dir, sysfs_input_dir)`` where
        *sysfs_input_dir* plays the role of ``/sys/class/input`` (it
        contains the ``event5`` entry).
        """
        usb_device = self.root / "devices" / "pci0000.00" / "usb1" / "1-2"
        event_dir = usb_device / "1-2.1.0" / "input" / "input5" / "event5"
        event_dir.mkdir(parents=True)
        (usb_device / "idVendor").write_text("2341\n", encoding="utf-8")
        (usb_device / "idProduct").write_text("8037\n", encoding="utf-8")
        return usb_device, event_dir.parent

    def make_virtual_tree(self):
        """Fake non-USB (uinput/virtual) input node: no idVendor anywhere."""
        event_dir = self.root / "devices" / "virtual" / "input" / "input3" / "event3"
        event_dir.mkdir(parents=True)
        return event_dir.parent


class ResolveUsbParentTests(FakeSysfsMixin, unittest.TestCase):

    def test_default_sysfs_input_dir(self):
        self.assertEqual(SYSFS_INPUT_DIR, "/sys/class/input")

    def test_resolves_usb_parent(self):
        usb_device, sysfs_input_dir = self.make_usb_tree()
        resolved = resolve_usb_parent("/dev/input/event5", sysfs_input_dir=sysfs_input_dir)
        self.assertIsInstance(resolved, str)
        self.assertEqual(Path(resolved), usb_device.resolve())

    def test_returns_none_for_missing_event_node(self):
        _, sysfs_input_dir = self.make_usb_tree()
        self.assertIsNone(resolve_usb_parent("/dev/input/event99", sysfs_input_dir=sysfs_input_dir))

    def test_returns_none_for_missing_sysfs_root(self):
        self.assertIsNone(
            resolve_usb_parent("/dev/input/event5", sysfs_input_dir=self.root / "does-not-exist")
        )

    def test_returns_none_for_empty_or_invalid_path(self):
        _, sysfs_input_dir = self.make_usb_tree()
        self.assertIsNone(resolve_usb_parent("", sysfs_input_dir=sysfs_input_dir))
        self.assertIsNone(resolve_usb_parent(None, sysfs_input_dir=sysfs_input_dir))

    def test_returns_none_for_non_usb_input_device(self):
        sysfs_input_dir = self.make_virtual_tree()
        self.assertIsNone(resolve_usb_parent("/dev/input/event3", sysfs_input_dir=sysfs_input_dir))

    def test_default_root_without_real_sysfs_returns_none(self):
        # No /sys on the test machine (or no such node): must not raise.
        self.assertIsNone(resolve_usb_parent("/dev/input/event0"))


class CorrelateInputDeviceTests(FakeSysfsMixin, unittest.TestCase):

    def test_matches_connected_device_by_exact_path(self):
        usb_device, sysfs_input_dir = self.make_usb_tree()
        connected = [str(usb_device.resolve())]
        match = correlate_input_device("/dev/input/event5", connected, sysfs_input_dir=sysfs_input_dir)
        self.assertEqual(match, str(usb_device.resolve()))

    def test_returns_none_when_parent_not_connected(self):
        _, sysfs_input_dir = self.make_usb_tree()
        match = correlate_input_device(
            "/dev/input/event5", ["/sys/devices/other/usb2/2-1"],
            sysfs_input_dir=sysfs_input_dir,
        )
        self.assertIsNone(match)

    def test_returns_none_for_non_usb_input(self):
        sysfs_input_dir = self.make_virtual_tree()
        match = correlate_input_device(
            "/dev/input/event5", ["/sys/devices/pci/usb1/1-2"],
            sysfs_input_dir=sysfs_input_dir,
        )
        self.assertIsNone(match)

    def test_same_vid_pid_different_path_does_not_match(self):
        # Two identical devices on different ports: exact path only.
        usb_device, sysfs_input_dir = self.make_usb_tree()
        other_path = "/sys/devices/pci0000:00/0000:00:14.0/usb1/1-3"
        match = correlate_input_device(
            "/dev/input/event5", [other_path], sysfs_input_dir=sysfs_input_dir
        )
        self.assertIsNone(match)
        self.assertNotEqual(str(usb_device.resolve()), other_path)

    def test_accepts_empty_connected_list(self):
        _, sysfs_input_dir = self.make_usb_tree()
        self.assertIsNone(
            correlate_input_device("/dev/input/event5", [], sysfs_input_dir=sysfs_input_dir)
        )
        self.assertIsNone(
            correlate_input_device("/dev/input/event5", None, sysfs_input_dir=sysfs_input_dir)
        )


if __name__ == "__main__":
    unittest.main()
