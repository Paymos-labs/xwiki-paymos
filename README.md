# Paymos Crypto Payments Macro for XWiki (`xwiki-paymos`)

Official [XWiki](https://www.xwiki.org/) rendering macro extension (`io.paymos:xwiki-macro-paymos`) for [Paymos](https://paymos.io). Embed accessible crypto payment buttons, light/dark payment cards, and hosted checkout or terminal links inside any XWiki page using native `{{paymos /}}` XWiki 2.1 macro syntax.

Accept **4 stablecoins** (`USDT`, `USDC`, `USD1`, `DAI`) and gold-backed **`XAUT`** across **13 mainnet deposit networks**, with pricing in **45 ISO 4217 fiat currencies** or directly in supported crypto assets. Standard processing is **1.0%** per settled incoming transfer (with reduced rates down to **0.3%** available on request) and **0%** Paymos withdrawal commission — see [Paymos Pricing](https://paymos.io/pricing).

## Features

- **Native XWiki Wiki Macro (`{{paymos /}}`)** registered via `XWiki.WikiMacroClass` with full WYSIWYG Macro Editor metadata (`XWiki.WikiMacroParameterClass` + `XWiki.TranslationDocumentClass`) and `$services.localization` support with English fallbacks.
- **Three Display Modes:** `button` (default, block & inline), `card` (block-only rich payment card with amount, description, asset/network badge, and CTA button), and `link` (inline-safe anchor).
- **Accessible Light & Dark Themes (WCAG AA `>= 4.5:1`):** Scoped on-demand `XWiki.StyleSheetExtension` (`Paymos.Code.PaymosMacro`) supporting `theme="light"` and `theme="dark"` with responsive layout and `prefers-reduced-motion` support.
- **Zero Inline JavaScript:** Emits clean HTML5 inside `{{html clean="true" wiki="false"}}` — ideal for strict Content Security Policies (CSP) and enterprise XWiki wikis.
- **Fail-Closed Phishing & XSS Hardening:** Restricts `checkoutUrl` strictly to `https://` on `paymos.io` or `*.paymos.io`, blocks raw and multi-encoded secret keys, validates exact minor-unit decimal precision across all 45 fiat currencies and 5 crypto assets, enforces asset-to-network compatibility across all 13 mainnet networks, blocks C0/C1 control & Unicode Bidi override characters, and prevents both XSS and XWiki `{{/html}}` macro breakout attacks.

## Installation

### Option 1: Install via XWiki Extension Manager (Recommended)

1. Open **Administer Wiki → Extensions → Extension Manager** in your XWiki instance.
2. Search for **Paymos Crypto Payments Macro** (or enter Extension ID `io.paymos:xwiki-macro-paymos`).
3. Click **Install** and confirm installation on the current wiki.
4. Visit the included documentation & examples page at `Paymos.WebHome`.

### Option 2: Manual XAR Import

1. Download `xwiki-macro-paymos-1.0.0.xar` from the [GitHub Releases](https://github.com/Paymos-labs/xwiki-paymos/releases) page (or build it locally with `mvn -B package` or `python scripts/build_xar.py`).
2. In your XWiki instance, go to **Administer Wiki → Content → Import**.
3. Upload `xwiki-macro-paymos-1.0.0.xar`, select all 3 package pages (`Paymos.WebHome`, `Paymos.Code.PaymosMacro`, `Paymos.Code.PaymosTranslations`), and click **Import**.
4. Ensure the importing administrator has Script / Wiki Macro registration rights on the target wiki so `Paymos.Code.PaymosMacro` registers the `{{paymos /}}` macro for `Current Wiki`.

## Quick Start (XWiki 2.1 Syntax)

### Payment Button (Default)

```xwiki
{{paymos
  checkoutUrl="https://checkout.paymos.io/invoice/inv_demo_01"
  amount="49.00"
  currency="USD"
  label="Pay Invoice with Crypto"
/}}
```

### Payment Card (Light Theme — Block Context)

```xwiki
{{paymos
  mode="card"
  checkoutUrl="https://checkout.paymos.io/invoice/inv_demo_01"
  amount="129.00"
  currency="EUR"
  label="Complete Payment"
  description="Annual documentation support license — settles directly in the customer's chosen asset."
  token="USDC"
  network="BASE"
  theme="light"
/}}
```

### Payment Card (Dark Theme, Gold-Backed `XAUT`)

```xwiki
{{paymos
  mode="card"
  checkoutUrl="https://checkout.paymos.io/invoice/inv_demo_xaut_01"
  amount="0.025000"
  currency="XAUT"
  label="Pay in Tether Gold"
  description="Direct gold-backed XAUT payment on Ethereum (ERC20)."
  network="ERC20"
  theme="dark"
/}}
```

### Inline Terminal or Hosted Checkout Link

```xwiki
Use our {{paymos
  mode="link"
  checkoutUrl="https://paymos.io/terminal?key=pk_test_demo12345678&pid=prj_terminal_demo1234"
  label="Paymos Crypto Terminal"
/}} to pay any amount in your browser.
```

## Macro Parameters

| Parameter | Required | Default | Constraints / Values | Description |
| --- | --- | --- | --- | --- |
| `checkoutUrl` | **Yes** | — | Valid `https://` URL on `paymos.io` or `*.paymos.io` (`<= 2048` chars) | Paymos Hosted Checkout invoice URL (e.g. `https://checkout.paymos.io/invoice/inv_demo_01`) or Paymos Terminal URL. Rejects third-party hosts, IP literals, ports, userinfo (`@`), non-HTTPS schemes, quotes, `{`/`}`, control bytes, and raw or percent-encoded secret keys (`sk_*`, `rk_*`, `rs_*`, `whsec_*`). |
| `mode` | No | `button` | `button` \| `card` \| `link` | Rendering layout (`card` is block-only and fails closed with an inline notice if invoked inside a paragraph). |
| `amount` | No | — | Strictly positive decimal matching currency minor units | Optional display amount validated against exact currency decimal precision (`0` for `JPY`/`KRW`/`VND`/`CLP`, `3` for `BHD`/`KWD`, `2` for remaining 39 fiat + 4 stablecoins, `6` for `XAUT`). |
| `currency` | No | `USD` | 45 uppercase ISO 4217 fiat codes or `USDT`, `USDC`, `USD1`, `DAI`, `XAUT` | Pricing currency code. Always validated against the exact allowlist. |
| `label` | No | `Pay with Crypto` | Non-empty text (`<= 120` chars, no control or Bidi override chars) | Call-to-action text for the button or link. |
| `description` | No | — | Text (`<= 500` chars, no control or Bidi override chars) | Optional item or invoice description rendered inside `card` mode. |
| `theme` | No | `light` | `light` \| `dark` | Visual theme applied to the button, card, or link (all text pairs meet WCAG AA `>= 4.5:1`). |
| `token` | No | — | `USDT` \| `USDC` \| `USD1` \| `DAI` \| `XAUT` | Optional preferred settlement asset badge. Must match `currency` if `currency` is already a crypto asset. |
| `network` | No | — | One of Paymos's 13 mainnet network codes | Optional preferred network badge. When combined with `token` or crypto `currency`, validated against Paymos's asset-to-network acceptance matrix. |

## Supported Currencies & Networks

### 45 ISO 4217 Fiat Pricing Currencies

- **0 decimal places (4):** `JPY`, `KRW`, `VND`, `CLP`
- **3 decimal places (2):** `BHD`, `KWD`
- **2 decimal places (39):** `USD`, `EUR`, `GBP`, `CHF`, `CAD`, `AUD`, `NZD`, `PLN`, `CZK`, `DKK`, `SEK`, `NOK`, `HUF`, `RUB`, `UAH`, `GEL`, `CNY`, `HKD`, `INR`, `IDR`, `MYR`, `PHP`, `THB`, `PKR`, `SGD`, `BRL`, `MXN`, `ARS`, `TRY`, `AED`, `ILS`, `NGN`, `ZAR`, `BDT`, `BMD`, `LKR`, `MMK`, `SAR`, `TWD`

### 5 Crypto Assets & 13 Mainnet Deposit Networks

- **4 Stablecoins (2 decimal places):**
  - **`USDT`** — `TRC20`, `ERC20`, `BEP20`, `POLYGON`, `ARBITRUM`, `OPTIMISM`, `TON`, `AVAX`, `SOL`, `NEAR`, `PLASMA` (11 networks)
  - **`USDC`** — `ERC20`, `BEP20`, `POLYGON`, `ARBITRUM`, `OPTIMISM`, `BASE`, `AVAX`, `SOL`, `NEAR`, `SUI` (10 networks)
  - **`USD1`** — `ERC20`, `SOL` (2 networks)
  - **`DAI`** — `ERC20` (1 network)
- **1 Gold-Backed Asset (6 decimal places):**
  - **`XAUT`** (Tether Gold) — `ERC20` (1 network)

Native gas coins (`BTC`, `ETH`, `BNB`, `TRX`, `SOL`, etc.) are not accepted as invoice payment assets. See [Supported Currencies](https://paymos.io/docs/supported-currencies) for full details.

## Security Model

- **Strict Paymos Domain Pinning (Anti-Phishing):** `checkoutUrl` accepts ONLY `https://` URLs on `paymos.io` or `*.paymos.io` (e.g. `https://checkout.paymos.io/invoice/inv_demo_01` or `https://paymos.io/terminal?...`). Arbitrary third-party domains, IP literals, custom ports, and embedded credentials (`@`) are rejected fail-closed so wiki editors cannot craft Paymos-branded phishing buttons.
- **Zero XSS / Velocity Injection:** Output runs inside `{{html clean="true" wiki="false"}}`. Every rendered value (including localized strings) is escaped via `$escapetool.xml(...)` and encodes `{` / `}` (`&#123;` / `&#125;`) to block XWiki `{{/html}}` macro breakout attacks.
- **Zero Inline JavaScript & Safe Inline HTML:** Styling loads on demand via `$xwiki.ssx.use('Paymos.Code.PaymosMacro')` (`parse=0`, static CSS only), with `target="_blank" rel="noopener noreferrer"` on every link. Inline errors emit `<span>` (valid HTML5 inside `<p>`), and `mode="card"` fails closed when invoked inline.
- **Raw & Percent-Encoded Secret Blocking:** Rejects raw and multi-encoded Paymos secret, payout, and webhook key prefixes (`sk_*`, `rk_*`, `rs_*`, `whsec_*`) and control bytes (`%00`-`%1F`, `%7F`), plus C0/C1 control and Unicode Bidi override characters in text parameters.
- **Webhook Verification Required for Fulfillment:** Always verify signed Paymos webhooks server-side before fulfilling orders or unlocking resources — see [Verify Webhook Signatures](https://paymos.io/docs/webhooks/verify).

## Building & Testing

### Maven XAR Build & Real Apache Velocity 2.x Tests (Recommended)

Requires Java 17+ and Apache Maven 3.9+:

```bash
# Run real Apache Velocity 2.x JUnit 5 tests, build target/xwiki-macro-paymos-1.0.0.xar, and run xar:verify
mvn -B verify
```

### Deterministic Python XAR Packager & Verification Suite

Requires Python 3.11+ and `pytest`:

```bash
# Build deterministic .xar archive -> dist/xwiki-macro-paymos-1.0.0.xar
python scripts/build_xar.py

# Verify archive integrity and package.xml parity
python scripts/build_xar.py --verify-only

# Run XML schema, canonical parity, WCAG contrast, Velocity security, and XAR tests
pytest -v
```

## Documentation & Support

- [Paymos](https://paymos.io)
- [Paymos Documentation Overview](https://paymos.io/docs/overview)
- [Supported Currencies & Networks](https://paymos.io/docs/supported-currencies)
- [Paymos Pricing](https://paymos.io/pricing)
- [Webhook Signature Verification](https://paymos.io/docs/webhooks/verify)
- [Security Policy](./SECURITY.md)
- [Changelog](./CHANGELOG.md)
- Support: `support@paymos.io`

## License

MIT — Copyright (c) 2026 Paymos Labs. See [LICENSE](./LICENSE).
