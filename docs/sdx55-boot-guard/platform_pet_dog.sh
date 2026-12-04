#! /bin/sh
if [ -e /etc/appstart.sh ]; then
	i=0
	# set bark time 25000ms bite time 29000ms
	devmem 0x17817010 32 0xC7FB5
	devmem 0x17817014 32 0xE7FA9
	# enable watchdog
	devmem 0x17817008 32 0x3
	# reset watchdog
	devmem 0x17817004 32 0x1
	# pet dog about 120s
	# Air5 USB bring-up: opt-in guard; remove flag and reboot to restore OEM policy.
	while [ "$i" -le 120 ] || [ -e /data/air5-usb-debug-guard.enabled ]
	do
		devmem 0x17817004 32 0x1
		if [ -e /data/air5-usb-debug-guard.enabled ]; then
			for air5_pid in $(pidof service_daemon); do
				kill -STOP "$air5_pid" 2>/dev/null
			done
		fi
		sleep 5s
		i=$(($i+5))
	done
fi
