#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Mapping: OEM IPQ DT gpio_led_0..10 plus decrypted ledmng.json.

ckb01_led_mapping() {
	case "$1" in
		wifi) echo 'green:wlan 3' ;;
		sim_red) echo 'red:sim 11' ;;
		sim_green) echo 'green:sim 14' ;;
		status) echo 'green:status 16' ;;
		mobile_red) echo 'red:mobile 42' ;;
		mobile_green) echo 'green:mobile 43' ;;
		mobile_blue) echo 'blue:mobile 18' ;;
		signal1) echo 'blue:indicator-1 0 blue:signal1' ;;
		signal2) echo 'blue:indicator-2 19 blue:signal2' ;;
		signal3) echo 'blue:indicator-3 20 blue:signal3' ;;
		signal_red) echo 'red:indicator 51 red:signal' ;;
		*) return 1 ;;
	esac
}

ckb01_led_path() {
	local role="$1" name pin legacy chip base number
	set -- $(ckb01_led_mapping "$role")
	[ "$#" -ge 2 ] || return 1
	name=$1; pin=$2; legacy=${3:-}
	# Old DT erroneously names the mobile LEDs as status. Presence of the
	# corrected mobile node distinguishes the two layouts without guessing.
	if [ ! -d "$led_sys/class/leds/green:mobile" ]; then
		case "$role" in
			mobile_red) name=red:status ;;
			mobile_green) name=green:status ;;
			status) name= ;;
		esac
	fi
	if [ -n "$name" ] && [ -w "$led_sys/class/leds/$name/brightness" ]; then
		printf '%s\n' "$led_sys/class/leds/$name/brightness"
		return 0
	fi
	if [ -n "$legacy" ] && [ -w "$led_sys/class/leds/$legacy/brightness" ]; then
		printf '%s\n' "$led_sys/class/leds/$legacy/brightness"
		return 0
	fi
	# Compatibility with an already booted kernel: no fixed global GPIO base,
	# no arbitrary GPIO argument, and no access to unlisted control pins.
	for chip in "$led_sys"/class/gpio/gpiochip*; do
		[ "$(cat "$chip/label" 2>/dev/null)" = 1000000.pinctrl ] || continue
		base=$(cat "$chip/base")
		case "$base" in ''|*[!0-9]*) return 1 ;; esac
		number=$((base + pin))
		if [ ! -d "$led_sys/class/gpio/gpio$number" ]; then
			printf '%s\n' "$number" >"$led_sys/class/gpio/export" || return 1
		fi
		printf '%s\n' "$led_sys/class/gpio/gpio$number/value"
		return 0
	done
	return 1
}

ckb01_led_set() {
	local role="$1" value="$2" path dir current
	case "$value" in 0|1) ;; *) return 1 ;; esac
	path=$(ckb01_led_path "$role") || return 1
	dir=${path%/*}
	if [ -w "$dir/trigger" ]; then
		case "$(cat "$dir/trigger")" in *'[none]'*) ;; *) echo none >"$dir/trigger" ;; esac
	elif [ "$(cat "$dir/direction" 2>/dev/null)" != out ]; then
		# Set direction and initial output atomically to avoid a bright pulse.
		if [ "$value" = 1 ]; then echo high >"$dir/direction"; else echo low >"$dir/direction"; fi
	fi
	current=$(cat "$path" 2>/dev/null)
	[ "$current" = "$value" ] || printf '%s\n' "$value" >"$path"
}

ckb01_led_signal() {
	# Output: bars mobile. Require usable registration, not a scanned cell.
	local registered="$1" technology="$2" rsrp="$3" bars=0
	if [ "$registered" != registered ]; then echo '0 red'; return; fi
	case "$rsrp" in -[0-9]|-[0-9][0-9]|-[0-9][0-9][0-9]) ;; *) echo '0 red'; return ;; esac
	if [ "$rsrp" -lt -156 ] || [ "$rsrp" -gt -30 ]; then echo '0 red'; return; fi
	case "$technology" in lte|nr) ;; *) echo '0 red'; return ;; esac
	bars=1
	[ "$rsrp" -lt -110 ] || bars=2
	[ "$rsrp" -lt -95 ] || bars=3
	[ "$technology" = nr ] && echo "$bars blue" || echo "$bars green"
}

ckb01_led_parse_signal() {
	# qmicli emits separate LTE / 5G sections. Invalid NR readings never
	# override valid LTE data and never become a fabricated NR connection.
	awk '
		/^LTE:/ { section="lte" }
		/^5G:|^5G NR:|^NR5G:/ { section="nr" }
		/^[A-Z][A-Za-z0-9 ]*:/ && !/^LTE:|^5G:|^5G NR:|^NR5G:/ { section="" }
		/RSRP:/ && (section=="lte" || section=="nr") {
			v=$2; gsub(/[^0-9-]/,"",v)
			if (v ~ /^-[0-9]+$/ && v+0>=-156 && v+0<=-30) print section, v
		}' "$1"
}

ckb01_led_render() {
	local bars="$1" mobile="$2" comm="$3" lan="$4" wifi="$5" blink="$6"
	ckb01_led_set mobile_red "$([ "$mobile" = red ] && echo 1 || echo 0)"
	ckb01_led_set mobile_green "$([ "$mobile" = green ] && echo 1 || echo 0)"
	ckb01_led_set mobile_blue "$([ "$mobile" = blue ] && echo 1 || echo 0)"
	ckb01_led_set signal1 "$([ "$bars" -ge 1 ] && echo 1 || echo 0)"
	ckb01_led_set signal2 "$([ "$bars" -ge 2 ] && echo 1 || echo 0)"
	ckb01_led_set signal3 "$([ "$bars" -ge 3 ] && echo 1 || echo 0)"
	ckb01_led_set signal_red 0
	ckb01_led_set sim_green "$comm"
	ckb01_led_set sim_red "$((1 - comm))"
	if [ "$lan" = 1 ]; then ckb01_led_set status 1; else ckb01_led_set status "$blink"; fi
	ckb01_led_set wifi "$wifi"
}
