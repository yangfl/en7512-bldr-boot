#!/usr/bin/env python3

"""Load EN7512 initramfs kernel into memory and start it without ever touching flash."""

import asyncio
import logging
import serial
import serial.tools.miniterm
import sys
from typing import TYPE_CHECKING, BinaryIO, Iterable

from utils.cli import open_serial
from utils.tqdm import tqdm
from utils.serial import SerialError, SerialLogger, SerialMux

if TYPE_CHECKING:
    from _typeshed import ReadableBuffer, SupportsWrite
    from utils.tqdm import _SupportsWriteAndFlush


__all__ = ['DeviceError', 'Device']


def xmodem_crc(data: Iterable[int], crc: int = 0):
    """
    Calculate the Cyclic Redundancy Check for a given block of data, can
    also be used to update a CRC.

    >>> crc = xmodem_crc('hello')
    >>> crc = xmodem_crc('world', crc)
    >>> hex(crc)
    '0x4ab3'
    """
    crctable = [
        0x0000, 0x1021, 0x2042, 0x3063, 0x4084, 0x50a5, 0x60c6, 0x70e7,
        0x8108, 0x9129, 0xa14a, 0xb16b, 0xc18c, 0xd1ad, 0xe1ce, 0xf1ef,
        0x1231, 0x0210, 0x3273, 0x2252, 0x52b5, 0x4294, 0x72f7, 0x62d6,
        0x9339, 0x8318, 0xb37b, 0xa35a, 0xd3bd, 0xc39c, 0xf3ff, 0xe3de,
        0x2462, 0x3443, 0x0420, 0x1401, 0x64e6, 0x74c7, 0x44a4, 0x5485,
        0xa56a, 0xb54b, 0x8528, 0x9509, 0xe5ee, 0xf5cf, 0xc5ac, 0xd58d,
        0x3653, 0x2672, 0x1611, 0x0630, 0x76d7, 0x66f6, 0x5695, 0x46b4,
        0xb75b, 0xa77a, 0x9719, 0x8738, 0xf7df, 0xe7fe, 0xd79d, 0xc7bc,
        0x48c4, 0x58e5, 0x6886, 0x78a7, 0x0840, 0x1861, 0x2802, 0x3823,
        0xc9cc, 0xd9ed, 0xe98e, 0xf9af, 0x8948, 0x9969, 0xa90a, 0xb92b,
        0x5af5, 0x4ad4, 0x7ab7, 0x6a96, 0x1a71, 0x0a50, 0x3a33, 0x2a12,
        0xdbfd, 0xcbdc, 0xfbbf, 0xeb9e, 0x9b79, 0x8b58, 0xbb3b, 0xab1a,
        0x6ca6, 0x7c87, 0x4ce4, 0x5cc5, 0x2c22, 0x3c03, 0x0c60, 0x1c41,
        0xedae, 0xfd8f, 0xcdec, 0xddcd, 0xad2a, 0xbd0b, 0x8d68, 0x9d49,
        0x7e97, 0x6eb6, 0x5ed5, 0x4ef4, 0x3e13, 0x2e32, 0x1e51, 0x0e70,
        0xff9f, 0xefbe, 0xdfdd, 0xcffc, 0xbf1b, 0xaf3a, 0x9f59, 0x8f78,
        0x9188, 0x81a9, 0xb1ca, 0xa1eb, 0xd10c, 0xc12d, 0xf14e, 0xe16f,
        0x1080, 0x00a1, 0x30c2, 0x20e3, 0x5004, 0x4025, 0x7046, 0x6067,
        0x83b9, 0x9398, 0xa3fb, 0xb3da, 0xc33d, 0xd31c, 0xe37f, 0xf35e,
        0x02b1, 0x1290, 0x22f3, 0x32d2, 0x4235, 0x5214, 0x6277, 0x7256,
        0xb5ea, 0xa5cb, 0x95a8, 0x8589, 0xf56e, 0xe54f, 0xd52c, 0xc50d,
        0x34e2, 0x24c3, 0x14a0, 0x0481, 0x7466, 0x6447, 0x5424, 0x4405,
        0xa7db, 0xb7fa, 0x8799, 0x97b8, 0xe75f, 0xf77e, 0xc71d, 0xd73c,
        0x26d3, 0x36f2, 0x0691, 0x16b0, 0x6657, 0x7676, 0x4615, 0x5634,
        0xd94c, 0xc96d, 0xf90e, 0xe92f, 0x99c8, 0x89e9, 0xb98a, 0xa9ab,
        0x5844, 0x4865, 0x7806, 0x6827, 0x18c0, 0x08e1, 0x3882, 0x28a3,
        0xcb7d, 0xdb5c, 0xeb3f, 0xfb1e, 0x8bf9, 0x9bd8, 0xabbb, 0xbb9a,
        0x4a75, 0x5a54, 0x6a37, 0x7a16, 0x0af1, 0x1ad0, 0x2ab3, 0x3a92,
        0xfd2e, 0xed0f, 0xdd6c, 0xcd4d, 0xbdaa, 0xad8b, 0x9de8, 0x8dc9,
        0x7c26, 0x6c07, 0x5c64, 0x4c45, 0x3ca2, 0x2c83, 0x1ce0, 0x0cc1,
        0xef1f, 0xff3e, 0xcf5d, 0xdf7c, 0xaf9b, 0xbfba, 0x8fd9, 0x9ff8,
        0x6e17, 0x7e36, 0x4e55, 0x5e74, 0x2e93, 0x3eb2, 0x0ed1, 0x1ef0,
    ]

    for char in data:
        crctbl_idx = ((crc >> 8) ^ char) & 0xff
        crc = ((crc << 8) ^ crctable[crctbl_idx]) & 0xffff
    return crc & 0xffff


class DeviceError(Exception):
    __slots__ = ()


class Device(SerialMux):
    timeout: float | None
    "timeout for frame reading"
    superfluous: int | None
    logbuf: '_SupportsWriteAndFlush[str] | None'
    "logger for instruction messages"

    connected: bool

    __slots__ = tuple(__annotations__)

    def __init__(
            self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
            timeout: float | None = 3., superfluous: int | None = None,
            serbuf: 'SupportsWrite[bytes] | bool' = False):
        super().__init__(
            reader, writer, logger=SerialLogger(sys.stderr)
            if serbuf is True else serbuf if serbuf else None)
        self.timeout = timeout
        self.superfluous = None
        self.logbuf = sys.stderr

        self.connected = False

    async def wait_boot(self):
        """
        Wait for the device to be power on.

        NOTE: This does not stop bldr running. To interrupt bldr procedure,
        use :meth:`Device.connect`.
        """
        if self.connected:
            return

        print(
            'Please power cycle your device.\nWait device (re)booting...',
            file=self.logbuf)
        try:
            await self.wait(
                lambda x: x.endswith(b'BGA IC\r\n'),
                timeout=20 * self.timeout if self.timeout is not None else None,
                superfluous=self.superfluous)
        except (asyncio.TimeoutError, SerialError):
            raise DeviceError('cannot connect to device')

        print('Device is powered on.', file=self.logbuf)
        self.connected = True

    async def connect(self):
        """
        Wait for the device to be power on, and interrupt bldr procedure.
        """
        await self.wait_boot()

        try:
            await self.wait(
                lambda x: x.startswith(b'Press any key in'),
                timeout=self.timeout, superfluous=self.superfluous)
            await self.wait_char(
                b'.'[0], timeout=self.timeout, superfluous=self.superfluous)
        except (asyncio.TimeoutError, SerialError):
            raise DeviceError('cannot detect bldr')
        await self.write(b'1')

        try:
            await self.wait_char(
                b'>'[0], timeout=self.timeout, superfluous=self.superfluous)
        except (asyncio.TimeoutError, SerialError):
            raise DeviceError('cannot interrupt bldr')

    async def wait_ack(self):
        async with asyncio.timeout(self.timeout):
            if self.reader.at_eof():
                raise EOFError

            s = await self.reader.read(1)
            if not s:
                # EOF read
                return False
            c = s[0]

            return c == 6

    async def load(
            self, data: 'ReadableBuffer', base: int = 0x80020000,
            size: int | None = None):
        if size is None:
            size = len(data)  # type: ignore

        await self.write(f'xmdm {base:x} {size:x}\r\n'.encode())
        try:
            await self.wait_char(
                b'C'[0], timeout=self.timeout, superfluous=self.superfluous)
        except (asyncio.TimeoutError, SerialError):
            raise DeviceError('cannot start xmdm')

        if self.logbuf:
            print(f'Send to {base:#x}, length {size:#x}...', file=self.logbuf)

        self.no_log = True
        try:
            view = memoryview(data)
            buffersize = 1024
            n = (size + buffersize - 1) // buffersize
            for i in tqdm(range(n), unit='KiB', file=self.logbuf):
                seq = (i + 1) & 0xff
                nseq = 0xff - seq

                start = buffersize * i
                end = min(start + buffersize, size)
                chunksize = end - start

                chunk = view[start:end]
                pad = b'\x1a' * (buffersize - chunksize)

                crc = xmodem_crc(chunk)
                if pad:
                    crc = xmodem_crc(pad, crc)

                retry = 0
                while True:
                    if self.superfluous is not None and \
                            retry >= self.superfluous:
                        raise DeviceError(
                            f'xmdm transfer failed at seq {i}')

                    await self.write(b'\x02')
                    await self.write(seq.to_bytes())
                    await self.write(nseq.to_bytes())
                    await self.write(chunk)
                    if pad:
                        await self.write(pad)
                    await self.write(crc.to_bytes(2, 'big'))

                    if await self.wait_ack():
                        break

                    print(f'Retry at seq {i}', file=self.logbuf)
                    retry += 1

            await self.write(b'\x04')
            if not await self.wait_ack():
                raise DeviceError('xmdm transfer failed (end)')
        finally:
            self.no_log = False

    async def boot(self, base: int = 0x80020000):
        await self.write(f'jump {base:x}\r\n'.encode())


async def main():
    import argparse

    parser = argparse.ArgumentParser(
        description='Load EN7512 initramfs kernel into memory and start it without ever touching flash.')
    parser.add_argument(
        '-p', '--port', metavar='PATH', dest='ser_path',
        help='serial port to use (default: auto detect)')
    parser.add_argument(
        '--rate', metavar='RATE', dest='bandrate', default=115200, type=int,
        help='serial bandrate (default: 115200)')
    parser.add_argument(
        '--timeout', metavar='TIME', default=3., type=float,
        help='serial communication timeout in second (default: 3)')
    parser.add_argument(
        '--no-terminal', action='store_true',
        help='do not start internal terminal after booted')
    parser.add_argument(
        '--baseaddr', metavar='ADDR', default=0x80020000,
        type=lambda x: int(x, 0),
        help='base address of memory (default: 0x80020000)')
    parser.add_argument(
        '-l', '--load', dest='load_only', action='store_true',
        help='load image only, do not boot')
    parser.add_argument(
        '-f', '--force', action='store_true',
        help='force action, skip all internal checks')
    parser.add_argument(
        '-d', '--debug', action='store_true',
        help='debug')
    parser.add_argument(
        'bootimg', metavar='image.bin', type=argparse.FileType('rb'),
        help='image.bin to use')

    class MyArgs(argparse.Namespace):
        ser_path: str
        bandrate: int
        timeout: float
        no_terminal: bool
        baseaddr: int
        load_only: bool
        force: bool
        debug: bool
        bootimg: BinaryIO

    args = parser.parse_args(namespace=MyArgs())

    logger = logging.getLogger(__name__)

    try:
        from utils.coloredlog import setColoredLogger

        setColoredLogger(logger, args.debug)
    except ImportError:
        pass

    image = args.bootimg.read()

    # open serial
    sers = await open_serial(args.ser_path, args.bandrate, logger)
    if sers is None:
        return 1
    reader, writer, ser = sers

    # device
    dev = Device(reader, writer, args.timeout, None, args.debug)
    del reader, writer
    dev.logbuf = sys.stderr

    try:
        await dev.connect()
        await dev.load(image, args.baseaddr)
        if not args.load_only:
            await dev.boot(args.baseaddr)
    except DeviceError as e:
        print('\nERROR: %s' % e, file=sys.stderr)
        return 2
    except asyncio.TimeoutError:
        print('\nERROR: Timeout', file=sys.stderr)
        return 3
    except serial.SerialException as e:
        print('\nERROR: Serial port error, %s' % e, file=sys.stderr)
        return 4

    del dev
    print('File uploaded.', file=sys.stderr)

    if not args.no_terminal:
        print(
            '\n'
            '============================================\n'
            'Use Ctrl+] to exit, Ctrl+H Ctrl+T shows help\n'
            '++++++++++++++++++++++++++++++++++++++++++++\n', file=sys.stderr)

        term = serial.tools.miniterm.Miniterm(ser, eol='lf')
        term.set_tx_encoding('utf-8')
        term.set_rx_encoding('utf-8')
        term.start()
        term.join()
    return 0


if __name__ == '__main__':
    try:
        exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print('\nERROR: Keyboard interrupt', file=sys.stderr)
        exit(255)
