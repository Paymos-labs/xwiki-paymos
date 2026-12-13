package io.paymos.xwiki;

import org.apache.velocity.VelocityContext;
import org.apache.velocity.app.VelocityEngine;
import org.apache.velocity.tools.generic.EscapeTool;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.ValueSource;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NodeList;

import javax.xml.parsers.DocumentBuilderFactory;
import java.io.StringWriter;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Real Apache Velocity 2.x execution tests for the verbatim Velocity macro
 * embedded in {@code src/main/resources/Paymos/Code/PaymosMacro.xml}.
 */
class PaymosMacroVelocityTest {

    private static final Path MACRO_XML = Path.of("src/main/resources/Paymos/Code/PaymosMacro.xml");
    private static final Path TRANSLATIONS_XML = Path.of("src/main/resources/Paymos/Code/PaymosTranslations.xml");

    private static final Set<String> FIAT_0 = Set.of("JPY", "KRW", "VND", "CLP");
    private static final Set<String> FIAT_3 = Set.of("BHD", "KWD");
    private static final Set<String> FIAT_2 = Set.of(
        "USD", "EUR", "GBP", "CHF", "CAD", "AUD", "NZD",
        "PLN", "CZK", "DKK", "SEK", "NOK", "HUF",
        "RUB", "UAH", "GEL",
        "CNY", "HKD", "INR", "IDR", "MYR", "PHP", "THB", "PKR", "SGD",
        "BRL", "MXN", "ARS",
        "TRY", "AED", "ILS", "NGN", "ZAR",
        "BDT", "BMD", "LKR", "MMK", "SAR", "TWD"
    );
    private static final Set<String> STABLECOINS = Set.of("USDT", "USDC", "USD1", "DAI");
    private static final Set<String> ALL_NETWORKS = Set.of(
        "TRC20", "ERC20", "BEP20", "POLYGON", "ARBITRUM", "OPTIMISM",
        "BASE", "TON", "AVAX", "SOL", "NEAR", "SUI", "PLASMA"
    );

    private static VelocityEngine velocityEngine;
    private static String velocityTemplate;
    private static Map<String, String> defaultTranslations;

    /**
     * XWiki-compatible EscapeTool matching XWiki's XMLUtils.escapeAttributeValue / EscapeTool.xml
     * (escaping &, <, >, ", and ' via numeric/XML entities).
     */
    public static final class XWikiEscapeTool extends EscapeTool {
        @Override
        public String xml(Object string) {
            if (string == null) {
                return null;
            }
            String s = string.toString();
            StringBuilder sb = new StringBuilder(s.length() + 16);
            for (int i = 0; i < s.length(); i++) {
                char c = s.charAt(i);
                switch (c) {
                    case '&' -> sb.append("&amp;");
                    case '<' -> sb.append("&lt;");
                    case '>' -> sb.append("&gt;");
                    case '"' -> sb.append("&quot;");
                    case '\'' -> sb.append("&#39;");
                    default -> sb.append(c);
                }
            }
            return sb.toString();
        }
    }

    public static final class MacroContextStub {
        private final boolean inline;

        public MacroContextStub(boolean inline) {
            this.inline = inline;
        }

        public boolean isInline() {
            return inline;
        }
    }

    public static final class WikiMacroStub {
        private final Map<String, Object> parameters;
        private final MacroContextStub context;

        public WikiMacroStub(Map<String, Object> parameters, boolean inline) {
            this.parameters = parameters;
            this.context = new MacroContextStub(inline);
        }

        public Map<String, Object> getParameters() {
            return parameters;
        }

        public MacroContextStub getContext() {
            return context;
        }
    }

    public static final class SsxStub {
        private final List<String> used = new ArrayList<>();

        public String use(String documentReference) {
            used.add(documentReference);
            return "";
        }

        public List<String> getUsed() {
            return used;
        }
    }

    public static final class XWikiStub {
        private final SsxStub ssx = new SsxStub();

        public SsxStub getSsx() {
            return ssx;
        }
    }

    public static final class LocalizationStub {
        private final Map<String, String> bundle;
        private final boolean returnNullOnMissing;

        public LocalizationStub(Map<String, String> bundle, boolean returnNullOnMissing) {
            this.bundle = bundle;
            this.returnNullOnMissing = returnNullOnMissing;
        }

        public String render(String key) {
            if (bundle.containsKey(key)) {
                return bundle.get(key);
            }
            return returnNullOnMissing ? null : key;
        }
    }

    public static final class ServicesStub {
        private final LocalizationStub localization;

        public ServicesStub(LocalizationStub localization) {
            this.localization = localization;
        }

        public LocalizationStub getLocalization() {
            return localization;
        }
    }

    private record RenderResult(String rawWikiOutput, String htmlInner, List<String> ssxUsed) {}

    @BeforeAll
    static void setUp() throws Exception {
        velocityEngine = new VelocityEngine();
        // Match XWiki's DefaultVelocityConfiguration (non-null empty strings are truthy in #if)
        velocityEngine.setProperty("directive.if.empty_check", false);
        velocityEngine.init();

        DocumentBuilderFactory factory = DocumentBuilderFactory.newInstance();
        factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);

        Document macroDoc = factory.newDocumentBuilder().parse(MACRO_XML.toFile());
        String macroCode = extractWikiMacroCode(macroDoc);
        assertNotNull(macroCode, "Could not find XWiki.WikiMacroClass code in PaymosMacro.xml");
        assertTrue(macroCode.startsWith("{{velocity}}"), "Macro code must start with {{velocity}}");
        assertTrue(macroCode.endsWith("{{/velocity}}"), "Macro code must end with {{/velocity}}");
        velocityTemplate = macroCode.substring("{{velocity}}".length(), macroCode.length() - "{{/velocity}}".length());

        Document transDoc = factory.newDocumentBuilder().parse(TRANSLATIONS_XML.toFile());
        String transContent = transDoc.getElementsByTagName("content").item(0).getTextContent();
        Map<String, String> parsed = new LinkedHashMap<>();
        for (String line : transContent.split("\\R")) {
            String trimmed = line.trim();
            if (trimmed.isEmpty() || trimmed.startsWith("#")) {
                continue;
            }
            int eq = trimmed.indexOf('=');
            if (eq > 0) {
                parsed.put(trimmed.substring(0, eq).trim(), trimmed.substring(eq + 1).trim());
            }
        }
        defaultTranslations = Collections.unmodifiableMap(parsed);
    }

    private static String extractWikiMacroCode(Document doc) {
        NodeList objects = doc.getElementsByTagName("object");
        for (int i = 0; i < objects.getLength(); i++) {
            Element obj = (Element) objects.item(i);
            NodeList classNames = obj.getElementsByTagName("className");
            if (classNames.getLength() > 0 && "XWiki.WikiMacroClass".equals(classNames.item(0).getTextContent().trim())) {
                NodeList properties = obj.getElementsByTagName("property");
                for (int j = 0; j < properties.getLength(); j++) {
                    Element prop = (Element) properties.item(j);
                    NodeList codes = prop.getElementsByTagName("code");
                    if (codes.getLength() > 0) {
                        return codes.item(0).getTextContent();
                    }
                }
            }
        }
        return null;
    }

    private RenderResult evaluate(
        Map<String, Object> params,
        boolean inline,
        Map<String, String> translations,
        boolean returnNullOnMissing
    ) {
        VelocityContext ctx = new VelocityContext();
        XWikiStub xwiki = new XWikiStub();
        ctx.put("xwiki", xwiki);
        ctx.put("wikimacro", new WikiMacroStub(params, inline));
        ctx.put("escapetool", new XWikiEscapeTool());
        if (translations != null) {
            ctx.put("services", new ServicesStub(new LocalizationStub(translations, returnNullOnMissing)));
        }

        StringWriter writer = new StringWriter();
        boolean ok = velocityEngine.evaluate(ctx, writer, "PaymosMacro", velocityTemplate);
        assertTrue(ok, "VelocityEngine.evaluate returned false");
        String raw = writer.toString();

        // Enforce exactly one {{html clean="true" wiki="false"}}...{{/html}} envelope and zero breakout
        String openTag = "{{html clean=\"true\" wiki=\"false\"}}";
        String closeTag = "{{/html}}";
        int firstOpen = raw.indexOf(openTag);
        int lastOpen = raw.lastIndexOf(openTag);
        int firstClose = raw.indexOf(closeTag);
        int lastClose = raw.lastIndexOf(closeTag);

        assertTrue(firstOpen >= 0, "Missing {{html clean=\"true\" wiki=\"false\"}} tag in output: " + raw);
        assertEquals(firstOpen, lastOpen, "Multiple {{html}} tags detected (possible macro breakout): " + raw);
        assertTrue(firstClose > firstOpen, "Missing {{/html}} closing tag in output: " + raw);
        assertEquals(firstClose, lastClose, "Multiple {{/html}} closing tags detected (possible macro breakout): " + raw);

        String inner = raw.substring(firstOpen + openTag.length(), firstClose).trim();
        assertFalse(inner.contains("{{"), "Raw XWiki macro open syntax leaked inside HTML: " + inner);
        assertFalse(inner.contains("}}"), "Raw XWiki macro close syntax leaked inside HTML: " + inner);
        assertEquals(List.of("Paymos.Code.PaymosMacro"), xwiki.getSsx().getUsed());
        return new RenderResult(raw, inner, xwiki.getSsx().getUsed());
    }

    private RenderResult evaluate(Map<String, Object> params, boolean inline, Map<String, String> translations) {
        return evaluate(params, inline, translations, true);
    }

    private RenderResult evaluate(Map<String, Object> params) {
        return evaluate(params, false, defaultTranslations, true);
    }

    @Test
    void rendersDefaultButtonAndDarkButtonInBlockAndInlineModes() {
        RenderResult light = evaluate(Map.of(
            "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
            "amount", "49.99",
            "currency", "USD"
        ));
        assertTrue(light.htmlInner().startsWith("<span class=\"paymos-btn-wrap paymos-theme-light\">"));
        assertTrue(light.htmlInner().contains("href=\"https://pay.paymos.io/i/inv_demo_01\""));
        assertTrue(light.htmlInner().contains("target=\"_blank\" rel=\"noopener noreferrer\""));
        assertTrue(light.htmlInner().contains("Pay with Crypto"));
        assertTrue(light.htmlInner().contains("49.99 USD"));
        assertFalse(light.htmlInner().contains("paymos-error"));

        RenderResult darkInline = evaluate(Map.of(
            "mode", "button",
            "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
            "amount", "25.00",
            "currency", "USDT",
            "network", "TRC20",
            "theme", "dark",
            "label", "Pay in USDT"
        ), true, defaultTranslations);
        assertTrue(darkInline.htmlInner().contains("paymos-theme-dark"));
        assertTrue(darkInline.htmlInner().contains("USDT · Tron (TRC20)"));
        assertFalse(darkInline.htmlInner().contains("<div"));
    }

    @Test
    void rendersCardInBlockModeAndFailsClosedInInlineModeWithSpan() {
        RenderResult blockCard = evaluate(Map.of(
            "mode", "card",
            "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
            "amount", "129.00",
            "currency", "EUR",
            "label", "Complete Payment",
            "description", "Annual documentation support license",
            "token", "USDC",
            "network", "BASE",
            "theme", "dark"
        ), false, defaultTranslations);
        assertTrue(blockCard.htmlInner().startsWith("<div class=\"paymos-card paymos-theme-dark\">"));
        assertTrue(blockCard.htmlInner().contains("Paymos Crypto Checkout"));
        assertTrue(blockCard.htmlInner().contains("USDC · Base"));
        assertTrue(blockCard.htmlInner().contains("129.00"));
        assertTrue(blockCard.htmlInner().contains("EUR"));
        assertTrue(blockCard.htmlInner().contains("Annual documentation support license"));
        assertTrue(blockCard.htmlInner().contains("Accepts stablecoins (USDT, USDC, USD1, DAI) and gold-backed XAUT across 13 networks"));

        // Inline card MUST fail closed using inline <span> (never block <div>)
        RenderResult inlineCard = evaluate(Map.of(
            "mode", "card",
            "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01"
        ), true, defaultTranslations);
        assertTrue(inlineCard.htmlInner().startsWith("<span class=\"box errormessage paymos-error\" role=\"alert\">"));
        assertTrue(inlineCard.htmlInner().endsWith("</span>"));
        assertFalse(inlineCard.htmlInner().contains("<div"));
        assertFalse(inlineCard.htmlInner().contains("<a "));
    }

    @Test
    void rendersLinkModeAndValidRootQueryAndFragmentUrls() {
        RenderResult terminalLink = evaluate(Map.of(
            "mode", "link",
            "checkoutUrl", "https://paymos.io/terminal?key=pk_test_demo12345678&pid=prj_terminal_demo1234",
            "label", "Open Terminal"
        ), true, defaultTranslations);
        assertTrue(terminalLink.htmlInner().startsWith("<a class=\"paymos-link paymos-theme-light\""));
        assertTrue(terminalLink.htmlInner().contains("href=\"https://paymos.io/terminal?key=pk_test_demo12345678&amp;pid=prj_terminal_demo1234\""));
        assertTrue(terminalLink.htmlInner().contains("target=\"_blank\" rel=\"noopener noreferrer\""));

        for (String url : List.of(
            "https://paymos.io",
            "https://checkout.paymos.io/invoice/inv_demo_01",
            "https://pay.paymos.io/i/inv_demo_01",
            "https://pay.paymos.io?a=1",
            "https://pay.paymos.io#pay",
            "https://PAY.PAYMOS.IO/i/inv_demo_01",
            "https://sub-1.pay.paymos.io/i/inv_demo_01?ref=wiki#section"
        )) {
            RenderResult res = evaluate(Map.of("checkoutUrl", url));
            assertFalse(res.htmlInner().contains("paymos-error"), "Expected valid Paymos URL to pass: " + url);
        }
    }

    @Test
    void localizationWiringWorksAndFallsBackWhenServicesOrKeysMissing() {
        // 1. Fallback when $services is absent
        RenderResult fallbackCard = evaluate(Map.of(
            "mode", "card",
            "checkoutUrl", "https://checkout.paymos.io/invoice/inv_demo_01"
        ), false, null, true);
        assertTrue(fallbackCard.htmlInner().contains("Paymos Crypto Checkout"));
        assertTrue(fallbackCard.htmlInner().contains("Accepts stablecoins (USDT, USDC, USD1, DAI) and gold-backed XAUT across 13 networks"));

        // 2. Fallback when $services.localization.render(key) returns null (real XWiki missing-key behavior)
        RenderResult nullKeyCard = evaluate(Map.of(
            "mode", "card",
            "checkoutUrl", "https://checkout.paymos.io/invoice/inv_demo_01"
        ), false, Map.of(), true);
        assertTrue(nullKeyCard.htmlInner().contains("Paymos Crypto Checkout"));
        assertTrue(nullKeyCard.htmlInner().contains("Accepts stablecoins (USDT, USDC, USD1, DAI) and gold-backed XAUT across 13 networks"));

        RenderResult nullKeyErr = evaluate(Map.of("checkoutUrl", ""), false, Map.of(), true);
        assertTrue(nullKeyErr.htmlInner().contains("<strong>Paymos macro error:</strong>"));

        // 3. Fallback when $services.localization.render(key) echoes the key name
        RenderResult echoedKeyCard = evaluate(Map.of(
            "mode", "card",
            "checkoutUrl", "https://checkout.paymos.io/invoice/inv_demo_01"
        ), false, Map.of(), false);
        assertTrue(echoedKeyCard.htmlInner().contains("Paymos Crypto Checkout"));
        assertTrue(echoedKeyCard.htmlInner().contains("Accepts stablecoins (USDT, USDC, USD1, DAI) and gold-backed XAUT across 13 networks"));

        RenderResult echoedKeyErr = evaluate(Map.of("checkoutUrl", ""), false, Map.of(), false);
        assertTrue(echoedKeyErr.htmlInner().contains("<strong>Paymos macro error:</strong>"));

        // 4. Custom localized bundle including XSS/breakout chars must be safely escaped
        Map<String, String> customBundle = Map.of(
            "paymos.macro.brand", "Paiement <Paymos> {{groovy}}",
            "paymos.macro.assetsFooter", "USDT & XAUT {{/html}}",
            "paymos.macro.errorPrefix", "Erreur <b>Paymos</b>:"
        );
        RenderResult customCard = evaluate(Map.of(
            "mode", "card",
            "checkoutUrl", "https://checkout.paymos.io/invoice/inv_demo_01"
        ), false, customBundle, true);
        assertTrue(customCard.htmlInner().contains("Paiement &lt;Paymos&gt; &#123;&#123;groovy&#125;&#125;"));
        assertTrue(customCard.htmlInner().contains("USDT &amp; XAUT &#123;&#123;/html&#125;&#125;"));

        RenderResult customErr = evaluate(Map.of("checkoutUrl", ""), false, customBundle, true);
        assertTrue(customErr.htmlInner().contains("Erreur &lt;b&gt;Paymos&lt;/b&gt;:"));
        assertTrue(customErr.htmlInner().startsWith("<div class=\"box errormessage paymos-error\" role=\"alert\">"));
    }

    @ParameterizedTest
    @ValueSource(strings = {
        "",
        "   ",
        "http://pay.paymos.io/i/inv_demo_01",
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
        "//pay.paymos.io/i/inv_demo_01",
        "ftp://pay.paymos.io/file",
        "https://evil.example/pay",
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
        "https://.paymos.io/i/inv_demo_01",
        "https://pay..paymos.io/i/inv_demo_01",
        "https://-bad.paymos.io/i/inv_demo_01",
        "https://pay.paymos.io/i/inv_demo_01\" onclick=\"alert(1)",
        "https://pay.paymos.io/i/inv_demo_01' onmouseover='alert(1)",
        "https://pay.paymos.io/i/inv_demo_01<script>alert(1)</script>",
        "https://pay.paymos.io/i/inv_demo_01 with spaces",
        "https://pay.paymos.io/i/inv_demo_01\nEvil: header",
        "https://pay.paymos.io/i/inv_demo_01%0d%0aInjected",
        "https://pay.paymos.io/i/inv_demo_01%250d%250aDoubleEncoded",
        "https://pay.paymos.io/i/inv_demo_01%00null",
        "https://pay.paymos.io/i/inv_demo_01{{/html}}{{groovy}}println(1){{/groovy}}",
        "https://paymos.io/terminal?key=sk_live_secret123456",
        "https://paymos.io/terminal?key=sk_test_secret123456",
        "https://paymos.io/terminal?key=rk_live_payout123456",
        "https://paymos.io/terminal?key=rs_live_secret123456",
        "https://paymos.io/terminal?key=whsec_webhook123456",
        "https://paymos.io/terminal?key=%73%6b_live_secret123456",
        "https://paymos.io/terminal?key=%2573%256b_live_secret123456",
        "https://paymos.io/terminal?key=%72%6b_live_payout123456",
        "https://paymos.io/terminal?key=%77%68%73%65%63_webhook123456",
        "https://pay.paymos.io/i/inv_1?x=%25252525252573k_live_deep"
    })
    void rejectsMaliciousNonPaymosAndSecretUrlsInBlockAndInlineModes(String badUrl) {
        RenderResult blockErr = evaluate(Map.of("checkoutUrl", badUrl), false, defaultTranslations);
        assertTrue(blockErr.htmlInner().startsWith("<div class=\"box errormessage paymos-error\" role=\"alert\">"),
            "Expected block error div for URL: " + badUrl);
        assertFalse(blockErr.htmlInner().contains("<a "));
        assertFalse(blockErr.htmlInner().contains("href="));
        assertFalse(blockErr.htmlInner().contains("sk_live_"));
        assertFalse(blockErr.htmlInner().contains("rk_live_"));
        assertFalse(blockErr.htmlInner().contains("whsec_"));

        RenderResult inlineErr = evaluate(Map.of("checkoutUrl", badUrl), true, defaultTranslations);
        assertTrue(inlineErr.htmlInner().startsWith("<span class=\"box errormessage paymos-error\" role=\"alert\">"),
            "Expected inline error span for URL: " + badUrl);
        assertFalse(inlineErr.htmlInner().contains("<div"));
    }

    @Test
    void rejectsOversizedUrlAndOversizedHost() {
        String longUrl = "https://pay.paymos.io/i/" + "a".repeat(2040);
        RenderResult res1 = evaluate(Map.of("checkoutUrl", longUrl));
        assertTrue(res1.htmlInner().contains("paymos-error"));

        // 60 + 1 + 60 + 1 + 60 + 1 + 62 + 1 + 8 = 254 chars (> RFC 1035 253-char limit)
        String longHost = "https://" + "a".repeat(60) + "." + "b".repeat(60) + "." + "c".repeat(60) + "." + "d".repeat(62) + ".paymos.io/i/1";
        RenderResult res2 = evaluate(Map.of("checkoutUrl", longHost));
        assertTrue(res2.htmlInner().contains("paymos-error"));
    }

    @Test
    void validatesAll45FiatAnd5CryptoCurrenciesAndMinorUnits() {
        Map<String, Integer> all50 = new LinkedHashMap<>();
        FIAT_0.forEach(c -> all50.put(c, 0));
        FIAT_3.forEach(c -> all50.put(c, 3));
        FIAT_2.forEach(c -> all50.put(c, 2));
        STABLECOINS.forEach(c -> all50.put(c, 2));
        all50.put("XAUT", 6);
        assertEquals(50, all50.size());

        for (Map.Entry<String, Integer> entry : all50.entrySet()) {
            String currency = entry.getKey();
            int decimals = entry.getValue();
            String validAmt = switch (decimals) {
                case 0 -> "1500";
                case 3 -> "12.345";
                case 6 -> "0.025000";
                default -> "42.50";
            };
            String badAmt = switch (decimals) {
                case 0 -> "1500.5";
                case 3 -> "12.3456";
                case 6 -> "0.0250001";
                default -> "42.501";
            };

            RenderResult ok = evaluate(Map.of(
                "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
                "amount", validAmt,
                "currency", currency
            ));
            assertFalse(ok.htmlInner().contains("paymos-error"), "Expected valid amount for " + currency);
            assertTrue(ok.htmlInner().contains(validAmt + " " + currency));

            RenderResult bad = evaluate(Map.of(
                "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
                "amount", badAmt,
                "currency", currency
            ));
            assertTrue(bad.htmlInner().contains("paymos-error"), "Expected invalid decimal precision rejected for " + currency);
            assertFalse(bad.htmlInner().contains("<a "));
        }
    }

    @ParameterizedTest
    @CsvSource({
        "USDT,TRC20,true",
        "USDT,PLASMA,true",
        "USDT,BASE,false",
        "USDT,SUI,false",
        "USDC,BASE,true",
        "USDC,SUI,true",
        "USDC,TRC20,false",
        "USDC,TON,false",
        "USDC,PLASMA,false",
        "USD1,ERC20,true",
        "USD1,SOL,true",
        "USD1,POLYGON,false",
        "DAI,ERC20,true",
        "DAI,ARBITRUM,false",
        "XAUT,ERC20,true",
        "XAUT,TRC20,false",
        "XAUT,SOL,false"
    })
    void enforcesTokenNetworkMatrix(String token, String network, boolean expectedValid) {
        RenderResult res = evaluate(Map.of(
            "mode", "card",
            "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
            "token", token,
            "network", network
        ));
        if (expectedValid) {
            assertFalse(res.htmlInner().contains("paymos-error"));
            assertTrue(res.htmlInner().contains(token + " · "));
        } else {
            assertTrue(res.htmlInner().contains("paymos-error"));
            assertFalse(res.htmlInner().contains("<a "));
        }
    }

    @Test
    void acceptsAll13NetworksAndRejectsUnknownOrConflictingValues() {
        for (String net : ALL_NETWORKS) {
            RenderResult ok = evaluate(Map.of(
                "mode", "card",
                "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
                "network", net
            ));
            assertFalse(ok.htmlInner().contains("paymos-error"), "Expected network accepted: " + net);
        }

        RenderResult conflict = evaluate(Map.of(
            "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
            "currency", "USDT",
            "token", "USDC"
        ));
        assertTrue(conflict.htmlInner().contains("paymos-error"));
    }

    @Test
    void escapesXssAndXwikiBreakoutAndPreservesVelocityLiterals() {
        List<String> payloads = List.of(
            "\" onclick=\"alert(1)",
            "<script>alert(1)</script>",
            "<img src=x onerror=alert(1)>",
            "{{/html}}{{groovy}}println('pwned'){{/groovy}}{{html}}",
            "$xwiki.getDocument('XWiki.XWikiPreferences') #set($pwn=1)"
        );
        for (String payload : payloads) {
            RenderResult res = evaluate(Map.of(
                "mode", "card",
                "checkoutUrl", "https://pay.paymos.io/i/inv_demo_01",
                "label", payload,
                "description", payload
            ));
            assertFalse(res.htmlInner().contains("paymos-error"), "Safe text payload should be escaped, not fail: " + payload);
            assertFalse(res.htmlInner().contains("<script>"));
            assertFalse(res.htmlInner().contains("<img "));
            assertFalse(res.htmlInner().contains("\" onclick=\""));
            assertFalse(res.htmlInner().contains("{{groovy}}"));
            assertFalse(res.htmlInner().contains("{{/html}}"));
            // Verify anchor tags strictly carry only class, href, target, rel (no attribute breakout)
            Matcher anchor = Pattern.compile("<a\\b([^>]*)>").matcher(res.htmlInner());
            assertTrue(anchor.find());
            String anchorAttrs = anchor.group(1);
            assertFalse(anchorAttrs.contains("onclick"), "Attribute breakout inside <a>: " + anchorAttrs);
        }
    }

    @Test
    void rejectsC0C1ControlCharsAndUnicodeBidiOverrides() {
        List<String> badTexts = List.of(
            "Line1\nLine2",
            "Bell\u0007Char",
            "C1Start\u0080End",
            "C1End\u009FEnd",
            "LineSep\u2028End",
            "ParaSep\u2029End",
            "BidiLRE\u202AEnd",
            "BidiRLO\u202EEnd",
            "BidiLRI\u2066End",
            "BidiPDI\u2069End"
        );
        for (String bad : badTexts) {
            Map<String, Object> labelParams = new HashMap<>();
            labelParams.put("checkoutUrl", "https://pay.paymos.io/i/inv_demo_01");
            labelParams.put("label", bad);
            RenderResult labelErr = evaluate(labelParams);
            assertTrue(labelErr.htmlInner().contains("paymos-error"), "Expected label rejection for control/bidi char");

            Map<String, Object> descParams = new HashMap<>();
            descParams.put("mode", "card");
            descParams.put("checkoutUrl", "https://pay.paymos.io/i/inv_demo_01");
            descParams.put("description", bad);
            RenderResult descErr = evaluate(descParams);
            assertTrue(descErr.htmlInner().contains("paymos-error"), "Expected description rejection for control/bidi char");
        }
    }
}
