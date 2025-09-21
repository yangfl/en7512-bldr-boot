# EN7512-bldr-boot

* Dependency: `pyserial`, `pyserial-asyncio`, `tqdm` (optional)
* Usage: `./bldrboot.py <image.bin>`

Load EN7512 initramfs kernel into memory and start it without ever touching flash.

## Manual bootstrap procedure

> Copied from https://openwrt.org/inbox/toh/tp-link/archer_vr1200v#installing_openwrt_from_the_bootloader

 1. Download or build the image file `openwrt-econet-en751221-tplink_archer-vr1200v-v2-squashfs-sysupgrade.bin`

 2. Get the length of that file in hex (you'll need this for step 5)

    `printf '%X\n' "$(stat -c%s openwrt-econet-en751221-tplink_archer-vr1200v-v2-squashfs-sysupgrade.bin)"`

 3. Connect to device with xmodem capability, e.g.

    `picocom --send-cmd sx -vv -b 115200 /dev/ttyUSB0`

 4. Switch device on and press a key to stop the bootloader

    ```
    Press any key in 1 secs to enter boot command mode.
    ............
    ```

 5. Type the xmodem receive command (don't press enter yet)

    `xmdm 80020000 <file length hex>`

 6. Copy the filename to your clipboard, you'll need it in a second.

 7. Press enter and then *quickly* start xmodem and send the file, in picocom that is: `ctrl+a` `ctrl+s` `<paste-the-file-name>` `enter`.

    ```
    bldr> xmdm 80002000 786630
    CCCC
    *** file: openwrt-econet-en751221-tplink_archer-vr1200v-v2-squashfs-sysupgrade.bin
    $ sx -vv openwrt-econet-en751221-tplink_archer-vr1200v-v2-squashfs-sysupgrade.bin
    Sending openwrt-econet-en751221-tplink_archer-vr1200v-v2-squashfs-sysupgrade.bin, 61644 blocks: Give your local XMODEM receive command now.
    ```

    Normally you should see it begin counting the bytes as it transfers. If the transfer fails to start, wait 30 seconds to a minute for the bootloader prompt to return and then try steps 5,6,7 again.

 9. Once the transfer has completed successfully,

    - Flashing: type `flash 1c0000 80020000 <file length hex>`
    - Booting: type `jump 80020000`

10. Type `re` or simply restart the device to boot into OpenWRT. If it boots the factory firmware, that just means you need to switch the OS, see below.

## License

GPL-2.0-or-later
