"""Signals that ask a person to review a payment. They never change the score or the decision."""

REVIEW_CATEGORY_FIELDS = ("id_31", "DeviceInfo", "id_33", "id_30", "card1")


def new_category_reasons(frame, feature_builder) -> tuple[str, ...]:
    """Name the fields whose value the model never saw in training."""
    reasons = []
    for field in REVIEW_CATEGORY_FIELDS:
        if field not in frame or not frame[field].notna().iat[0]:
            continue
        value = frame[field].iat[0]
        if isinstance(value, str) and not value.strip():
            continue
        maps = feature_builder.freq_maps if field == "card1" else feature_builder.cat_maps
        known = maps.get(field)
        if known and value not in known:
            reasons.append(f"NEW_CATEGORY:{field}={value}")
    return tuple(reasons)
