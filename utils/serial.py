import asyncio
import logging
import string
import sys
from typing import TYPE_CHECKING, Callable, Container

if TYPE_CHECKING:
    from _typeshed import SupportsWrite


__all__ = ['SerialError', 'SerialLogger', 'SerialMux']


_logger = logging.getLogger(__name__)

try:
    from .coloredlog import setColoredLogger

    setColoredLogger(_logger)
except ImportError:
    pass


class SerialLogger:
    """Serial port logging stream."""
    stream: 'SupportsWrite[str]'
    "underlying logging stream"
    prefix: str
    "prefix when starting a new line"
    newline: bool
    "`True` if last byte is a newline"
    raw: bool
    "log all messages as raw bytes, useful for debugging but really flooding"

    __slots__ = tuple(__annotations__)

    def __init__(self, buf: 'SupportsWrite[str]' = sys.stderr):
        self.stream = buf
        self.prefix = '-> '
        self.newline = True
        self.raw = False

    def _write_bytes(self, s: bytes):
        if not self.newline:
            # last message must be a str
            self.stream.write('%\n')
        self.stream.write(self.prefix)
        self.stream.write(repr(s))

        self.newline = True
        self.stream.write('\n')

        if hasattr(self.stream, 'flush'):
            self.stream.flush()  # type: ignore

    def _write_str(self, s: bytes):
        for i, m in enumerate(s.splitlines()):
            if i:
                self.stream.write('\n')
            if i or self.newline:
                self.stream.write(self.prefix)
            self.stream.write(m.decode(errors='ignore'))

        self.newline = s[-1] == 0xa
        if self.newline:
            self.stream.write('\n')

        if hasattr(self.stream, 'flush'):
            self.stream.flush()  # type: ignore

    def write(self, s: bytes):
        if not s:
            return 0

        if not self.raw and s[0] in string.printable.encode():
            self._write_str(s)
        else:
            self._write_bytes(s)

        return len(s)


class SerialError(Exception):
    __slots__ = ()


class SerialMux:
    r"""
    Serial port multiplexer.

    This class does not handle timeouts; use :func:`asyncio.timeout`.
    """
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    logger: 'SupportsWrite[bytes] | None'
    no_log: bool

    retry: float | None
    "seconds before starting retransmission"

    _buffer: bytearray

    __slots__ = tuple(__annotations__)

    def __init__(
            self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, /,
            logger: 'SupportsWrite[bytes] | None' = None):
        self.reader = reader
        self.writer = writer
        self.logger = logger
        self.no_log = False
        self.retry = .25

        self._buffer = bytearray()

    def at_eof(self):
        return self.reader.at_eof()

    def clear(self):
        self._buffer.clear()

    def _read(self):
        """Immediately extract inner buffer."""
        if not self._buffer:
            return b''

        ret = bytes(self._buffer)
        self.clear()

        if not self.no_log and self.logger:
            self.logger.write(ret)
        return ret

    async def read(
            self, delimiter: int | Container[int] = 0xa, /,
            nowait: bool = False):
        if self.reader.at_eof():
            raise EOFError

        while True:
            if nowait and not self.reader._buffer:  # type: ignore
                break

            if self.reader.at_eof():
                break

            # StreamReader.read() does not emit real read() call; it simply
            # extracts from its buffer
            s = await self.reader.read(1)
            if not s:
                # EOF read
                break
            c = s[0]

            self._buffer.append(c)

            if c == delimiter if isinstance(delimiter, int) else c in delimiter:
                break
        return self._read()

    async def _wait(
            self,
            target: bytes | bytearray | memoryview | Callable[[bytes], bool],
            delimiter: int | Container[int] = 0xa, /,
            superfluous: int | None = None):
        i = 0
        while True:
            msg = await self.read(delimiter)
            if target(msg) if callable(target) else msg == target:
                return

            if superfluous is not None and i >= superfluous:
                break
            i += 1
        raise SerialError('too many superfluous messages')

    async def wait(
            self,
            target: bytes | bytearray | memoryview | Callable[[bytes], bool],
            delimiter: int | Container[int] = 0xa, /,
            timeout: float | None = None, superfluous: int | None = None):
        """
        Wait for specified message in serial port.

        :param target: target message
        :param superfluous: number of allowed superfluous messages before
            ``target``
        :return: `True` if message was found, `False` if message flooding.
        """
        async with asyncio.timeout(timeout):
            await self._wait(
                target, delimiter, superfluous=superfluous)

    async def wait_char(
            self, char: int = 0xa, /,
            timeout: float | None = None, superfluous: int | None = None):
        """
        Wait for specified message in serial port.

        :param target: target message
        :param superfluous: number of allowed superfluous messages before
            ``target``
        :return: `True` if message was found, `False` if message flooding.
        """
        async with asyncio.timeout(timeout):
            await self._wait(
                lambda x: bool(x) and x[-1] == char, char,
                superfluous=superfluous)

    async def write(self, data: bytes | bytearray | memoryview):
        self.writer.write(data)
