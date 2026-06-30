"""written_volume_uL: the numeric uL each dispenser's protocol actually writes.

This is the single source of truth for 'what volume is really dispensed', used by
iMETA + deviation reporting so they can never diverge from the protocol CSV.
"""
from __future__ import annotations

import pytest

from iplaid.dispensers import get_dispenser


def test_echo_written_volume_mirrors_protocol_nL_precision():
    echo = get_dispenser("echo")
    # Echo protocol writes v*1000 as %.1f nL; 2.5 nL-grid volumes are exact.
    assert echo.written_volume_uL(0.0075) == pytest.approx(0.0075)   # 7.5 nL
    assert echo.written_volume_uL(0.0200) == pytest.approx(0.0200)   # 20 nL
    assert echo.written_volume_uL(0.0675) == pytest.approx(0.0675)   # 67.5 nL
    # A sub-0.1 nL wobble collapses to the %.1f nL the protocol writes.
    assert echo.written_volume_uL(0.0075004) == pytest.approx(0.0075)


def test_idot_written_volume_mirrors_2dp_uL_protocol_precision():
    idot = get_dispenser("idot")
    # iDOT protocol writes %05.2f uL (0.01 uL grid).
    assert idot.written_volume_uL(0.04) == pytest.approx(0.04)
    assert idot.written_volume_uL(0.012) == pytest.approx(0.01)   # 0.012 -> "0.01"
    assert idot.written_volume_uL(0.0234) == pytest.approx(0.02)


def test_echo_written_volume_differs_from_idot_for_nL_scale():
    # The whole bug in one assertion: 7.5 nL is 0.0075 on Echo, but the iDOT
    # formatter would have rounded it to 0.01 (10 nL). They must differ.
    echo = get_dispenser("echo")
    idot = get_dispenser("idot")
    assert echo.written_volume_uL(0.0075) != idot.written_volume_uL(0.0075)
