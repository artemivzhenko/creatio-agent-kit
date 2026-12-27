"""Select a guide or one of its sections."""

import re


def headings(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if line.startswith("## "))


def find_section(text: str, section: str) -> str:
    key = section.strip().lower().rstrip(".")
    level = "###" if re.fullmatch(r"\d+\.\d+", key) else "##"  # "3.8" is one sub-section; "3" or words a section
    chunks = re.split(rf"(?m)^(?={level} )", text)
    for chunk in chunks:
        heading = chunk.split("\n", 1)[0].lower()
        if heading.startswith(f"{level} ") and (heading.startswith(f"{level} {key}.") or heading.startswith(f"{level} {key} ") or key in heading):
            return chunk.strip()
    return ""
