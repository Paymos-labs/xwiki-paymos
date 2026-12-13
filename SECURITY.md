# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in `xwiki-paymos` (`io.paymos:xwiki-macro-paymos`), please report it privately to **support@paymos.io** instead of opening a public GitHub issue.

Please include:

- A clear description of the vulnerability and affected file(s)
- Minimal XWiki 2.1 reproduction syntax (e.g., the `{{paymos ... /}}` invocation)
- XWiki version and browser details (if applicable)

We will acknowledge your report promptly and coordinate a fix and disclosure timeline.

## Security Architecture & Safeguards

1. **Strict Paymos Domain Pinning & Secret-Key Protection:**
   - `checkoutUrl` must be a valid `https://` URL strictly on `paymos.io` or `*.paymos.io` (for example `https://checkout.paymos.io/invoice/inv_demo_01` or `https://paymos.io/terminal?...`), max 2048 characters, host max 253 characters, valid RFC 1123 subdomain labels, with no custom ports, no embedded credentials (`@`), no IPv4/IPv6/loopback/metadata hosts, no whitespace, quotes, angle brackets, or curly braces.
   - Multi-pass percent-decoding detects and rejects raw and encoded Paymos secret, payout, and webhook key prefixes (`sk_*`, `rk_*`, `rs_*`, `whsec_*`), encoded control bytes (`%00`-`%1F`, `%7F`), and excessive nested encoding (`> 5` passes).
   - Restricting destinations to Paymos-owned domains prevents low-privileged wiki editors from crafting Paymos-branded phishing links pointing to arbitrary third-party hosts.

2. **Zero Inline JavaScript, `clean="true"` HTML, & XSS Hardening:**
   - The `{{paymos /}}` macro emits pure static HTML5 inside `{{html clean="true" wiki="false"}}` styled by an on-demand `XWiki.StyleSheetExtension` CSS object (`parse=0`).
   - Every rendered value (including localized strings from `$services.localization`) is escaped via `$escapetool.xml(...)` and additionally encodes `{` (`&#123;`) and `}` (`&#125;`) to prevent XWiki `{{/html}}` macro breakout attacks.
   - Inline invocations (`$wikimacro.context.isInline()`) reject block-only `mode="card"` and emit phrasing `<span class="box errormessage paymos-error" role="alert">` error notices so HTMLCleaner never encounters invalid block elements inside paragraphs.
   - All external checkout anchors include `target="_blank" rel="noopener noreferrer"`.

3. **Strict Parameter, Precision, & Character Validation:**
   - `mode`, `theme`, `currency`, `token`, and `network` are validated against exact canonical allowlists, including asset-to-network compatibility across Paymos's 13 mainnet deposit networks.
   - `amount` is validated as a strictly positive finite decimal matching exact minor-unit precision (`0` decimals for `JPY`/`KRW`/`VND`/`CLP`, `3` for `BHD`/`KWD`, `2` for the remaining 39 fiat currencies and 4 stablecoins, and `6` for gold-backed `XAUT`).
   - `label` and `description` reject C0 controls (`\x00-\x1F`), DEL (`\x7F`), C1 controls (`\u0080-\u009F`), line/paragraph separators (`\u2028-\u2029`), and Unicode bidirectional override/isolate characters (`\u202A-\u202E`, `\u2066-\u2069`).

4. **Server-Side Payment Fulfillment:**
   - Never rely on browser navigation alone to fulfill orders or grant wiki access. Always verify signed Paymos webhooks on your backend server — see [Paymos Webhook Verification](https://paymos.io/docs/webhooks/verify).
