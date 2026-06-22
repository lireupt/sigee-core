import os
import requests

from django.core.exceptions import ValidationError


def normalize_portuguese_nif(value: str) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def is_valid_portuguese_nif(value: str) -> bool:
    nif = normalize_portuguese_nif(value)
    if len(nif) != 9 or nif == nif[0] * 9:
        return False
    check_digit = int(nif[-1])
    total = sum(int(digit) * weight for digit, weight in zip(nif[:8], range(9, 1, -1)))
    remainder = total % 11
    expected = 0 if remainder < 2 else 11 - remainder
    return check_digit == expected


def validate_portuguese_nif(value: str) -> str:
    nif = normalize_portuguese_nif(value)
    if not is_valid_portuguese_nif(nif):
        raise ValidationError("O NIF deve ser um NIF português válido com 9 dígitos.")
    return nif


def validar_nif_empresa(nif: str) -> dict | None:
    nif = normalize_portuguese_nif(nif)
    if not is_valid_portuguese_nif(nif):
        return None
    token = os.getenv("NIF_API_TOKEN")
    headers = {
        "Authorization": f"Token {token}" if token else "",
        "Accept": "application/json",
    }

    url = f"https://api.nif.pt/{nif}"
    try:
        response = requests.get(url, headers=headers, timeout=5)
    except requests.RequestException:
        return None

    if response.status_code == 200:
        data = response.json()
        if data["valid"] and data["type"] == "company":
            return {
                "nome": data["name"],
                "atividade": data.get("cae"),
                "ativo": data["status"] == "active"
            }
    return None
