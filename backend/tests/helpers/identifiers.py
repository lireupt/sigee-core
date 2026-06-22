from __future__ import annotations


def valid_nif(seed: int = 0) -> str:
    base_number = seed % 10_000_000
    first_eight = f"5{base_number:07d}"
    total = sum(int(digit) * weight for digit, weight in zip(first_eight, range(9, 1, -1)))
    check_digit = 11 - (total % 11)
    if check_digit >= 10:
        check_digit = 0
    return f"{first_eight}{check_digit}"
