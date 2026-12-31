"""Validate the upstream-aligned 2-patch Linux 6.18 MHI backport for OPPO CKB01."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / 'patches/tree/ckb01/0003-generic-backport-oppo-ckb01-mhi.patch'


def inner_patch_text():
    outer = PATCH.read_text()
    return '\n'.join(
        line[1:] for line in outer.splitlines()
        if line.startswith('+') and not line.startswith('+++')
    )


class UpstreamMhiBackport(unittest.TestCase):
    def test_backport_places_two_clean_generic_618_patches(self):
        text = PATCH.read_text()
        self.assertIn(
            'target/linux/generic/backport-6.18/937-01-v7.4-bus-mhi-host-Support-platform-managed-recovery.patch',
            text,
        )
        self.assertIn(
            'target/linux/generic/backport-6.18/937-02-v7.4-bus-mhi-host-pci_generic-Add-OPPO-CKB01-SDX55-support.patch',
            text,
        )
        self.assertNotIn('AI assistance:', text)
        self.assertNotIn('ckb01_diag', text)
        self.assertNotIn('ckb01_poll', text)

    def test_platform_managed_recovery_guards_startup_syserr_and_soc_reset(self):
        inner = inner_patch_text()
        self.assertRegex(
            inner,
            r'(?s)if \(state == MHI_STATE_SYS_ERR\) \{.*?platform_managed_recovery.*?goto error_exit;.*?mhi_set_mhi_state\(mhi_cntrl, MHI_STATE_RESET\)',
        )
        for token in (
            'bool platform_managed_recovery;',
            'mhi_dev_is_visible',
            '&dev_attr_soc_reset.attr',
            'pci_clear_master(pdev);',
            'disable_work_sync(&mhi_pdev->recovery_work);',
            'PCI_ERS_RESULT_DISCONNECT',
        ):
            self.assertIn(token, inner)

    def test_ckb01_override_uses_six_ring_qcom_v2_and_strict_of_plus_pci_match(self):
        inner = inner_patch_text()
        for token in (
            '.name = "oppo-ckb01"',
            '.config = &modem_qcom_v2_mhiv_config',
            '.mru_default = 16384',
            '.no_m3 = true',
            '.platform_managed_recovery = true',
            'PCI_DEVICE_SUB(PCI_VENDOR_ID_QCOM, 0x0306, PCI_VENDOR_ID_QCOM, 0x010c)',
            '.compatible = "oppo,ckb01"',
            'mhi_pci_of_overrides',
            'of_machine_is_compatible(of_id->compatible)',
            'pci_match_id(override->ids, pdev)',
        ):
            self.assertIn(token, inner)


if __name__ == '__main__':
    unittest.main()
