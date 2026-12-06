#!/bin/sh
flag_gpio=104
last_value=2
curren_state="default"
stage2_latch=0
CONF=/data/air5-openwrt/mode.conf
DEBUG_FLAG="/tmp/.usb_debug"
DEBUG_DATA_FLAG="/data/air5-openwrt/.usb_debug"

devmem 0x0F168000 32 0

do_power_led_change() {
	/usr/lib/oppo/DFT/led_dft 0 0x001
	/usr/lib/oppo/DFT/led_dft 1 0x000
}

get_mode() {
	MODE=dual_lun
	[ -r "$CONF" ] && . "$CONF"
	if [ -e "$DEBUG_FLAG" ] || [ -e "$DEBUG_DATA_FLAG" ]; then
		MODE=debug
	fi
	echo "$MODE"
}

[ -e "/sys/class/gpio/gpio${flag_gpio}/value" ] || {
	echo "$flag_gpio" >/sys/class/gpio/export
	echo in >"/sys/class/gpio/gpio${flag_gpio}/direction"
}

while :; do
	gpio_value=$(cat "/sys/class/gpio/gpio${flag_gpio}/value" 2>/dev/null || echo 0)
	mode=$(get_mode)

	if [ "$mode" = "debug" ]; then
		if [ "$curren_state" != "debug" ]; then
			/usr/bin/usb_func_switch debug
			curren_state="debug"
			stage2_latch=0
			last_value="$gpio_value"
		fi
		sleep 3
		continue
	fi

	if [ "$gpio_value" = "1" ]; then
		stage2_latch=1
		if [ "$curren_state" != "udisk" ]; then
			/usr/bin/usb_func_switch udisk
			curren_state="udisk"
			do_power_led_change
		fi
		last_value=1
	else
		if [ "$stage2_latch" = "1" ]; then
			# Keep F000 + gpio92=1 active for OpenWrt AIR5ROOT after U-Boot Stage 2
			last_value=0
		elif [ "$last_value" != "0" ]; then
			/usr/bin/usb_func_switch debug
			curren_state="debug"
			last_value=0
		fi
	fi
	sleep 3
done
