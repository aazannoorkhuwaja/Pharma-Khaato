"""Code 128 (code set B) encoder checked against the published symbol table."""
import pytest

from core.code128 import encode

# ISO/IEC 15417 symbol widths (bar, space, bar, space, bar, space), values 0-106.
# Kept here independently of the encoder so the test checks the encoder, not itself.
PUBLISHED = (
    "212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 "
    "221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 "
    "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 "
    "212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 "
    "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 "
    "231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
    "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 "
    "112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
    "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 "
    "214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 "
    "114131 311141 411131 211412 211214 211232 2331112"
).split()
START_B = 104
STOP = 106


def _widths(value):
    return [int(ch) for ch in PUBLISHED[value]]


def _expected(text):
    values = [ord(ch) - 32 for ch in text]
    check = (START_B + sum(pos * v for pos, v in enumerate(values, start=1))) % 103
    widths = _widths(START_B)
    for v in values:
        widths += _widths(v)
    return check, widths + _widths(check) + _widths(STOP)


def test_published_table_is_well_formed():
    assert len(PUBLISHED) == 107
    assert all(sum(_widths(v)) == 11 for v in range(106))
    assert sum(_widths(STOP)) == 13


def test_known_vector():
    check, widths = _expected("PK00000001")
    # By hand: 104 + 1*48 + 2*43 + (3+...+9)*16 + 10*17 = 1080; 1080 mod 103 = 50.
    assert check == 50
    assert encode("PK00000001") == widths
    # The check symbol sits just before the 7-element stop pattern.
    assert encode("PK00000001")[-13:-7] == _widths(50)


@pytest.mark.parametrize("value", ["PK00000001", "A", "BC1", "8964000123457", "x y~!"])
def test_total_modules(value):
    result = encode(value)
    assert sum(result) == 11 * (len(value) + 3) + 2
    assert result == _expected(value)[1]
    assert len(result) == 6 * (len(value) + 2) + 7  # bars and spaces alternate, ending on a bar


@pytest.mark.parametrize("value", ["Panadol ü", "پیناڈول", "TAB\t1", "café", "\x7f"])
def test_rejects_non_ascii(value):
    with pytest.raises(ValueError, match="Barcode can use only English letters, digits and common symbols."):
        encode(value)


@pytest.mark.parametrize("value", ["", None])
def test_rejects_empty(value):
    with pytest.raises(ValueError, match="Barcode can use only English letters, digits and common symbols."):
        encode(value)
