"""Comprehensive validation, security, canonical parity, WCAG contrast,
and packaging tests for the official Paymos XWiki Macro Extension
(`io.paymos:xwiki-macro-paymos`).
"""

from __future__ import annotations

import ast
import hashlib
import pathlib
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

import pytest

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parent.parent
XAR_DIR = PLUGIN_ROOT / "src" / "main" / "resources"
DIST_XAR = PLUGIN_ROOT / "dist" / "xwiki-macro-paymos-1.0.0.xar"

sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))
import build_xar  # noqa: E402

# ---------------------------------------------------------------------------
# Canonical Paymos product facts (product-facts.md & FiatCurrencyMinorUnits)
# ---------------------------------------------------------------------------

CANONICAL_FIAT_0 = {"JPY", "KRW", "VND", "CLP"}
CANONICAL_FIAT_3 = {"BHD", "KWD"}
CANONICAL_FIAT_2 = {
    "USD", "EUR", "GBP", "CHF", "CAD", "AUD", "NZD",
    "PLN", "CZK", "DKK", "SEK", "NOK", "HUF",
    "RUB", "UAH", "GEL",
    "CNY", "HKD", "INR", "IDR", "MYR", "PHP", "THB", "PKR", "SGD",
    "BRL", "MXN", "ARS",
    "TRY", "AED", "ILS", "NGN", "ZAR",
    "BDT", "BMD", "LKR", "MMK", "SAR", "TWD",
}
CANONICAL_FIAT = CANONICAL_FIAT_0 | CANONICAL_FIAT_3 | CANONICAL_FIAT_2

CANONICAL_STABLECOINS = {"USDT", "USDC", "USD1", "DAI"}
CANONICAL_GOLD_ASSETS = {"XAUT"}
CANONICAL_CRYPTO_ASSETS = CANONICAL_STABLECOINS | CANONICAL_GOLD_ASSETS

CANONICAL_NETWORKS = {
    "TRC20", "ERC20", "BEP20", "POLYGON", "ARBITRUM", "OPTIMISM",
    "BASE", "TON", "AVAX", "SOL", "NEAR", "SUI", "PLASMA",
}

CANONICAL_TOKEN_NETWORKS = {
    "USDT": {"TRC20", "ERC20", "BEP20", "POLYGON", "ARBITRUM", "OPTIMISM", "TON", "AVAX", "SOL", "NEAR", "PLASMA"},
    "USDC": {"ERC20", "BEP20", "POLYGON", "ARBITRUM", "OPTIMISM", "BASE", "AVAX", "SOL", "NEAR", "SUI"},
    "USD1": {"ERC20", "SOL"},
    "DAI": {"ERC20"},
    "XAUT": {"ERC20"},
}

EXPECTED_PARAMETERS = {
    "mode": {"mandatory": "0", "defaultValue": "button", "type": "java.lang.String"},
    "checkoutUrl": {"mandatory": "1", "defaultValue": "", "type": "java.lang.String"},
    "amount": {"mandatory": "0", "defaultValue": "", "type": "java.lang.String"},
    "currency": {"mandatory": "0", "defaultValue": "USD", "type": "java.lang.String"},
    "label": {"mandatory": "0", "defaultValue": "Pay with Crypto", "type": "java.lang.String"},
    "description": {"mandatory": "0", "defaultValue": "", "type": "java.lang.String"},
    "theme": {"mandatory": "0", "defaultValue": "light", "type": "java.lang.String"},
    "token": {"mandatory": "0", "defaultValue": "", "type": "java.lang.String"},
    "network": {"mandatory": "0", "defaultValue": "", "type": "java.lang.String"},
}


# ---------------------------------------------------------------------------
# Helpers: XML loading, contrast calculation & Velocity extraction
# ---------------------------------------------------------------------------

def load_macro_xml() -> ET.Element:
    return ET.parse(XAR_DIR / "Paymos" / "Code" / "PaymosMacro.xml").getroot()


def find_objects_by_class(doc_root: ET.Element, class_name: str) -> list[ET.Element]:
    return [obj for obj in doc_root.findall("object") if obj.findtext("className") == class_name]


def get_object_property(obj: ET.Element, prop_name: str) -> ET.Element | None:
    for prop in obj.findall("property"):
        child = prop.find(prop_name)
        if child is not None:
            return child
    return None


def get_macro_code() -> str:
    doc = load_macro_xml()
    macro_objs = find_objects_by_class(doc, "XWiki.WikiMacroClass")
    assert len(macro_objs) == 1
    code_el = get_object_property(macro_objs[0], "code")
    assert code_el is not None and code_el.text
    return code_el.text


def get_stylesheet_code() -> str:
    doc = load_macro_xml()
    ssx_objs = find_objects_by_class(doc, "XWiki.StyleSheetExtension")
    assert len(ssx_objs) == 1
    code_el = get_object_property(ssx_objs[0], "code")
    assert code_el is not None and code_el.text
    return code_el.text


def extract_velocity_literal(code: str, var_name: str) -> Any:
    """Extract a Velocity `#set ($var = ...)` literal directly from PaymosMacro.xml."""
    pattern = rf"#set\s*\(\${re.escape(var_name)}\s*=\s*"
    match = re.search(pattern, code)
    assert match is not None, f"Could not find #set (${var_name} = ...) in PaymosMacro.xml"
    start = match.end()

    if code[start] == "'":
        end = code.index("'", start + 1)
        return code[start + 1 : end]

    open_ch = code[start]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    in_quote = False
    for idx in range(start, len(code)):
        ch = code[idx]
        if ch == "'":
            in_quote = not in_quote
        elif not in_quote:
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return ast.literal_eval(code[start : idx + 1])
    raise AssertionError(f"Unclosed literal for ${var_name}")


def relative_luminance(hex_color: str) -> float:
    """WCAG 2.1 relative luminance for #RRGGBB."""
    h = hex_color.lstrip("#")
    assert len(h) == 6
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

    def linearize(channel: float) -> float:
        return channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4

    return 0.2126 * linearize(r) + 0.7152 * linearize(g) + 0.0722 * linearize(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def extract_css_vars(css: str, selector: str) -> dict[str, str]:
    m = re.search(rf"{re.escape(selector)}\s*\{{(.*?)\}}", css, flags=re.DOTALL)
    assert m is not None, f"Missing CSS rule block {selector}"
    return dict(re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", m.group(1)))


def escape_xml_and_braces(value: str) -> str:
    escaped = (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )
    return escaped.replace("{", "&#123;").replace("}", "&#125;")


def java_fullmatch(pattern: str, text: str) -> bool:
    """Emulate Java String.matches(regex) with ASCII (?i), (?is), and (?i:...) inline groups."""
    flags = 0
    if pattern.startswith("(?is)"):
        flags = re.IGNORECASE | re.DOTALL | re.ASCII
        pattern = pattern[5:]
    elif pattern.startswith("(?s)"):
        flags = re.DOTALL
        pattern = pattern[4:]
    py_pattern = re.sub(r"\\u([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), pattern)
    return re.fullmatch(py_pattern, text, flags=flags) is not None


class MacroRenderer:
    """Mirrors the extracted Velocity rules and HTML template from PaymosMacro.xml
    (real Apache Velocity 2.4 execution is also verified via Maven JUnit 5 in
    `src/test/java/io/paymos/xwiki/PaymosMacroVelocityTest.java`).
    """

    def __init__(self) -> None:
        self.code = get_macro_code()
        self.currency_decimals: dict[str, int] = extract_velocity_literal(self.code, "currencyDecimals")
        self.allowed_modes: list[str] = extract_velocity_literal(self.code, "allowedModes")
        self.allowed_themes: list[str] = extract_velocity_literal(self.code, "allowedThemes")
        self.crypto_assets: list[str] = extract_velocity_literal(self.code, "cryptoAssets")
        self.allowed_networks: list[str] = extract_velocity_literal(self.code, "allowedNetworks")
        self.token_networks: dict[str, list[str]] = extract_velocity_literal(self.code, "tokenNetworks")
        self.network_labels: dict[str, str] = extract_velocity_literal(self.code, "networkLabels")
        self.url_pattern: str = extract_velocity_literal(self.code, "urlPattern")
        self.url_secret_pattern: str = extract_velocity_literal(self.code, "urlSecretPattern")
        self.url_encoded_control_pattern: str = extract_velocity_literal(self.code, "urlEncodedControlPattern")
        self.safe_text_pattern: str = extract_velocity_literal(self.code, "safeTextPattern")

        html_match = re.search(
            r'\{\{html clean="true" wiki="false"\}\}\s*(.*?)\s*\{\{/html\}\}',
            self.code,
            flags=re.DOTALL,
        )
        assert html_match is not None, 'Missing {{html clean="true" wiki="false"}} block'
        self.html_template = html_match.group(1)

        self.amount_patterns: dict[int, str] = {}
        for decimals, marker in [
            (0, r"#if \(\$minorUnits == 0\)\s*#set \(\$amountPattern = '([^']+)'\)"),
            (3, r"#elseif \(\$minorUnits == 3\)\s*#set \(\$amountPattern = '([^']+)'\)"),
            (6, r"#elseif \(\$minorUnits == 6\)\s*#set \(\$amountPattern = '([^']+)'\)"),
            (2, r"#else\s*#set \(\$amountPattern = '([^']+)'\)"),
        ]:
            m = re.search(marker, self.code)
            assert m is not None, f"Missing amountPattern branch for {decimals} decimals"
            self.amount_patterns[decimals] = m.group(1)

    def render(self, params: dict[str, str | None], *, is_inline: bool = False) -> str:
        def read_param(name: str, default: str) -> str:
            raw = params.get(name)
            if raw is None or str(raw) == "":
                return default
            return str(raw).strip()

        mode = read_param("mode", "button")
        checkout_url = read_param("checkoutUrl", "")
        amount = read_param("amount", "")
        currency = read_param("currency", "USD")
        label = read_param("label", "Pay with Crypto")
        description = read_param("description", "")
        theme = read_param("theme", "light")
        token = read_param("token", "")
        network = read_param("network", "")

        error_message = ""
        if mode not in self.allowed_modes:
            error_message = "Invalid 'mode'. Expected one of: button, card, link."
        if error_message == "" and is_inline and mode == "card":
            error_message = (
                "Mode 'card' cannot be used inline. Place the macro on its own line or use mode 'button' or 'link'."
            )
        if error_message == "" and theme not in self.allowed_themes:
            error_message = "Invalid 'theme'. Expected one of: light, dark."
        if error_message == "" and checkout_url == "":
            error_message = "Missing required 'checkoutUrl' parameter (must be a valid https:// URL on paymos.io or *.paymos.io)."
        if error_message == "":
            host_part = re.sub(r"^https://([^/?#]*).*$", r"\1", checkout_url, count=1)
            decoded = checkout_url
            bad_encoding = False
            sub_pairs = [
                (r"%25", "%"), (r"%5f", "_"), (r"%3d", "="), (r"%3f", "?"),
                (r"%26", "&"), (r"%2f", "/"),
                (r"%73|%53", "s"), (r"%6b|%4b", "k"), (r"%72|%52", "r"),
                (r"%77|%57", "w"), (r"%68|%48", "h"), (r"%65|%45", "e"),
                (r"%63|%43", "c"), (r"%6c|%4c", "l"), (r"%69|%49", "i"),
                (r"%76|%56", "v"), (r"%74|%54", "t"),
            ]
            for _ in range(5):
                if java_fullmatch(self.url_encoded_control_pattern, decoded) or java_fullmatch(
                    self.url_secret_pattern, decoded
                ):
                    bad_encoding = True
                for pat, repl in sub_pairs:
                    decoded = re.sub(pat, repl, decoded, flags=re.IGNORECASE)
            if (
                java_fullmatch(self.url_encoded_control_pattern, decoded)
                or java_fullmatch(self.url_secret_pattern, decoded)
                or java_fullmatch(r"(?is).*%25.*", decoded)
            ):
                bad_encoding = True
            if (
                len(checkout_url) > 2048
                or len(host_part) > 253
                or not java_fullmatch(self.url_pattern, checkout_url)
                or bad_encoding
            ):
                error_message = (
                    "Invalid 'checkoutUrl'. Must be a valid https:// URL on paymos.io or *.paymos.io "
                    "without whitespace, quotes, control characters, or secret keys."
                )
        if error_message == "" and currency not in self.currency_decimals:
            error_message = (
                "Unsupported 'currency'. Expected one of Paymos's 45 ISO 4217 fiat codes "
                "or 5 crypto assets (USDT, USDC, USD1, DAI, XAUT)."
            )
        if error_message == "" and amount != "":
            minor_units = self.currency_decimals[currency]
            amount_pattern = self.amount_patterns[minor_units]
            if not java_fullmatch(amount_pattern, amount):
                error_message = (
                    f"Invalid 'amount' for currency {currency}. "
                    f"Expected a positive decimal with at most {minor_units} decimal places."
                )
            elif not java_fullmatch(".*[1-9].*", amount):
                error_message = "Invalid 'amount'. Amount must be strictly greater than zero."
        if error_message == "" and (
            len(label) == 0 or len(label) > 120 or not java_fullmatch(self.safe_text_pattern, label)
        ):
            error_message = (
                "Invalid 'label'. Expected non-empty text up to 120 characters "
                "without control or bidirectional override characters."
            )
        if error_message == "" and description != "" and (
            len(description) > 500 or not java_fullmatch(self.safe_text_pattern, description)
        ):
            error_message = (
                "Invalid 'description'. Expected text up to 500 characters "
                "without control or bidirectional override characters."
            )
        if error_message == "" and token != "" and token not in self.crypto_assets:
            error_message = "Unsupported 'token'. Expected one of: USDT, USDC, USD1, DAI, XAUT."
        if error_message == "" and network != "" and network not in self.allowed_networks:
            error_message = "Unsupported 'network'. Expected one of Paymos's 13 supported mainnet network codes."
        if error_message == "" and token != "" and currency in self.crypto_assets and token != currency:
            error_message = "Conflicting 'token' and crypto 'currency' parameters. Use the same asset or omit 'token'."

        effective_token = ""
        if token != "":
            effective_token = token
        elif currency in self.crypto_assets:
            effective_token = currency

        if error_message == "" and effective_token != "" and network != "":
            if network not in self.token_networks[effective_token]:
                error_message = f"Unsupported asset/network pair: {effective_token} is not accepted on {network}."

        preference_text = ""
        if error_message == "":
            if effective_token != "" and network != "":
                preference_text = f"{effective_token} · {self.network_labels[network]}"
            elif effective_token != "":
                preference_text = effective_token
            elif network != "":
                preference_text = self.network_labels[network]

        context = {
            "errorMessage": error_message,
            "isInline": is_inline,
            "brandText": "Paymos Crypto Checkout",
            "assetsFooterText": "Accepts stablecoins (USDT, USDC, USD1, DAI) and gold-backed XAUT across 13 networks",
            "errorPrefixText": "Paymos macro error:",
            "mode": mode,
            "theme": theme,
            "checkoutUrl": checkout_url,
            "label": label,
            "amount": amount,
            "currency": currency,
            "description": description,
            "preferenceText": preference_text,
            "hasAmount": amount != "",
            "hasDescription": description != "",
            "hasPreference": preference_text != "",
        }
        return self._evaluate_html_template(context)

    def _evaluate_html_template(self, ctx: dict[str, Any]) -> str:
        lines = [line.strip() for line in self.html_template.splitlines() if line.strip()]
        assert lines[0] == "#if ($errorMessage != '' && $isInline)"
        assert lines[2] == "#elseif ($errorMessage != '')"
        assert lines[4] == "#elseif ($mode == 'link')"
        assert lines[6] == "#elseif ($mode == 'button')"
        assert lines[8] == "#else"
        assert lines[10] == "#end"

        if ctx["errorMessage"] != "" and ctx["isInline"]:
            raw_line = lines[1]
        elif ctx["errorMessage"] != "":
            raw_line = lines[3]
        elif ctx["mode"] == "link":
            raw_line = lines[5]
        elif ctx["mode"] == "button":
            raw_line = lines[7]
        else:
            raw_line = lines[9]

        rendered = re.sub(
            r"#if \(\$([A-Za-z0-9_]+)\)(.*?)#end",
            lambda m: m.group(2) if ctx[m.group(1)] else "",
            raw_line,
        )
        rendered = re.sub(
            r"\$escapetool\.xml\(\$([A-Za-z0-9_]+)\)\.replace\('\{', '&#123;'\)\.replace\('\}', '&#125;'\)",
            lambda m: escape_xml_and_braces(str(ctx[m.group(1)])),
            rendered,
        )
        return rendered


@pytest.fixture(scope="module")
def renderer() -> MacroRenderer:
    return MacroRenderer()


# ---------------------------------------------------------------------------
# 1. XAR XML structure, XClass compliance, package.xml, and pom.xml
# ---------------------------------------------------------------------------

def test_package_xml_structure_and_file_parity() -> None:
    assert not (PLUGIN_ROOT / "xar").exists(), "Legacy xar/ folder must be removed in favor of src/main/resources/"
    info, entries = build_xar.collect_xar_entries(XAR_DIR)
    assert info.name == "Paymos Crypto Payments Macro"
    assert info.licence == "MIT"
    assert info.author == "Paymos Labs"
    assert info.version == "1.0.0"
    assert info.backup_pack == "false"
    assert info.extension_id == "io.paymos:xwiki-macro-paymos"

    arcnames = [name for name, _ in entries]
    assert arcnames == [
        "package.xml",
        "Paymos/Code/PaymosMacro.xml",
        "Paymos/Code/PaymosTranslations.xml",
        "Paymos/WebHome.xml",
    ]


def test_all_xwikidoc_metadata_empty_comments_and_unique_guids() -> None:
    seen_guids: set[str] = set()
    for relpath in [
        "Paymos/WebHome.xml",
        "Paymos/Code/PaymosMacro.xml",
        "Paymos/Code/PaymosTranslations.xml",
    ]:
        root = ET.parse(XAR_DIR / relpath).getroot()
        assert root.tag == "xwikidoc"
        assert root.attrib["version"] == "1.5"
        assert root.findtext("creator") == "xwiki:XWiki.Admin"
        assert root.findtext("author") == "xwiki:XWiki.Admin"
        assert root.findtext("contentAuthor") == "xwiki:XWiki.Admin"
        assert (root.findtext("comment") or "") == "", f"<comment/> must be empty for xar:verify in {relpath}"

        numbers_by_class: dict[str, list[int]] = {}
        for obj in root.findall("object"):
            guid = (obj.findtext("guid") or "").strip()
            assert guid, f"Missing <guid> in {relpath}"
            assert guid not in seen_guids, f"Duplicate <guid> {guid}"
            seen_guids.add(guid)

            class_name = (obj.findtext("className") or "").strip()
            number = int((obj.findtext("number") or "").strip())
            numbers_by_class.setdefault(class_name, []).append(number)
            assert obj.findtext("name") == root.attrib["reference"]

        for class_name, nums in numbers_by_class.items():
            assert nums == list(range(len(nums))), (
                f"Non-sequential object numbers for {class_name} in {relpath}: {nums}"
            )


def test_wiki_macro_xclass_and_parameter_xclass_exact_schema() -> None:
    doc = load_macro_xml()
    assert doc.findtext("hidden") == "true"
    assert doc.findtext("syntaxId") == "xwiki/2.1"

    macro_objs = find_objects_by_class(doc, "XWiki.WikiMacroClass")
    assert len(macro_objs) == 1
    macro = macro_objs[0]

    # Exact XWiki 14-17+ defaultCategories XClass schema (StringListProperty)
    macro_class = macro.find("class")
    assert macro_class is not None
    default_cat_def = macro_class.find("defaultCategories")
    assert default_cat_def is not None
    assert default_cat_def.findtext("relationalStorage") == "0"
    assert default_cat_def.findtext("freeText") == "forbidden"
    assert default_cat_def.findtext("multiSelect") == "1"
    assert default_cat_def.findtext("classType") == "com.xpn.xwiki.objects.classes.StaticListClass"

    content_java_type_def = macro_class.find("contentJavaType")
    assert content_java_type_def is not None
    assert content_java_type_def.findtext("picker") == "1"

    assert get_object_property(macro, "id").text == "paymos"
    assert get_object_property(macro, "name").text == "Paymos Crypto Payment"
    assert get_object_property(macro, "visibility").text == "Current Wiki"
    assert get_object_property(macro, "supportsInlineMode").text == "1"
    assert get_object_property(macro, "contentType").text == "No content"
    categories_el = get_object_property(macro, "defaultCategories")
    assert categories_el is not None
    assert [v.text for v in categories_el.findall("value")] == ["Content"]

    param_objs = find_objects_by_class(doc, "XWiki.WikiMacroParameterClass")
    assert len(param_objs) == len(EXPECTED_PARAMETERS)

    found_params: dict[str, dict[str, str]] = {}
    for p in param_objs:
        # Exact WikiMacroParameterClassDocumentInitializer.java `type` StaticListClass definition
        param_class = p.find("class")
        assert param_class is not None
        type_def = param_class.find("type")
        assert type_def is not None
        assert type_def.findtext("classType") == "com.xpn.xwiki.objects.classes.StaticListClass"
        assert type_def.findtext("largeStorage") == "1"
        assert type_def.findtext("values") == "Unknown|Wiki"
        assert type_def.findtext("defaultValue") == "Unknown"
        assert type_def.findtext("freeText") == "allowed"
        assert type_def.findtext("picker") == "1"

        name = (get_object_property(p, "name").text or "").strip()
        desc = (get_object_property(p, "description").text or "").strip()
        assert desc, f"Empty description on macro parameter {name!r}"
        found_params[name] = {
            "mandatory": (get_object_property(p, "mandatory").text or "").strip(),
            "defaultValue": (get_object_property(p, "defaultValue").text or "").strip(),
            "type": (get_object_property(p, "type").text or "").strip(),
        }

    assert found_params == EXPECTED_PARAMETERS


def test_stylesheet_extension_scoped_safe_and_wcag_aa_contrast() -> None:
    doc = load_macro_xml()
    ssx_objs = find_objects_by_class(doc, "XWiki.StyleSheetExtension")
    assert len(ssx_objs) == 1
    ssx = ssx_objs[0]

    assert get_object_property(ssx, "use").text == "onDemand"
    assert get_object_property(ssx, "contentType").text == "CSS"
    assert get_object_property(ssx, "parse").text == "0"
    assert get_object_property(ssx, "cache").text == "long"

    css = get_stylesheet_code()
    for selector in [
        ".paymos-theme-light",
        ".paymos-theme-dark",
        ".paymos-btn",
        ".paymos-card",
        ".paymos-link",
        ".paymos-error",
        "span.paymos-error",
        "prefers-reduced-motion",
    ]:
        assert selector in css, f"Missing CSS selector/rule {selector!r}"

    lowered = css.lower()
    assert "<script" not in lowered
    assert "javascript:" not in lowered
    assert "expression(" not in lowered

    # WCAG AA (>= 4.5:1) contrast checks for light and dark themes
    for theme_sel in [".paymos-theme-light", ".paymos-theme-dark"]:
        v = extract_css_vars(css, theme_sel)
        pairs = [
            ("button default", v["--paymos-accent-text"], v["--paymos-accent"]),
            ("button hover", v["--paymos-accent-text"], v["--paymos-accent-hover"]),
            ("card text", v["--paymos-text"], v["--paymos-surface"]),
            ("card muted", v["--paymos-muted"], v["--paymos-surface"]),
            ("card pill", v["--paymos-pill-text"], v["--paymos-pill-bg"]),
            ("link default", v["--paymos-link"], v["--paymos-surface"]),
            ("link hover", v["--paymos-link-hover"], v["--paymos-surface"]),
        ]
        for label, fg, bg in pairs:
            ratio = contrast_ratio(fg, bg)
            assert ratio >= 4.5, (
                f"WCAG AA failure in {theme_sel} ({label}): {fg} on {bg} = {ratio:.2f}:1 (< 4.5:1)"
            )


def test_translations_and_localization_wiring() -> None:
    root = ET.parse(XAR_DIR / "Paymos" / "Code" / "PaymosTranslations.xml").getroot()
    assert root.findtext("hidden") == "true"
    assert root.findtext("defaultLanguage") == "en"
    assert root.findtext("syntaxId") == "plain/1.0"

    trans_objs = find_objects_by_class(root, "XWiki.TranslationDocumentClass")
    assert len(trans_objs) == 1
    assert get_object_property(trans_objs[0], "scope").text == "WIKI"

    content = root.findtext("content") or ""
    keys = {}
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, val = line.partition("=")
        keys[key.strip()] = val.strip()

    assert keys.get("rendering.macro.paymos.name") == "Paymos Crypto Payment"
    assert keys.get("rendering.macro.paymos.description")
    for param_name in EXPECTED_PARAMETERS:
        assert keys.get(f"rendering.macro.paymos.parameter.{param_name}.name")
        assert keys.get(f"rendering.macro.paymos.parameter.{param_name}.description")

    # Every paymos.macro.* UI key must be wired via $services.localization.render(...)
    code = get_macro_code()
    for ui_key in ["paymos.macro.brand", "paymos.macro.assetsFooter", "paymos.macro.errorPrefix"]:
        assert ui_key in keys
        assert f"$!services.localization.render('{ui_key}')" in code


def test_webhome_documentation_and_canonical_urls() -> None:
    root = ET.parse(XAR_DIR / "Paymos" / "WebHome.xml").getroot()
    assert root.findtext("hidden") == "false"
    assert root.findtext("defaultLanguage") == "en"
    assert root.findtext("syntaxId") == "xwiki/2.1"

    content = root.findtext("content") or ""
    assert "{{paymos" in content
    assert "https://checkout.paymos.io/invoice/inv_demo_01" in content
    assert "https://paymos.io/docs/overview" in content
    assert "https://paymos.io/docs/supported-currencies" in content
    assert "https://paymos.io/docs/webhooks/verify" in content
    assert "https://paymos.io/pricing" in content
    assert "https://github.com/Paymos-labs/xwiki-paymos" in content
    assert "gold-backed" in content.lower()


def test_pom_xml_xar_handlers_components_and_velocity_test_suite() -> None:
    ns = {"m": "http://maven.apache.org/POM/4.0.0"}
    root = ET.parse(PLUGIN_ROOT / "pom.xml").getroot()
    assert root.findtext("m:groupId", namespaces=ns) == "io.paymos"
    assert root.findtext("m:artifactId", namespaces=ns) == "xwiki-macro-paymos"
    assert root.findtext("m:version", namespaces=ns) == "1.0.0"
    assert root.findtext("m:packaging", namespaces=ns) == "xar"
    assert root.findtext("m:url", namespaces=ns) == "https://paymos.io/docs/overview"
    assert root.findtext("m:organization/m:name", namespaces=ns) == "Paymos Labs"
    assert root.findtext("m:organization/m:url", namespaces=ns) == "https://paymos.io"
    assert root.findtext("m:developers/m:developer/m:name", namespaces=ns) == "Alex Volkov"
    assert root.findtext("m:developers/m:developer/m:email", namespaces=ns) == "alex@paymos.io"
    assert root.findtext("m:scm/m:url", namespaces=ns) == "https://github.com/Paymos-labs/xwiki-paymos"
    assert (
        root.findtext("m:properties/m:xwiki.extension.components", namespaces=ns)
        == "org.xwiki.rendering.macro.Macro/paymos"
    )
    assert root.find("m:properties/m:xwiki.extension.features", namespaces=ns) is None
    assert root.find("m:properties/m:xwiki.xar.generatePackageXml", namespaces=ns) is None

    ext_artifacts = [
        el.findtext("m:artifactId", namespaces=ns)
        for el in root.findall("m:build/m:extensions/m:extension", namespaces=ns)
    ]
    assert "xwiki-commons-tool-xar-handlers" in ext_artifacts

    content_pages = [
        el.text for el in root.findall(".//m:contentPages/m:contentPage", namespaces=ns)
    ]
    assert r".*[/\\]Paymos[/\\]WebHome\.xml" in content_pages

    translatable_pages = [
        el.text for el in root.findall(".//m:translatablePages/m:translatablePage", namespaces=ns)
    ]
    assert r".*[/\\].*Translations\.xml" in translatable_pages

    # Real JVM Apache Velocity 2.x JUnit 5 test suite exists
    velocity_test = PLUGIN_ROOT / "src" / "test" / "java" / "io" / "paymos" / "xwiki" / "PaymosMacroVelocityTest.java"
    assert velocity_test.is_file()


# ---------------------------------------------------------------------------
# 2. Canonical Paymos product facts parity (45 fiat, 5 crypto, 13 networks)
# ---------------------------------------------------------------------------

def test_canonical_currencies_minor_units_and_networks(renderer: MacroRenderer) -> None:
    assert len(CANONICAL_FIAT) == 45
    assert len(CANONICAL_CRYPTO_ASSETS) == 5
    assert len(CANONICAL_NETWORKS) == 13

    expected_decimals: dict[str, int] = {}
    for code in CANONICAL_FIAT_0:
        expected_decimals[code] = 0
    for code in CANONICAL_FIAT_3:
        expected_decimals[code] = 3
    for code in CANONICAL_FIAT_2:
        expected_decimals[code] = 2
    for code in CANONICAL_STABLECOINS:
        expected_decimals[code] = 2
    expected_decimals["XAUT"] = 6

    assert renderer.currency_decimals == expected_decimals
    assert len(renderer.currency_decimals) == 50

    assert set(renderer.crypto_assets) == CANONICAL_CRYPTO_ASSETS
    assert set(renderer.allowed_networks) == CANONICAL_NETWORKS
    assert set(renderer.network_labels.keys()) == CANONICAL_NETWORKS
    assert {k: set(v) for k, v in renderer.token_networks.items()} == CANONICAL_TOKEN_NETWORKS

    for forbidden in ["BTC", "ETH", "BNB", "TRX", "VES", "VEF", "COP", "PEN", "KES", "ISK", "BGN", "RON", "APT"]:
        assert forbidden not in renderer.currency_decimals
        assert forbidden not in renderer.allowed_networks


# ---------------------------------------------------------------------------
# 3. Static Velocity security audit directly on PaymosMacro.xml
# ---------------------------------------------------------------------------

def test_static_velocity_security_escapetool_and_clean_html() -> None:
    code = get_macro_code()
    assert code.startswith("{{velocity}}")
    assert code.endswith("{{/velocity}}")
    assert "$xwiki.ssx.use('Paymos.Code.PaymosMacro')" in code
    assert "$wikimacro.context.isInline()" in code
    assert '{{html clean="true" wiki="false"}}' in code
    assert 'clean="false"' not in code
    assert code.index("$checkoutUrl.length() > 2048") < code.index("#foreach ($pass in [1..5])")

    html_match = re.search(
        r'\{\{html clean="true" wiki="false"\}\}(.*?)\{\{/html\}\}',
        code,
        flags=re.DOTALL,
    )
    assert html_match is not None
    html_block = html_match.group(1)

    lowered = html_block.lower()
    assert "<script" not in lowered
    assert "javascript:" not in lowered
    assert not re.search(r"\bon[a-z]+\s*=", lowered)

    anchor_tags = re.findall(r"<a\b[^>]*>", html_block)
    assert len(anchor_tags) == 3
    for anchor in anchor_tags:
        assert 'target="_blank"' in anchor
        assert 'rel="noopener noreferrer"' in anchor

    without_directives = re.sub(r"#(?:if|elseif)\s*\([^)]*\)", "", html_block)
    escaped_call = re.compile(
        r"\$escapetool\.xml\(\$[A-Za-z0-9_]+\)\.replace\('\{', '&#123;'\)\.replace\('\}', '&#125;'\)"
    )
    escaped_calls = escaped_call.findall(without_directives)
    assert len(escaped_calls) >= 16
    remainder = escaped_call.sub("", without_directives)
    assert "$" not in remainder, f"Found unescaped Velocity variable inside {{{{html}}}}: {remainder!r}"


# ---------------------------------------------------------------------------
# 4. Rendering tests: modes, inline safety, currencies, networks
# ---------------------------------------------------------------------------

def test_render_button_card_link_and_inline_card_rejection(renderer: MacroRenderer) -> None:
    btn = renderer.render({
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "amount": "49.99",
        "currency": "USD",
    })
    assert 'class="paymos-btn-wrap paymos-theme-light"' in btn
    assert 'href="https://pay.paymos.io/i/inv_demo_01"' in btn
    assert "49.99 USD" in btn

    card = renderer.render({
        "mode": "card",
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "amount": "129.00",
        "currency": "EUR",
        "description": "Team documentation license",
        "token": "USDC",
        "network": "BASE",
        "theme": "dark",
    })
    assert card.startswith('<div class="paymos-card paymos-theme-dark">')
    assert "Accepts stablecoins (USDT, USDC, USD1, DAI) and gold-backed XAUT across 13 networks" in card

    inline_card = renderer.render(
        {"mode": "card", "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01"},
        is_inline=True,
    )
    assert inline_card.startswith('<span class="box errormessage paymos-error" role="alert">')
    assert inline_card.endswith("</span>")
    assert "<div" not in inline_card
    assert "<a " not in inline_card

    link = renderer.render(
        {
            "mode": "link",
            "checkoutUrl": "https://paymos.io/terminal?key=pk_test_demo12345678&pid=prj_terminal_demo1234",
            "label": "Open Terminal",
        },
        is_inline=True,
    )
    assert link.startswith('<a class="paymos-link paymos-theme-light"')
    assert "&amp;pid=prj_terminal_demo1234" in link


@pytest.mark.parametrize("currency", sorted(CANONICAL_FIAT | CANONICAL_CRYPTO_ASSETS))
def test_every_canonical_currency_valid_and_invalid_minor_units(renderer: MacroRenderer, currency: str) -> None:
    decimals = renderer.currency_decimals[currency]
    valid_amount = {0: "1500", 2: "42.50", 3: "12.345", 6: "0.025000"}[decimals]
    too_many_decimals = {0: "1500.5", 2: "42.501", 3: "12.3456", 6: "0.0250001"}[decimals]

    ok_html = renderer.render({
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "amount": valid_amount,
        "currency": currency,
    })
    assert "paymos-error" not in ok_html
    assert f"{valid_amount} {currency}" in ok_html

    err_html = renderer.render({
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "amount": too_many_decimals,
        "currency": currency,
    })
    assert 'class="box errormessage paymos-error" role="alert"' in err_html
    assert "<a " not in err_html


@pytest.mark.parametrize("network", sorted(CANONICAL_NETWORKS))
def test_every_canonical_network_accepted(renderer: MacroRenderer, network: str) -> None:
    html = renderer.render({
        "mode": "card",
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "network": network,
    })
    assert "paymos-error" not in html
    assert renderer.network_labels[network] in html


@pytest.mark.parametrize(
    "token,network,expected_valid",
    [
        ("USDT", "TRC20", True),
        ("USDT", "PLASMA", True),
        ("USDT", "BASE", False),
        ("USDT", "SUI", False),
        ("USDC", "BASE", True),
        ("USDC", "SUI", True),
        ("USDC", "TRC20", False),
        ("USDC", "TON", False),
        ("USDC", "PLASMA", False),
        ("USD1", "ERC20", True),
        ("USD1", "SOL", True),
        ("USD1", "POLYGON", False),
        ("DAI", "ERC20", True),
        ("DAI", "ARBITRUM", False),
        ("XAUT", "ERC20", True),
        ("XAUT", "TRC20", False),
        ("XAUT", "SOL", False),
    ],
)
def test_token_network_matrix_enforcement(
    renderer: MacroRenderer, token: str, network: str, expected_valid: bool
) -> None:
    html = renderer.render({
        "mode": "card",
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "token": token,
        "network": network,
    })
    if expected_valid:
        assert "paymos-error" not in html
        assert f"{token} · {renderer.network_labels[network]}" in html
    else:
        assert 'class="box errormessage paymos-error" role="alert"' in html
        assert "<a " not in html


def test_valid_paymos_urls_including_root_query_and_fragment(renderer: MacroRenderer) -> None:
    for url in [
        "https://paymos.io",
        "https://checkout.paymos.io/invoice/inv_demo_01",
        "https://pay.paymos.io/i/inv_demo_01",
        "https://pay.paymos.io?a=1",
        "https://pay.paymos.io#pay",
        "https://PAY.PAYMOS.IO/i/inv_demo_01",
        "https://paymos.io/terminal?key=pk_test_demo12345678&pid=prj_terminal_demo1234",
    ]:
        html = renderer.render({"checkoutUrl": url})
        assert "paymos-error" not in html, f"Expected valid Paymos URL to pass: {url}"


# ---------------------------------------------------------------------------
# 5. Security, phishing, XSS, Bidi, percent-encoded secrets, fail-closed tests
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "http://pay.paymos.io/i/inv_demo_01",
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
        "//pay.paymos.io/i/inv_demo_01",
        "ftp://pay.paymos.io/file",
        "https://evil.example/checkout",
        "https://evilpaymos.io/i/inv_demo_01",
        "https://paymos.io.evil.com/i/inv_demo_01",
        "https://paymos.io@evil.com/i/inv_demo_01",
        "https://user:pass@pay.paymos.io/i/inv_demo_01",
        "https://127.0.0.1/i/inv_demo_01",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/i/inv_demo_01",
        "https://localhost/i/inv_demo_01",
        "https://pay.paymos.io:8443/i/inv_demo_01",
        "https://pay.paymos.io:443/i/inv_demo_01",
        'https://pay.paymos.io/i/inv_demo_01" onclick="alert(1)',
        "https://pay.paymos.io/i/inv_demo_01' onmouseover='alert(1)",
        "https://pay.paymos.io/i/inv_demo_01<script>alert(1)</script>",
        "https://pay.paymos.io/i/inv_demo_01 with spaces",
        "https://pay.paymos.io/i/inv_demo_01\nEvil: header",
        "https://pay.paymos.io/i/inv_demo_01%0d%0aInjected",
        "https://pay.paymos.io/i/inv_demo_01%250d%250aDoubleEncoded",
        "https://pay.paymos.io/i/inv_demo_01%00null",
        "https://pay.paymos.io/i/inv_demo_01{{/html}}{{groovy}}println(1){{/groovy}}",
        "https://.paymos.io/i/inv_demo_01",
        "https://pay..paymos.io/i/inv_demo_01",
        "https://-bad.paymos.io/i/inv_demo_01",
        "https://paymos.io/terminal?key=sk_live_secret123456",
        "https://paymos.io/terminal?key=sk_test_secret123456",
        "https://paymos.io/terminal?key=rk_live_payout123456",
        "https://paymos.io/terminal?key=rs_live_secret123456",
        "https://paymos.io/terminal?key=whsec_webhook123456",
        "https://paymos.io/terminal?key=%73%6b_live_secret123456",
        "https://paymos.io/terminal?key=%2573%256b_live_secret123456",
        "https://paymos.io/terminal?key=%72%6b_live_payout123456",
        "https://paymos.io/terminal?key=%77%68%73%65%63_webhook123456",
        "https://pay.paymos.io/i/" + "a" * 2040,
    ],
)
def test_rejects_malicious_non_paymos_or_secret_urls(renderer: MacroRenderer, bad_url: str) -> None:
    block_html = renderer.render({"checkoutUrl": bad_url}, is_inline=False)
    assert block_html.startswith('<div class="box errormessage paymos-error" role="alert">')
    assert "<a " not in block_html
    assert "href=" not in block_html
    assert "sk_live_" not in block_html
    assert "rk_live_" not in block_html
    assert "whsec_" not in block_html

    inline_html = renderer.render({"checkoutUrl": bad_url}, is_inline=True)
    assert inline_html.startswith('<span class="box errormessage paymos-error" role="alert">')
    assert "<div" not in inline_html


@pytest.mark.parametrize(
    "bad_amount,currency",
    [
        ("0", "USD"),
        ("0.0", "USD"),
        ("0.00", "USD"),
        ("0.000", "KWD"),
        ("0.000000", "XAUT"),
        ("-10.00", "USD"),
        ("+10.00", "USD"),
        ("010.00", "USD"),
        ("1e5", "USD"),
        ("1,000.00", "USD"),
        ("$10.00", "USD"),
        ("10.", "USD"),
        (".50", "USD"),
        ("1000.0", "JPY"),
        ("1000.5", "KRW"),
        ("10.123", "USD"),
        ("10.123", "USDT"),
        ("10.1234", "BHD"),
        ("1.1234567", "XAUT"),
        ("1000000000000", "USD"),
        ("abc", "USD"),
    ],
)
def test_rejects_invalid_amounts(renderer: MacroRenderer, bad_amount: str, currency: str) -> None:
    html = renderer.render({
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "amount": bad_amount,
        "currency": currency,
    })
    assert 'class="box errormessage paymos-error" role="alert"' in html
    assert "<a " not in html


@pytest.mark.parametrize(
    "params",
    [
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "mode": "iframe"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "mode": "BUTTON"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "theme": "neon"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "theme": "DARK"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "currency": "BTC"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "currency": "usd"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "currency": "VES"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "token": "BTC"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "token": "usdt"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "network": "TRON"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "network": "erc20"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "currency": "USDT", "token": "USDC"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "label": "   "},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "label": "Line1\nLine2"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "label": "C1\u0085Ctrl"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "label": "Bidi\u202eSpoof"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "label": "Bidi\u2066Isolate"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "label": "A" * 121},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "description": "Bad\x07bell"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "description": "Bidi\u202aDesc"},
        {"checkoutUrl": "https://pay.paymos.io/i/inv_demo_01", "description": "D" * 501},
    ],
)
def test_rejects_invalid_enum_control_and_bidi_parameters(
    renderer: MacroRenderer, params: dict[str, str]
) -> None:
    html = renderer.render(params)
    assert 'class="box errormessage paymos-error" role="alert"' in html
    assert "<a " not in html


@pytest.mark.parametrize(
    "payload,forbidden_raw,expected_escaped",
    [
        ('" onclick="alert(1)', '" onclick="alert(1)', "&quot; onclick=&quot;alert(1)"),
        ("<script>alert(1)</script>", "<script>alert(1)</script>", "&lt;script&gt;alert(1)&lt;/script&gt;"),
        ("<img src=x onerror=alert(1)>", "<img src=x onerror=alert(1)>", "&lt;img src=x onerror=alert(1)&gt;"),
        (
            "{{/html}}{{groovy}}println('pwned'){{/groovy}}{{html}}",
            "{{/html}}",
            "&#123;&#123;/html&#125;&#125;&#123;&#123;groovy&#125;&#125;",
        ),
        (
            "$xwiki.getDocument('XWiki.XWikiPreferences') #set($pwn=1)",
            None,
            "$xwiki.getDocument(&#39;XWiki.XWikiPreferences&#39;) #set($pwn=1)",
        ),
    ],
)
def test_xss_and_xwiki_macro_breakout_escaping(
    renderer: MacroRenderer,
    payload: str,
    forbidden_raw: str | None,
    expected_escaped: str,
) -> None:
    html = renderer.render({
        "mode": "card",
        "checkoutUrl": "https://pay.paymos.io/i/inv_demo_01",
        "label": payload,
        "description": payload,
    })
    assert "paymos-error" not in html
    if forbidden_raw is not None:
        assert forbidden_raw not in html
    assert expected_escaped in html
    assert "{{groovy}}" not in html
    assert "{{/html}}" not in html


# ---------------------------------------------------------------------------
# 6. Deterministic XAR build & archive integrity tests
# ---------------------------------------------------------------------------

def test_deterministic_xar_build_and_archive_integrity(tmp_path: pathlib.Path) -> None:
    out1 = tmp_path / "build1.xar"
    out2 = tmp_path / "build2.xar"

    _, digest1, size1 = build_xar.build_xar(XAR_DIR, out1)
    _, digest2, size2 = build_xar.build_xar(XAR_DIR, out2)

    assert size1 == size2 > 0
    assert digest1 == digest2
    assert out1.read_bytes() == out2.read_bytes()

    with zipfile.ZipFile(out1, "r") as zf:
        assert zf.testzip() is None
        names = zf.namelist()
        assert names == [
            "package.xml",
            "Paymos/Code/PaymosMacro.xml",
            "Paymos/Code/PaymosTranslations.xml",
            "Paymos/WebHome.xml",
        ]
        for info in zf.infolist():
            assert info.date_time == build_xar.FIXED_ZIP_DATE_TIME
            ET.fromstring(zf.read(info.filename))


def test_dist_xar_exists_and_matches_fresh_build(tmp_path: pathlib.Path) -> None:
    assert DIST_XAR.is_file(), f"Expected built XAR artifact at {DIST_XAR}"
    build_xar.verify_xar(DIST_XAR, XAR_DIR)

    fresh = tmp_path / "fresh.xar"
    _, fresh_digest, _ = build_xar.build_xar(XAR_DIR, fresh)
    dist_digest = hashlib.sha256(DIST_XAR.read_bytes()).hexdigest()
    assert dist_digest == fresh_digest


# ---------------------------------------------------------------------------
# 7. Canonical copy & metadata hygiene check
# ---------------------------------------------------------------------------

def test_canonical_copy_and_metadata_hygiene() -> None:
    email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
    allowed_emails = {"alex@paymos.io", "support@paymos.io"}
    text_suffixes = {".xml", ".md", ".yml", ".yaml", ".py", ".java", ".txt", ""}

    for path in PLUGIN_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", "__pycache__", ".pytest_cache", "dist", "target"} for part in path.parts):
            continue
        if path == pathlib.Path(__file__).resolve():
            continue
        if path.suffix.lower() not in text_suffixes:
            continue
        content = path.read_text(encoding="utf-8")
        assert not re.search(r"https://paymos\.io/(?:pay|i)\b", content), (
            f"Non-canonical checkout path found in {path}"
        )
        without_urls = re.sub(r"https?://[^\s\"'<>]+", "", content)
        found_emails = set(email_re.findall(without_urls))
        assert found_emails <= allowed_emails, f"Unexpected email(s) {found_emails - allowed_emails} in {path}"
