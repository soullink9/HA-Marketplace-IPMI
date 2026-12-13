"""The board's FRU inventory (Platform Management FRU Information Storage Definition v1.0): who made it, what it is,
its serial number and asset tag.

The FRU starts with an 8-byte common header giving where each area starts (in multiples of 8 bytes). Each area is a
version byte, its length (also in multiples of 8 bytes), a few fixed bytes, then type/length-prefixed fields ending
with C1h.
"""

from dataclasses import dataclass
from typing import Final

from .sdr import decode_id_string

END_OF_FIELDS: Final = 0xC1
HEADER_SIZE: Final = 8
# Where the fields start in each area: chassis (version, length, type), board (version, length, language, 3-byte
# manufacturing date), product (version, length, language)
CHASSIS_FIELDS_AT: Final = 3
BOARD_FIELDS_AT: Final = 6
PRODUCT_FIELDS_AT: Final = 3
# What boards put in fields nobody filled in
PLACEHOLDERS: Final = (
    "to be filled by o.e.m.",
    "default string",
    "not specified",
    "none",
    "n/a",
    "0123456789",
    "123456789",
)


@dataclass(frozen=True, slots=True)
class FruInfo:
    """The fields IPMI shows (None when the FRU doesn't have them, or has a placeholder)."""

    board_manufacturer: str | None = None
    board_product: str | None = None
    board_serial: str | None = None
    product_manufacturer: str | None = None
    product_name: str | None = None
    product_model: str | None = None
    product_serial: str | None = None
    product_asset_tag: str | None = None
    chassis_serial: str | None = None


def real_value(text: str | None) -> str | None:
    """A FRU field, or None if it's empty or one of the placeholders boards ship with."""
    if text is None or not text.strip() or text.strip().lower() in PLACEHOLDERS:
        return None
    return text.strip()


def area_fields(fru: bytes, start: int, first_field: int) -> list[str]:
    """The text fields of the area starting at byte `start` (empty if the area isn't there or is cut short)."""
    if start == 0 or start + 2 > len(fru):
        return []
    end = min(len(fru), start + fru[start + 1] * 8)
    fields: list[str] = []
    position = start + first_field
    while position < end and fru[position] != END_OF_FIELDS:
        type_length = fru[position]
        length = type_length & 0x3F
        fields.append(decode_id_string(type_length, fru[position + 1 : position + 1 + length], fru=True))
        position += 1 + length
    return fields


def area_offsets(header: bytes) -> tuple[int, int, int]:
    """Where the chassis, board and product areas start (0 for an area that isn't there)."""
    if len(header) < HEADER_SIZE or header[0] & 0x0F != 0x01 or sum(header[:HEADER_SIZE]) & 0xFF:
        raise ValueError("not a FRU common header")
    return header[2] * 8, header[3] * 8, header[4] * 8


def parse_fru(fru: bytes) -> FruInfo:
    """The fields IPMI shows from a whole FRU image (or as much of it as covers the areas)."""
    chassis_at, board_at, product_at = area_offsets(fru)
    chassis = area_fields(fru, chassis_at, CHASSIS_FIELDS_AT)  # part number, serial number, custom...
    board = area_fields(fru, board_at, BOARD_FIELDS_AT)  # manufacturer, product, serial, part number, FRU file...
    product = area_fields(fru, product_at, PRODUCT_FIELDS_AT)  # manufacturer, name, model, version, serial, asset tag

    def field(fields: list[str], index: int) -> str | None:
        return real_value(fields[index]) if index < len(fields) else None

    return FruInfo(
        board_manufacturer=field(board, 0),
        board_product=field(board, 1),
        board_serial=field(board, 2),
        product_manufacturer=field(product, 0),
        product_name=field(product, 1),
        product_model=field(product, 2),
        product_serial=field(product, 4),
        product_asset_tag=field(product, 5),
        chassis_serial=field(chassis, 1),
    )
