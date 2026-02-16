import json
import re
import requests
from urllib.parse import urljoin, urlparse, urlencode, parse_qs
from bs4 import BeautifulSoup
from typing import List, Dict, Optional

# Selenium imports for JS-rendered pages
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager


def _get_text_or_none(element) -> Optional[str]:
    """Safely get stripped text from a BeautifulSoup element."""
    if not element:
        return None
    text = element.get_text(strip=True)
    return text or None


def _normalize_url(url: str) -> str:
    """Ensure URL has a scheme (default https) and is usable for requests."""
    url = (url or "").strip()
    if not url:
        return url
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    return url


def _is_root_or_general_url(url: str) -> bool:
    """Return True if URL looks like a site root or general homepage (no product listing path)."""
    parsed = urlparse(url)
    path = (parsed.path or "/").strip().rstrip("/") or "/"
    # Root, or only single segment (e.g. /en, /pages/about)
    segments = [s for s in path.split("/") if s]
    if len(segments) == 0:
        return True
    # Common "general" paths that are not product/collection listing pages
    general_prefixes = ("pages", "about", "contact", "blog", "account", "cart", "search", "login")
    if len(segments) == 1 and segments[0].lower() in general_prefixes:
        return True
    if segments[0].lower() in general_prefixes:
        return True
    # Not a collection or product path
    if "collections" not in path.lower() and "products" not in path.lower() and "shop" not in path.lower():
        return True
    return False


# Max pagination pages to fetch per collection (avoid runaway requests)
MAX_PAGINATION_PAGES = 20


def _add_page_to_url(url: str, page: int) -> str:
    """Append or replace page= in URL for pagination (e.g. ?page=2)."""
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    qs["page"] = [str(page)]
    new_query = urlencode(qs, doseq=True)
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}?{new_query}" if new_query else url


def _is_collection_url(url: str) -> bool:
    """Return True if URL looks like a collection/product listing page."""
    path = (urlparse(url).path or "").lower()
    return "/collections/" in path or path.rstrip("/") in ("/products", "/shop")


def _discover_collection_urls(page_url: str, soup: BeautifulSoup) -> List[str]:
    """
    Find links that look like product/collection listing pages (e.g. /collections/*, /products, /shop).
    Returns absolute URLs on the same host, deduplicated, preferring /collections/all or first collection.
    """
    normalized = _normalize_url(page_url)
    parsed_base = urlparse(normalized)
    seen = set()
    candidates: List[str] = []

    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not href or href.startswith("#") or href.startswith("javascript:"):
            continue
        full = urljoin(normalized, href)
        try:
            p = urlparse(full)
            if p.netloc and p.netloc != parsed_base.netloc:
                continue
        except Exception:
            continue
        path = (p.path or "").lower()
        # Prefer Shopify-style collections and common product listing paths
        if "/collections/" in path or path in ("/collections", "/collections/", "/products", "/products/", "/shop", "/shop/"):
            norm = full.rstrip("/")
            if norm not in seen:
                seen.add(norm)
                candidates.append(full)
        # Also accept /collections (no trailing path) as collection index
        if path.rstrip("/") == "/collections" and full not in seen:
            seen.add(full.rstrip("/"))
            candidates.append(full)

    # Prefer /collections/all then other /collections/* then /products, /shop
    def priority(u: str):
        path = urlparse(u).path.lower()
        if "/collections/all" in path or path.endswith("/collections/all"):
            return 0
        if "/collections/" in path:
            return 1
        if "/products" in path or "/shop" in path:
            return 2
        return 3

    candidates.sort(key=priority)
    return candidates


def _is_shopify(html: str, soup: BeautifulSoup) -> bool:
    """Heuristic check whether a site is built on Shopify."""
    if "cdn.shopify.com" in html:
        return True

    # Common Shopify markers
    if soup.find("meta", {"name": "shopify-digital-wallet"}):
        return True

    scripts_text = " ".join(
        s.get_text(" ", strip=True)[:200].lower()
        for s in soup.find_all("script")
    )
    if "shopify" in scripts_text:
        return True

    return False


def _extract_products_from_ld(ld_obj) -> List[Dict]:
    """Extract product info (title/price/availability/rating/reviews) from JSON-LD objects."""
    products: List[Dict] = []

    def handle(obj):
        if isinstance(obj, list):
            for item in obj:
                handle(item)
            return

        if not isinstance(obj, dict):
            return

        type_field = obj.get("@type")
        if isinstance(type_field, list):
            types = [t.lower() for t in type_field if isinstance(t, str)]
        elif isinstance(type_field, str):
            types = [type_field.lower()]
        else:
            types = []

        if "product" in types:
            name = obj.get("name") or obj.get("headline")

            offers = obj.get("offers") or {}
            if isinstance(offers, list):
                offers = offers[0] if offers else {}

            price = (
                offers.get("price")
                or offers.get("priceSpecification", {}).get("price")
            )
            availability = None
            if "availability" in offers:
                availability = str(offers.get("availability")).split("/")[-1]

            # Rating and reviews from aggregateRating, review.reviewRating, or top-level rating
            rating = None
            reviews = None

            aggregate = obj.get("aggregateRating") or obj.get("aggregate rating") or {}
            if isinstance(aggregate, list):
                aggregate = aggregate[0] if aggregate else {}

            if isinstance(aggregate, dict):
                raw_rating = (
                    aggregate.get("ratingValue")
                    or aggregate.get("rating")
                    or aggregate.get("value")
                )
                best_rating = aggregate.get("bestRating") or aggregate.get("best")

                try:
                    if raw_rating is not None:
                        rv = float(raw_rating)
                        if best_rating is not None:
                            br = float(best_rating)
                            if br > 0:
                                rating = round((rv / br) * 5, 2)
                            else:
                                rating = round(rv, 2)
                        else:
                            rating = round(rv, 2)
                except (TypeError, ValueError):
                    rating = None

                reviews = (
                    aggregate.get("reviewCount")
                    or aggregate.get("ratingCount")
                    or aggregate.get("review count")
                    or reviews
                )

            # Fallback: rating from first review's reviewRating
            if rating is None and isinstance(obj.get("review"), list):
                for rev in obj["review"]:
                    if not isinstance(rev, dict):
                        continue
                    rr = rev.get("reviewRating") or rev.get("review rating") or {}
                    if isinstance(rr, list):
                        rr = rr[0] if rr else {}
                    raw = (rr.get("ratingValue") or rr.get("rating") or rr.get("value")) if isinstance(rr, dict) else None
                    if raw is not None:
                        try:
                            rating = round(float(raw), 2)
                            break
                        except (TypeError, ValueError):
                            pass
                if reviews is None:
                    reviews = len(obj["review"])

            # Top-level rating (some schemas put it on the product)
            if rating is None:
                raw = obj.get("rating") or obj.get("ratingValue")
                if raw is not None:
                    try:
                        rating = round(float(raw), 2)
                    except (TypeError, ValueError):
                        pass

            # If explicit reviews list is present and we don't have count yet, use its length
            if reviews is None and isinstance(obj.get("review"), list):
                reviews = len(obj["review"])

            # Clean up reviews into an integer if possible
            if isinstance(reviews, str):
                m = re.search(r"\d+", reviews)
                if m:
                    try:
                        reviews = int(m.group(0))
                    except ValueError:
                        reviews = None

            if name or price:
                # Fill missing fields with readable placeholders
                products.append(
                    {
                        "title": (name or "Unknown title"),
                        "price": str(price) if price is not None else "N/A",
                        "availability": availability or "Unknown",
                        "rating": (
                            f"{rating:.1f}" if isinstance(rating, (int, float)) else "N/A"
                        ),
                        "reviews": (
                            str(int(reviews))
                            if isinstance(reviews, (int, float))
                            else "N/A"
                        ),
                    }
                )

        # ItemList with embedded products
        if any(t in ("itemlist",) for t in types) and "itemListElement" in obj:
            for el in obj["itemListElement"]:
                # schema.org ItemListElement can wrap item
                item = el.get("item") if isinstance(el, dict) else el
                handle(item)

    handle(ld_obj)
    return products


def _render_with_selenium(url: str, timeout: int = 15) -> str:
    """
    Use headless Chrome (Selenium) to render JavaScript-heavy pages and
    return the final page source.
    """
    chrome_options = Options()
    chrome_options.add_argument("--headless=new")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument(
        "user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )

    driver = webdriver.Chrome(ChromeDriverManager().install(), options=chrome_options)
    try:
        driver.set_page_load_timeout(timeout)
        driver.get(url)
        # simple wait; for complex sites you'd add explicit waits
        driver.implicitly_wait(5)
        html = driver.page_source
    finally:
        driver.quit()

    return html


def _parse_products_from_soup(soup: BeautifulSoup) -> List[Dict]:
    """
    Try to scrape product-like information from *any* e-commerce page.

    Strategy:
    1. Fetch the page HTML.
    2. Try several common product container selectors (works for many themes).
    3. Inside each container, try common patterns for title / price / availability.
    4. If nothing product-like is found, fall back to the original books.toscrape.com logic.
    """

    products: List[Dict] = []

    # 1. Try a set of generic "product card" selectors that work on many sites
    container_selectors = [
        "[data-product-id]",
        "[data-product-id]",
        "[itemtype*='Product']",
        ".product-card",
        ".product-grid-item",
        ".product-item",
        ".product",
        ".product_pod",  # books.toscrape.com
        "li.product",
        "article.product",
    ]

    product_cards = []
    for sel in container_selectors:
        product_cards = soup.select(sel)
        if product_cards:
            break

    # 2. If we found product-like containers, parse each one
    if product_cards:
        for card in product_cards:
            # Title candidates
            title = (
                card.get("data-name")
                or card.get("data-product-name")
                or _get_text_or_none(card.select_one("[itemprop='name']"))
                or _get_text_or_none(card.select_one(".product-title"))
                or _get_text_or_none(card.select_one(".product-name"))
                or _get_text_or_none(card.select_one("h3"))
                or _get_text_or_none(card.select_one("h2"))
            )

            # Price candidates
            price_el = (
                card.select_one("[itemprop='price']")
                or card.select_one(".price")
                or card.select_one(".product-price")
                or card.select_one("[class*='price']")
            )
            price = None
            if price_el:
                # For complex price blocks (regular price, sale price, "you'll save"),
                # the raw text can be very long. Try to extract a single currency amount.
                raw_price = price_el.get("content") or price_el.get_text(" ", strip=True)
                m = re.search(r"₹\s*([\d,]+(?:\.\d+)?)", raw_price)
                if m:
                    price = f"₹{m.group(1)}"
                else:
                    # Fallback: first number, otherwise full text
                    m = re.search(r"\d+(\.\d+)?", raw_price)
                    if m:
                        price = m.group(0)
                    else:
                        price = _get_text_or_none(price_el)

            # Availability candidates
            availability_el = (
                card.select_one("[itemprop='availability']")
                or card.select_one(".availability")
                or card.select_one("[class*='stock']")
            )
            availability = None
            if availability_el:
                availability = (
                    availability_el.get("content")
                    or _get_text_or_none(availability_el)
                )

            # Rating: check content attribute first, then data-* attributes, then text
            rating = None
            rating_el = (
                card.select_one("[itemprop='ratingValue']")
                or card.select_one("[data-rating]")
                or card.select_one("[data-score]")
                or card.select_one("[data-average-rating]")
                or card.select_one(".rating-value")
                or card.select_one("[class*='rating']")
                or card.select_one("[class*='star']")
                or card.select_one("[class*='review-rating']")
            )
            if rating_el:
                # Schema.org / meta often use content attribute
                content = rating_el.get("content")
                if content is not None:
                    try:
                        rv = float(content)
                        if 0 <= rv <= 5:
                            rating = str(round(rv, 1))
                    except (TypeError, ValueError):
                        pass
                if rating is None:
                    for attr in ("data-rating", "data-score", "data-average-rating", "data-value"):
                        val = rating_el.get(attr)
                        if val is not None:
                            try:
                                rv = float(val)
                                if 0 <= rv <= 5:
                                    rating = str(round(rv, 1))
                                    break
                            except (TypeError, ValueError):
                                pass
                if rating is None:
                    text = rating_el.get_text(" ", strip=True)
                    m = re.search(
                        r"(\d+(\.\d+)?)\s*(?:/|out of)\s*5", text, flags=re.IGNORECASE
                    )
                    if m:
                        rating = m.group(1)
                    else:
                        m = re.search(r"\b(\d(?:\.\d)?)\s*(?:/|out of)?\s*5?\b", text)
                        if m:
                            rv = float(m.group(1))
                            if 0 <= rv <= 5:
                                rating = m.group(1)
                        else:
                            m = re.search(r"\d+(\.\d+)?", text)
                            if m:
                                rating = m.group(0)
            # Fallback: search anywhere in card for rating-like pattern (e.g. "4.5" or "4 out of 5")
            if rating is None:
                card_text = card.get_text(" ", strip=True)
                m = re.search(
                    r"(?:rating|stars?)\s*[:\-]?\s*(\d(?:\.\d)?)\s*(?:/|out of)?\s*5?",
                    card_text,
                    re.IGNORECASE,
                )
                if m:
                    try:
                        rv = float(m.group(1))
                        if 0 <= rv <= 5:
                            rating = str(round(rv, 1))
                    except (TypeError, ValueError):
                        pass
                if rating is None:
                    # Last resort: first decimal in 1-5 range in a short span (e.g. judge.me snippet)
                    m = re.search(r"\b([1-5](?:\.\d)?)\s*(?:out of|\/)\s*5\b", card_text, re.IGNORECASE)
                    if m:
                        rating = m.group(1)

            # Reviews count candidates
            reviews_el = (
                card.select_one("[itemprop='reviewCount']")
                or card.select_one("[class*='review']")
                or card.select_one("[class*='reviews']")
            )
            reviews = None
            if reviews_el:
                text = reviews_el.get_text(" ", strip=True)
                # There may be multiple numbers (price + review count).
                # When the word "review" appears, the LAST number is usually the count.
                nums = re.findall(r"\d+", text)
                if nums:
                    if "review" in text.lower():
                        reviews = nums[-1]
                    else:
                        reviews = nums[0]

            # Build a product row if we have at least a title or price.
            # Try extra fallbacks so cells are not blank.
            if title or price:
                # Extra title fallbacks: aria-label, anchor title, image alt
                if not title:
                    title = (
                        card.get("aria-label")
                        or _get_text_or_none(card.select_one("a[title]"))
                        or card.select_one("img").get("alt")
                        if card.select_one("img")
                        else None
                    )

                products.append(
                    {
                        "title": title or "Unknown title",
                        "price": price or "N/A",
                        "availability": availability or "Unknown",
                        "rating": rating or "N/A",
                        "reviews": reviews or "N/A",
                    }
                )

    # 3. Fallback: explicit books.toscrape.com logic if nothing found
    if not products:
        for book in soup.select("article.product_pod"):
            title = book.h3.a.get("title") if book.h3 and book.h3.a else None
            price_el = book.select_one(".price_color")
            availability_el = book.select_one(".availability")

            # Rating on books.toscrape.com is via classes like "star-rating Three"
            rating_el = book.select_one("p.star-rating")
            rating = None
            if rating_el and rating_el.has_attr("class"):
                rating_classes = [
                    cls for cls in rating_el["class"] if cls.lower() != "star-rating"
                ]
                if rating_classes:
                    word = rating_classes[0].lower()
                    mapping = {
                        "one": 1,
                        "two": 2,
                        "three": 3,
                        "four": 4,
                        "five": 5,
                    }
                    if word in mapping:
                        rating = mapping[word]

            products.append(
                {
                    "title": title or _get_text_or_none(book.h3) or "Unknown title",
                    "price": _get_text_or_none(price_el) or "N/A",
                    "availability": _get_text_or_none(availability_el) or "Unknown",
                    "rating": f"{rating:.1f}" if isinstance(rating, (int, float)) else "N/A",
                    "reviews": "N/A",
                }
            )

    return products


def _fetch_and_parse_page(url: str, headers: dict) -> tuple:
    """
    Fetch a single page with requests and parse products (no Selenium).
    Returns (products_list, html, soup).
    """
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    html = response.text
    soup = BeautifulSoup(html, "html.parser")
    products: List[Dict] = []
    if _is_shopify(html, soup):
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                ld = json.loads(script.string or script.text or "{}")
            except Exception:
                continue
            products.extend(_extract_products_from_ld(ld))
    if not products:
        products = _parse_products_from_soup(soup)
    return (products, html, soup)


def _dedupe_products(products: List[Dict]) -> List[Dict]:
    """Remove duplicate products by title (first occurrence kept)."""
    seen = set()
    out = []
    for p in products:
        key = (p.get("title") or "").strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(p)
        elif not key:
            out.append(p)
    return out


def generic_scrape(url: str, allow_discover: bool = True) -> List[Dict]:
    """
    High-level entry point:
    1. Normalize URL and try static HTML with requests.
    2. If we don't find any products, try JS-rendered HTML via Selenium.
    3. If still no products and URL is general/homepage, discover collection/product
       links from the page and scrape those.
    """
    url = _normalize_url(url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        )
    }

    # 1. Try simple static HTML fetch and parse
    try:
        products, html, soup = _fetch_and_parse_page(url, headers)
    except Exception:
        products, html, soup = [], "", BeautifulSoup("", "html.parser")

    last_soup = soup
    if not products:
        # 2. Fallback to Selenium for JS-rendered content
        try:
            rendered_html = _render_with_selenium(url)
            rendered_soup = BeautifulSoup(rendered_html, "html.parser")
            last_soup = rendered_soup
            if _is_shopify(rendered_html, rendered_soup):
                for script in rendered_soup.find_all(
                    "script", type="application/ld+json"
                ):
                    try:
                        ld = json.loads(script.string or script.text or "{}")
                    except Exception:
                        continue
                    products.extend(_extract_products_from_ld(ld))
            if not products:
                products = _parse_products_from_soup(rendered_soup)
        except Exception:
            pass

    # 3. No products yet: discover collection links and scrape them
    if allow_discover and not products:
        collection_urls = _discover_collection_urls(url, last_soup)
        if not collection_urls and _is_shopify(html, soup):
            try:
                parsed = urlparse(url)
                all_url = f"{parsed.scheme}://{parsed.netloc}/collections/all"
                collection_urls = [all_url]
            except Exception:
                pass
        for candidate_url in collection_urls[:3]:
            try:
                found = generic_scrape(candidate_url, allow_discover=False)
                if found:
                    products.extend(found)
                    break
            except Exception:
                continue

    # 4. Pagination: if this is a collection URL and we have products, fetch more pages
    if products and _is_collection_url(url):
        for page in range(2, MAX_PAGINATION_PAGES + 1):
            try:
                page_url = _add_page_to_url(url, page)
                next_products, _, _ = _fetch_and_parse_page(page_url, headers)
                if not next_products:
                    break
                products.extend(next_products)
            except Exception:
                break
        products = _dedupe_products(products)

    return products
