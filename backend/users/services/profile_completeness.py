def required_fields_for_activation() -> tuple[str, ...]:
    return (
        "nif",
        "legal_name",
        "company_email",
        "contact_name",
        "contact_email",
    )


def get_missing_fields(profile) -> list[str]:
    missing = []

    for field in required_fields_for_activation():
        value = getattr(profile, field, None)
        if value is None or str(value).strip() == "":
            missing.append(field)

    phone_values = (
        getattr(profile, "phone", None),
        getattr(profile, "mobile", None),
        getattr(profile, "contact_mobile", None),
    )
    if not any(value and str(value).strip() for value in phone_values):
        missing.extend(["phone", "mobile", "contact_mobile"])

    return missing
