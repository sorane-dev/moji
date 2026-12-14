"""Keep the notices for the two design references without opening a font."""

FONTS = {
    "NotoSans": "© 2014-2021 Adobe (http://www.adobe.com/).",
    "NotoSerif": "© 2017-2024 Adobe (http://www.adobe.com/).",
}


def notices(root, folder):
    lines = []
    for family, credit in FONTS.items():
        license = (root / "sources/fonts" / (family + "-LICENSE")).read_text(encoding="utf-8-sig")
        if "OPEN FONT LICENSE" not in license.upper():
            raise ValueError("missing Noto CJK license")
        (folder / (family + "CJK-OFL.txt")).write_text(credit + "\n\n" + license)
        lines.append(credit)
    return "\n".join(lines)
