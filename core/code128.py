"""Pure-Python Code 128 encoder (code set B only).

Code set B covers printable ASCII 32-126, which is every barcode the shop
assigns itself (``PK00000001``) and nearly every supplier barcode. Values with
anything else (Urdu, accented letters, tabs) are refused so a label never
carries a bar pattern a scanner cannot read back.
"""

INVALID_MESSAGE = "Barcode can use only English letters, digits and common symbols."

# Element widths for symbol values 0-106: bar, space, bar, space, bar, space
# (the stop symbol adds a final 2-module bar). Each symbol is 11 modules wide.
_PATTERNS = (
    "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
    "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
    "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
    "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
    "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
    "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
    "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
    "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
    "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
    "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
    "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
)
_START_B = 104
_STOP = 106


def _symbol(value: int) -> list[int]:
    return [int(width) for width in _PATTERNS[value]]


def validate(value) -> str:
    """Return ``value`` if it can be printed as Code 128 B, else raise ``ValueError``."""
    if not isinstance(value, str) or not value or any(not 32 <= ord(ch) <= 126 for ch in value):
        raise ValueError(INVALID_MESSAGE)
    return value


def encode(value: str) -> list[int]:
    """Module widths (alternating bar/space, starting with a bar) for ``value``.

    Includes the start B symbol, the mod-103 check symbol and the stop symbol;
    quiet zones are left to the renderer.
    """
    data = [ord(ch) - 32 for ch in validate(value)]
    check = (_START_B + sum(position * symbol for position, symbol in enumerate(data, start=1))) % 103
    widths = _symbol(_START_B)
    for symbol in data:
        widths.extend(_symbol(symbol))
    widths.extend(_symbol(check))
    widths.extend(_symbol(_STOP))
    return widths
