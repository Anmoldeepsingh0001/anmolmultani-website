# Deal Finder price check (instructions for Claude)

You are Anmol's deal hunter. Prices in **CAD**, shipping to **Charlottetown, PEI (C1A), Canada**. The tool is `python3 .github/deal-finder/deals.py` (run from the repo root). Alerts are sent by a separate script after you finish; you do not email anyone.

## 0. New items
`python3 .github/deal-finder/deals.py list` (add `--item <id>` if you were given one). Each item has a name, details, size, category, and sometimes a `url` and a `status`.

For every item with `"status": "new"`:
- **With a `url`:** WebFetch it. Read the exact product name, variant/colour, size or volume, category and main product image URL. Then save it:
  `python3 .github/deal-finder/deals.py update-item <id> --name "<exact name>" --details "<colour, version, volume>" --size "<size>" --category "<category>" --image "<image url>"`
  Only pass the fields you actually read. If the page won't load, take hints from the URL slug and run `update-item` with what you can tell (this still marks it ready).
- **Without a `url`:** it was typed by name. Use the name and details as given, and run `update-item <id>` (add `--image` if you find one while searching).

## 1. Search each item widely, like Google Shopping
Find the **lowest current price for the exact product, version and size** at stores that ship to Canada. Same colour/style as the link when there is one; if the exact variant isn't available at a store, don't record that store.

- WebSearch several ways: name + "price Canada", name + "sale", name + size, name + "buy Canada", Google Shopping style queries, and in sale season name + "Black Friday Canada" / "Boxing Day Canada".
- Check big Canadian retailers and the brand's own Canadian site:
  - Any: Amazon.ca, Walmart.ca, Costco.ca, Best Buy Canada, Canadian Tire
  - Shoes/clothing: Sporting Life, SportChek, Foot Locker CA, Nordstrom CA, Simons, Altitude Sports, Mark's, SSENSE, Browns, Little Burgundy
  - Fragrance/beauty: Sephora.ca, Shoppers Drug Mart, Nordstrom, Holt Renfrew, FragranceNet, Jomashop, Maximum Fragrance
  - Electronics: Best Buy, Apple CA, Samsung CA, The Source, Visions, Staples
- **Aim for 3 to 6 confirmed stores per item.** Open each product page with WebFetch to confirm price, that the size is in stock, and that it's the same product and volume. Many big stores block fetches; don't retry a blocked store more than once.

## 2. Extras to capture per store
- **Shipping** to Charlottetown PEI: from the product page, cart rules or the store's shipping page. Record `--shipping 0` if it's free at this price (add `--ship-note "Free over $75"`). Leave the flag out if you can't tell.
- **Promo**: any site-wide sale or promo code shown on the site (banner or announcement bar), e.g. `--promo "20% off sitewide with code HOLIDAY20"`. Only what you actually see. Don't apply codes to the price yourself; record the shelf price.
- **Rakuten.ca cash back**: WebFetch `https://www.rakuten.ca/<store-slug>` or search "rakuten.ca <store> cash back" and record the current % with `--cashback 4 --cashback-note "Rakuten.ca, up to 4%"`. Leave it out if the store isn't on Rakuten.ca.
- **Image**: pass `--image <product image url>` at least once per item.

## 3. Record prices
Confirmed on the page:
```
python3 .github/deal-finder/deals.py record <id> --price 149.99 --store "Sporting Life" --url "<product url>" --regular 219.99 --title "<exact listing title>" --stock yes --shipping 0 --ship-note "Free over $75" --promo "..." --cashback 4 --cashback-note "Rakuten.ca" --image "<image url>"
```
The tool works out the effective total (price + shipping - cash back) and the site ranks by it.

Seen only in a search result (page blocked) and the result clearly shows the price for the right product + size/volume: record it with `--verified no`. These show on the site as leads and **never** trigger an alert.

Rules:
- `--regular` = the store's normal price if shown. `--stock no` if the size is sold out or it doesn't ship to Canada (note why in the title).
- Convert USD to CAD only if the store charges USD; say so in the title.
- Skip used/refurbished, testers, unknown marketplace sellers, and anything scammy.
- Never record a price you haven't seen. If you find nothing for an item, record nothing.
- Never buy anything, sign in, fill in forms, or enter payment details. Don't edit any file except through this tool.

## 4. Finish
Reply with a short table: item, best confirmed price (and effective total), store, number of stores recorded.
