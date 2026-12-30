"""Zugriff auf die JSON-Schnittstelle (CanApiJson) des Systemgeräts.

Aufbau eines Telegramms (hexadezimal, Big-Endian):
    CM MI MX OXOX OS VSVS VA...
    Befehl, Modulart, Modulnummer, Objektindex, Subindex, Länge, Wert
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import json
import time

import aiohttp

CMD_READ, CMD_READ_OK = 0x01, 0x02
CMD_WRITE, CMD_WRITE_OK = 0x03, 0x04
CMD_ERROR = 0x05
CMD_READ_TEXT, CMD_READ_TEXT_OK = 0x11, 0x12

# Manche Systemgeräte melden ab dem sechsten Telegramm Fehler.
FRAMES_PER_REQUEST = 5
# Der Webserver bedient nur einen Client und braucht Pausen.
REQUEST_GAP = 0.3
TIMEOUT = aiohttp.ClientTimeout(total=15)


class WeishauptError(Exception):
    """Die Heizung antwortet nicht oder nicht wie erwartet."""


class WeishauptAuthError(WeishauptError):
    """Benutzername oder Passwort falsch."""


class WeishauptNameError(WeishauptError):
    """Der Gerätename lässt sich nicht in eine IP-Adresse auflösen."""


@dataclass(frozen=True)
class Address:
    """Adresse eines Registers samt Länge in Byte."""

    mi: int
    mx: int
    ox: int
    sub: int
    size: int
    text: bool = False

    @property
    def hex(self) -> str:
        """Adressteil des Telegramms ohne Befehl und Länge."""
        return f"{self.mi:02x}{self.mx:02x}{self.ox:04x}{self.sub:02x}"


class WeishauptClient:
    """Sendet Anfragen streng nacheinander."""

    def __init__(
        self, session: aiohttp.ClientSession, host: str, username: str, password: str
    ) -> None:
        self._session = session
        self._host = host
        self._auth = aiohttp.BasicAuth(username, password)
        self._lock = asyncio.Lock()
        self._last_request = 0.0
        self._id = 0

    async def _exchange(self, frames: list[str]) -> dict[str, str]:
        """Sendet bis zu fünf Telegramme. Ergebnis: Adresse -> Antworttelegramm."""
        async with self._lock:
            await asyncio.sleep(max(0, self._last_request + REQUEST_GAP - time.monotonic()))
            self._id = self._id % 99999999 + 1
            request_id = f"{self._id:08d}"
            capi = {"NN": len(frames)}
            capi |= {f"N{i:02d}": {"VG": vg} for i, vg in enumerate(frames, 1)}
            try:
                async with self._session.post(
                    f"http://{self._host}/ajax/CanApiJson.json",
                    json={"ID": request_id, "SRC": "DDC", "CAPI": capi},
                    headers={"Referer": f"http://{self._host}/"},
                    auth=self._auth,
                    timeout=TIMEOUT,
                ) as response:
                    if response.status in (401, 403):
                        raise WeishauptAuthError("Benutzername oder Passwort falsch")
                    if response.status != 200:
                        raise WeishauptError(f"HTTP-Status {response.status}")
                    raw = await response.read()
            except aiohttp.ClientConnectorDNSError as err:
                raise WeishauptNameError(f"Name {self._host} ist nicht auflösbar") from err
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                raise WeishauptError(f"Keine Verbindung: {err!r}") from err
            finally:
                self._last_request = time.monotonic()

        try:
            answer = json.loads(raw.decode("latin-1"), strict=False)
            if str(answer["ID"]).zfill(8) != request_id:
                raise WeishauptError("Antwort gehört zu einer anderen Anfrage")
            answers = [
                frame["VG"]
                for key, frame in answer["CAPI"].items()
                if key != "NN" and isinstance(frame, dict)
            ]
            return {vg[2:12].lower(): vg for vg in answers}
        except (ValueError, KeyError, TypeError, AttributeError) as err:
            raise WeishauptError("Unverständliche Antwort") from err

    async def read(self, addresses: list[Address]) -> dict[Address, bytes | str]:
        """Liest Register. Abgelehnte oder defekte Register fehlen im Ergebnis."""
        result: dict[Address, bytes | str] = {}
        for start in range(0, len(addresses), FRAMES_PER_REQUEST):
            batch = addresses[start : start + FRAMES_PER_REQUEST]
            frames = [
                f"{CMD_READ_TEXT if a.text else CMD_READ:02x}{a.hex}{a.size:04x}00" for a in batch
            ]
            try:
                answers = await self._exchange(frames)
            except (WeishauptAuthError, WeishauptNameError):
                raise
            except WeishauptError:
                # Der Webserver lässt gelegentlich eine Anfrage fallen.
                answers = await self._exchange(frames)
            for address in batch:
                value = _parse_answer(address, answers.get(address.hex, ""))
                if value is not None:
                    result[address] = value
        return result

    async def write(self, address: Address, value: bytes) -> None:
        """Schreibt genau ein Register und prüft die Bestätigung."""
        if address.text or len(value) != address.size:
            raise ValueError("Falsche Länge")
        payload = f"{address.hex}{address.size:04x}{value.hex()}"
        answer = (await self._exchange([f"{CMD_WRITE:02x}{payload}"])).get(address.hex, "")
        if answer.lower() != f"{CMD_WRITE_OK:02x}{payload}":
            raise WeishauptError(f"Schreiben nicht bestätigt: {answer or 'keine Antwort'}")


def _parse_answer(address: Address, vg: str) -> bytes | str | None:
    if address.text:
        # Texte stehen im Klartext im Telegramm, die Längenangabe stimmt nicht immer.
        if vg[:2] != f"{CMD_READ_TEXT_OK:02x}":
            return None
        return vg[16:].split("\0", 1)[0].strip()
    if vg[:2] != f"{CMD_READ_OK:02x}":
        return None
    try:
        value = bytes.fromhex(vg[16:])
        return value if len(value) == address.size == int(vg[12:16], 16) else None
    except ValueError:
        return None
