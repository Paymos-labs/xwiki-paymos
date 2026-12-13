# Changelog

All notable changes to `xwiki-paymos` (`io.paymos:xwiki-macro-paymos`) are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-13

### Added
- Initial stable release of the official Paymos XWiki Macro Extension (`io.paymos:xwiki-macro-paymos`).
- `{{paymos /}}` XWiki wiki macro (`Paymos.Code.PaymosMacro`) using `{{html clean="true" wiki="false"}}` and supporting `button`, `card` (block context), and `link` display modes with `light` and `dark` themes.
- On-demand scoped CSS stylesheet extension (`XWiki.StyleSheetExtension`) with WCAG AA (`>= 4.5:1`) contrast across light and dark themes, responsive layout, `prefers-reduced-motion` support, and zero inline JavaScript.
- English wiki translation bundle (`Paymos.Code.PaymosTranslations`, `XWiki.TranslationDocumentClass`, `scope=WIKI`) providing WYSIWYG macro picker labels/descriptions and `$services.localization`-wired UI copy with English fallbacks.
- Interactive documentation and usage examples page (`Paymos.WebHome`) in XWiki 2.1 syntax.
- Fail-closed Velocity validation enforcing `https://` URLs strictly on `paymos.io` / `*.paymos.io`, raw and multi-encoded secret-key rejection, C0/C1 control and Unicode Bidi override rejection, exact minor-unit decimal validation across all 45 Paymos ISO 4217 fiat currencies plus 5 crypto assets (`USDT`, `USDC`, `USD1`, `DAI`, `XAUT`), and token/network compatibility checks across Paymos's 13 mainnet networks.
- Standard Maven XAR project layout (`pom.xml` + `src/main/resources/` + `xwiki-commons-tool-xar-plugin` verification + real Apache Velocity 2.x JUnit 5 test suite) alongside deterministic Python XAR packager (`scripts/build_xar.py`) producing `dist/xwiki-macro-paymos-1.0.0.xar`.
