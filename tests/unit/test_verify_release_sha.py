"""发布校验工具：SHA-256 大小写兼容回归。"""

from tools.verify_release import sha256_matches


def test_sha256_matches_is_case_insensitive():
    lower = "884892029d8a0c612bc3b82eb094cbacde0175bf1f4b6aa694b9fb842f424d15"
    upper = lower.upper()
    assert sha256_matches(lower, upper) is True
    assert sha256_matches(upper, lower) is True


def test_sha256_matches_rejects_missing_or_different():
    value = "a" * 64
    assert sha256_matches(value, "") is False
    assert sha256_matches("", value) is False
    assert sha256_matches(value, "b" * 64) is False
