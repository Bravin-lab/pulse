from utils.formatting import (format_bytes, format_duration, format_ms, format_percent, format_speed,
                              nice_binary_max, nice_ms_max, split_speed)


def test_speed_units():
    assert format_speed(0) == "0 B/s"
    assert format_speed(512) == "512 B/s"
    assert format_speed(1024) == "1.00 KB/s"
    assert format_speed(5.5 * 1024 ** 2) == "5.50 MB/s"
    assert format_speed(2 * 1024 ** 3) == "2.00 GB/s"
    assert format_speed(300 * 1024 ** 3).endswith("GB/s")       # caps at GB/s


def test_unavailable_values_never_fabricated():
    assert format_speed(None) == "—"
    assert format_ms(None) == "—"
    assert format_percent(None) == "—"
    assert split_speed(float("nan")) == ("—", "")


def test_bytes_and_duration():
    assert format_bytes(1536) == "1.50 KB"
    assert format_duration(59) == "59s"
    assert format_duration(3661) == "1h 01m"
    assert format_duration(90000) == "1d 01h"


def test_axis_maxima_are_clean():
    assert nice_binary_max(0) == 16 * 1024
    assert nice_binary_max(3 * 1024 ** 2) == 4 * 1024 ** 2
    assert nice_binary_max(5000 * 1024) == 8 * 1024 ** 2 or nice_binary_max(5000 * 1024) >= 5000 * 1024
    assert nice_ms_max(33) == 40
    assert nice_ms_max(150) == 200
