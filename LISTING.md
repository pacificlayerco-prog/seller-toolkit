# Seller Toolkit v3 CANDIDATE — MCPize listing copy (DRAFT, NOT published, $0)
Dec 25, 2026. One $9/mo bundle, 48 tools (35 from v2 + 13 new), server name `seller-toolkit`
(Rodney approval needed before first deploy; names are hard to change).

## Title (dashboard)
Seller Toolkit: 35 Tools — Weekly Audit, Catalog Shipping, TagForge SEO, CSV Preflight, Print Quote (Etsy/eBay/Shopify)

## Short description
Batch-audit 100 orders AND 100 catalog SKUs per call: net/margin with dated
fee tables, DIM-overbill + duplicate-label flags with recoverable-$,
landed cost, free-shipping breakeven, tag cannibalization across your own
shop, listing-health scores, a cleaned import-ready CSV, true 3D-print
cost, and store-page schema audit. No scraping, no logins, nothing stored.

## Long description (paste-ready)
**Your agent does the weekly seller math you keep putting off — in one
call, not 100 prompts.** Paste up to 100 orders, listings, or SKUs (CSV or
JSON). Get dollar-ranked alerts, the math shown, and a saveable template so
next week's run is paste-and-go with a week-over-week delta.

### Weekly Seller Audit (10 tools)
`batch_audit` (100 orders → net/margin, DIM overbill + recoverable-$ +
claim evidence, duplicate labels, $-ranked alerts, delta) ·
`listing_health` (100 listings → fix/reprice/retire/leave) ·
`marketplace_profit`, `required_price`, `fee_compare` (Etsy/eBay/Gumroad
ranked by net kept), `discount_guardrail`, `print_cost`, `break_even`,
`title_cleanup`. Fee rates date-stamped in every result.

### Catalog Shipping + Landed + Free-Shipping (8 tools)
`catalog_audit` (100 SKUs → DIM traps, billed-over-billable, free-shipping
losers, $-ranked alerts, delta; carrier presets incl. USPS 139 since
Jul 2026 over 1 cu ft — most calculators still say 166) · `dim_weight`,
`compare_carriers`, `landed_cost`, `landed_batch` (shared freight allocated
by value/quantity/weight/volume), `free_shipping_threshold` (breakeven +
required conversion lift — a hurdle, not a fake prediction),
`price_for_free_shipping`, `box_fit`.

### TagForge SEO + Listing Health (7 tools)
`audit_shop_seo` (tags/title openings shared by 3+ of YOUR OWN listings —
you competing with yourself), `audit_listing_seo`, `build_tag_set`,
`check_listing_health` / `check_shop_health` / `check_shop_csv` (0–100
buyer-facing score from public fields, inconsistencies flagged, worst-first
fixes), `parse_listing_url`.

### CSV Preflight (1 tool)
`csv_preflight` — paste an Etsy/eBay/Shopify CSV (≤5,000 rows) BEFORE
import: duplicate SKUs, over-limit titles/tags, `$1,299.00` prices,
Excel-mangled SKUs, missing images, formula injection. Every failing row +
a cleaned CSV with safe fixes and an audit trail. Never invents values.

### 3D Print Quote (5 tools)
`print_quote` (true cost: filament + machine + power + labor + failures +
packaging, price solved to the cent after marketplace fees, ladder +
quantity breaks), `batch_quote` (50 parts), `price_check`,
`filament_grams`, `machine_rate`.

### Store SEO / Schema Audit (5 tools)
`audit_store_page` / `audit_store_batch` (≤20 pages of HTML YOU supply —
staging pages OK, nothing fetched), `validate_llms_txt`,
`generate_llms_txt`, `generate_product_schema` (drafts from your facts
only; missing facts = TODOs, never invented). Honest fence: llms.txt is a
proposal Google does not use — scored for AI-agent readiness, not rankings.

### Marketplace Fee Showdown (4 tools, NEW in v3)
`compare_channels` (Etsy/eBay/Amazon FBA/FBM/Shopify/custom ranked by profit
kept; sample $30 item at 100 orders/mo: Shopify $15.44, Etsy $13.70),
`price_for_margin`, `batch_catalog_compare` (100 SKUs, best channel + monthly
$ gain each), `volume_crossover` (Shopify overtakes Etsy at ~19 orders/mo on
fees alone). Traffic/conversion/ads NOT modeled — stated in every result.

### Print Farm Queue (3 tools, NEW in v3)
`schedule_queue` (200 units / 50 printers, material capability, priority,
due times, late flags, utilization), `material_plan` (spool shortfall by
material+color, spools to order, days of cover), `capacity_whatif`.

### Return True-Cost + Inventory Reorder (6 tools, NEW in v3)
`return_cost` (expected profit, monthly/annual drag — sample $546.40/mo at
8% returns), `breakeven_and_uplift`, `policy_compare`, `batch_return_audit`
(100 SKUs ranked by drag), `reorder_plan` (safety stock, reorder point, EOQ,
ABC, urgency for 100 SKUs), `reorder_what_if` (service level x lead time).

### Honest limits
- You supply the data. No scraping, no marketplace login, no search-volume
  or ranking data, no stored profiles — stateless by design.
- IDs and numbers only, never customer names/addresses; PII-looking
  columns are dropped/flagged, never echoed.
- Fee/format/DIM rules are date-stamped estimates; your statement/invoice
  and carrier contract win. Duty rates are yours; not customs/tax advice.
- Not affiliated with or endorsed by Etsy, eBay, or Shopify.
- Built with AI assistance.

## Pricing tiers (Rodney approves on dashboard screen)
- **Free tier** (if dashboard limits allow): single-tool evaluation only,
  tightest limit that still lets a buyer test one batch tool once.
  Exact controls UNVERIFIED until deploy wizard.
- **Standard $9/mo — all 48 tools.** $90/yr if yearly is offered.
- **No Pro tier at launch.** Splitting tools across tiers is unverified on
  MCPize and adds support surface before any demand signal; revisit only
  if subscribers ask / usage data shows a natural split (e.g. $15/mo
  batch-heavy). Raising the $9 anchor now would price against zero proof.
- Keep-math: MCPize 20% → keep **$7.20/sub/mo**; Stripe Connect payout at
  **$50** ≈ 7 sub-months to first cash; 30% → tax bucket.
- Honest anchor: the same audits run pay-per-call on Apify (≈$6.50/mo
  weekly habit); the sub buys agent-native convenience + all 48 tools in
  one server.
- Day-30 rule: 0 paying subs after one listing rewrite → cut to $5/mo
  (floor) once; day-90 kill/park if cumulative <$20.

## Category / tags (pick closest in dashboard wizard)
Category: Business / E-commerce (fallback: Developer Tools).
Tags: etsy, ebay, shopify, seller, fees, shipping, dim-weight, landed-cost,
seo, tags, csv, audit, 3d-printing.

## Reviewer note (trivial-wrapper defense)
Batch tools are the product: 100-row order audits with duplicate/DIM
detection, 100-SKU catalog audits with dated carrier presets, shop-wide
tag cannibalization, 100-listing health scoring, 5,000-row CSV cleaning
with audit trail, 50-part print quoting, 20-page schema audits —
deterministic code, no LLM calls, no external APIs, no stored user data.
Single calculators are supporting cast.
