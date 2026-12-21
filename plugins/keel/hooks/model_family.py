import re


def family_of(model):
    text = (model or "").lower()
    found = re.search(r"claude-([a-z0-9-]+)", text)
    if found:
        return next((part for part in found.group(1).split("-") if re.fullmatch(r"[a-z]+", part)), None)
    alias = re.fullmatch(r"([a-z]+)(\[[^\]]*\])?", text)
    return alias.group(1) if alias else None
