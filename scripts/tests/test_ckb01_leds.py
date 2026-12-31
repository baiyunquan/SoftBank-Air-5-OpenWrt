#!/usr/bin/env python3
"""LED policy regressions: unusable cells, unknown signal and old DT labels."""
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / 'devices/oppo_ckb01/files/lib/functions/ckb01-leds.sh'


def shell(code):
    return subprocess.run(['sh', '-c', '. ' + shlex.quote(str(LIB)) + '\n' + code],
                          text=True, capture_output=True, check=True).stdout.strip()


class LedPolicyTests(unittest.TestCase):
    def test_unregistered_strong_cell_does_not_light_any_signal_bar(self):
        for registration in ('unknown', 'not-registered', 'not-registered-searching', 'registration-denied'):
            with self.subTest(registration=registration):
                self.assertEqual(shell(f'ckb01_led_signal {registration} lte -75'), '0 red')

    def test_unknown_and_modem_sentinel_values_are_not_signal(self):
        for value in ('unknown', 'n/a', '0', '-32768', '32767', '-157', '-29', ''):
            with self.subTest(value=value):
                self.assertEqual(shell('ckb01_led_signal registered nr ' + shlex.quote(value)), '0 red')

    def test_registered_lte_and_nr_use_rsrp_thresholds(self):
        for rsrp, bars in ((-156, 1), (-111, 1), (-110, 2), (-96, 2), (-95, 3), (-60, 3)):
            for technology, color in (('lte', 'green'), ('nr', 'blue')):
                with self.subTest(rsrp=rsrp, technology=technology):
                    self.assertEqual(shell(f'ckb01_led_signal registered {technology} {rsrp}'), f'{bars} {color}')

    def test_qmicli_unavailable_nr_does_not_overwrite_lte(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'signal'
            p.write_text("LTE:\n\tRSRP: '-116 dBm'\n5G:\n\tRSRP: 'n/a'\n\tSNR: 'n/a'\n")
            self.assertEqual(shell('ckb01_led_parse_signal ' + shlex.quote(str(p))), 'lte -116')
            p.write_text("LTE:\n\tRSRP: '-103 dBm'\n5G:\n\tRSRP: '-85 dBm'\n")
            self.assertEqual(shell('ckb01_led_parse_signal ' + shlex.quote(str(p))), 'lte -103\nnr -85')

    def test_sim_communication_is_independent_of_registration(self):
        commands = shell('ckb01_led_set() { echo "$1=$2"; }; ckb01_led_render 0 red 1 1 1 0').splitlines()
        self.assertIn('sim_green=1', commands)
        self.assertIn('sim_red=0', commands)
        self.assertIn('mobile_red=1', commands)
        for bar in ('signal1', 'signal2', 'signal3'):
            self.assertIn(bar + '=0', commands)

    def test_failed_transport_indicates_red_sim_without_disrupting_lan_wifi(self):
        commands = shell('ckb01_led_set() { echo "$1=$2"; }; ckb01_led_render 0 red 0 1 1 0').splitlines()
        for expected in ('sim_green=0', 'sim_red=1', 'status=1', 'wifi=1'):
            self.assertIn(expected, commands)

    def test_old_status_label_is_mobile_and_true_status_uses_gpio16(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('green:status', 'red:status'):
                d = root / 'class/leds' / name
                d.mkdir(parents=True)
                (d / 'brightness').touch()
            chip = root / 'class/gpio/gpiochip512'
            chip.mkdir(parents=True)
            (chip / 'base').write_text('512\n')
            (chip / 'label').write_text('1000000.pinctrl\n')
            gpio = root / 'class/gpio/gpio528'
            gpio.mkdir()
            (gpio / 'value').touch()
            result = shell('led_sys=' + shlex.quote(tmp) + '; ckb01_led_path mobile_green; ckb01_led_path status')
            self.assertEqual(result.splitlines(), [str(root/'class/leds/green:status/brightness'), str(gpio/'value')])

    def test_upstream_indicator_led_names_and_legacy_signal_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('green:mobile', 'blue:indicator-1', 'blue:indicator-2', 'blue:indicator-3', 'red:indicator'):
                d = root / 'class/leds' / name
                d.mkdir(parents=True)
                (d / 'brightness').touch()
            result = shell(
                'led_sys=' + shlex.quote(tmp) +
                '; ckb01_led_path signal1; ckb01_led_path signal2; ckb01_led_path signal3; ckb01_led_path signal_red'
            )
            self.assertEqual(
                result.splitlines(),
                [
                    str(root / 'class/leds/blue:indicator-1/brightness'),
                    str(root / 'class/leds/blue:indicator-2/brightness'),
                    str(root / 'class/leds/blue:indicator-3/brightness'),
                    str(root / 'class/leds/red:indicator/brightness'),
                ],
            )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('green:mobile', 'blue:signal1', 'red:signal'):
                d = root / 'class/leds' / name
                d.mkdir(parents=True)
                (d / 'brightness').touch()
            result = shell('led_sys=' + shlex.quote(tmp) + '; ckb01_led_path signal1; ckb01_led_path signal_red')
            self.assertEqual(
                result.splitlines(),
                [
                    str(root / 'class/leds/blue:signal1/brightness'),
                    str(root / 'class/leds/red:signal/brightness'),
                ],
            )


if __name__ == '__main__':
    unittest.main()
