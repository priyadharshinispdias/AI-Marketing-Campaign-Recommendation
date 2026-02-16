from typing import List, Dict, Any
import math
import statistics


def _to_float(value, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def _to_int(value, default: int = 0) -> int:
    try:
        if value is None:
            return default
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def analyze_products(products: List[Dict[str, Any]], source_url: str) -> Dict[str, Any]:
    """
    Lightweight heuristic-based analysis over scraped products.

    Returns:
        {
          "summary": {...},
          "top_products": [...],
          "platform_recommendations": [...],
          "discount_suggestions": [...],
          "ad_captions": [...]
        }
    """
    if not products:
        return {
            "summary": {"message": "No products found for analysis."},
            "top_products": [],
            "platform_recommendations": [],
            "discount_suggestions": [],
            "ad_captions": [],
        }

    # Compute simple numeric features
    enriched = []
    for p in products:
        rating = _to_float(p.get("rating"), 0.0)  # expected 0–5
        reviews = _to_int(p.get("reviews"), 0)

        # crude price parsing: strip currency and commas
        raw_price = str(p.get("price", "")).replace(",", "")
        price_num = 0.0
        for ch in raw_price:
            if ch.isdigit() or ch in ".-":
                continue
        try:
            # pull first number substring if present
            import re

            m = re.search(r"\d+(\.\d+)?", raw_price)
            if m:
                price_num = float(m.group(0))
        except Exception:
            price_num = 0.0

        # engagement / priority score
        score = rating * (1 + reviews / 10.0)

        enriched.append(
            {
                **p,
                "_rating_num": rating,
                "_reviews_num": reviews,
                "_price_num": price_num,
                "_score": score,
            }
        )

    # Sort by score (best products to promote)
    top_products = sorted(enriched, key=lambda x: x["_score"], reverse=True)[:5]

    # Summary stats
    ratings = [p["_rating_num"] for p in enriched if p["_rating_num"] > 0]
    prices = [p["_price_num"] for p in enriched if p["_price_num"] > 0]

    avg_rating = round(statistics.mean(ratings), 2) if ratings else 0.0
    avg_price = round(statistics.mean(prices), 2) if prices else 0.0

    summary = {
        "source_url": source_url,
        "product_count": len(products),
        "avg_rating": avg_rating,
        "avg_price": avg_price,
    }

    # Structured platform recommendations: platform, why, products to promote, best season
    top_titles = [p.get("title") or "This product" for p in top_products]
    platforms = []

    # Instagram Ads — visual, lifestyle; best for mid–premium, strong ratings
    if avg_rating >= 3.8 or any(p["_price_num"] >= 30 for p in top_products):
        platforms.append({
            "platform": "Instagram Ads",
            "why_choose": (
                "Instagram Ads reach a highly engaged, visually-driven audience. "
                "Ideal for lifestyle and aspirational products with strong imagery. "
                "Use carousel and story ads to showcase multiple products and drive traffic to your store."
            ),
            "products_to_promote": top_titles[:2],
            "best_season": "Holiday (Nov–Dec) and Spring/Summer — peak shopping and new-season demand.",
        })

    # YouTube Ads — higher consideration, demos and storytelling
    if avg_price >= 40 or len(products) >= 5:
        platforms.append({
            "platform": "YouTube Ads",
            "why_choose": (
                "YouTube Ads work best for products that benefit from demonstration or storytelling. "
                "Skippable in-stream and discovery ads help build brand awareness and reach intent-driven viewers. "
                "Use for hero products where you can show quality and use cases in 15–30 seconds."
            ),
            "products_to_promote": top_titles[:2],
            "best_season": "Holiday (Oct–Dec) and Back-to-School (Aug–Sep) — when purchase intent is highest.",
        })

    # Instagram Influencers — social proof and trends
    if avg_rating >= 4.0 and any(p["_reviews_num"] >= 5 for p in top_products):
        platforms.append({
            "platform": "Instagram Influencers",
            "why_choose": (
                "Influencer posts and reels add authenticity and trust. "
                "Choose micro- or macro-influencers whose audience matches your brand. "
                "Strong reviews and ratings give influencers credible content to share and drive conversions."
            ),
            "products_to_promote": top_titles[:3],
            "best_season": "Summer and Holiday — when social feeds are most active and gifting peaks.",
        })

    # TV Ads — mass reach, hero products
    if avg_price >= 50 or (avg_rating >= 4.2 and len(products) >= 10):
        platforms.append({
            "platform": "TV Ads (Connected TV / OTT)",
            "why_choose": (
                "TV-style ads on streaming (OTT/CTV) offer broad reach and premium positioning. "
                "Best for one or two hero products with a clear, simple message. "
                "Use short 15–30 second spots to build brand recall and direct viewers to your site or app."
            ),
            "products_to_promote": top_titles[:1],
            "best_season": "Holiday (Nov–Dec) and major sale events (Black Friday, Prime Day) — when ad spend pays off most.",
        })

    # Facebook Ads — broad reach, mid/low price, impulse
    platforms.append({
        "platform": "Facebook Ads",
        "why_choose": (
            "Facebook Ads offer precise targeting by interest, behavior, and demographics. "
            "Effective for mid- to low-priced products and impulse buys. "
            "Use lead forms, catalog ads, and retargeting to convert warm audiences."
        ),
        "products_to_promote": top_titles[:3],
        "best_season": "Year-round; boost during Black Friday, Valentine’s, and Mother’s Day for seasonal spikes.",
    })

    # Google / Search Ads — high intent
    platforms.append({
        "platform": "Google Ads (Search)",
        "why_choose": (
            "Search ads capture users actively looking for your product or category. "
            "Best for brand and category keywords to convert high-intent traffic. "
            "Combine with Shopping ads to show product images and prices directly in search."
        ),
        "products_to_promote": top_titles[:3],
        "best_season": "Year-round; scale during Holiday and any sale period when search volume increases.",
    })

    # Fallback if nothing added (shouldn't happen with Facebook + Google)
    if not platforms:
        platforms.append({
            "platform": "Instagram + Email",
            "why_choose": "Start with Instagram for awareness and email for retention; refine channels based on results.",
            "products_to_promote": top_titles[:2],
            "best_season": "Year-round.",
        })

    # Discount suggestions for top products
    discount_suggestions = []
    for p in top_products:
        rating = p["_rating_num"]
        reviews = p["_reviews_num"]
        title = p.get("title") or "This product"

        if rating >= 4.5 and reviews >= 20:
            suggestion = (
                f"{title}: bestseller — run a 5–10% limited-time discount and highlight reviews."
            )
        elif rating >= 4.0 and reviews >= 5:
            suggestion = (
                f"{title}: good traction — try a 10–15% discount or bundle with related items."
            )
        else:
            suggestion = (
                f"{title}: low social proof — focus on organic content first, then test small-budget ads."
            )

        discount_suggestions.append(suggestion)

    # Simple AI-like ad captions for top products
    ad_captions = []
    for p in top_products[:3]:
        title = p.get("title") or "this product"
        price = p.get("price") or ""
        rating = p.get("rating") or ""

        base_caption = (
            f"Fall in love with {title} — a timeless piece designed for everyday wear. "
        )
        if rating and rating != "N/A":
            base_caption += f"Rated {rating}/5 by shoppers. "
        if price:
            base_caption += f"Now available at {price}. "
        base_caption += "Tap to shop and elevate your wardrobe. #NewArrivals #ShopNow"

        ad_captions.append(
            {
                "product": title,
                "platform": "Instagram",
                "caption": base_caption,
            }
        )

    return {
        "summary": summary,
        "top_products": [
            {
                "title": p.get("title"),
                "price": p.get("price"),
                "rating": p.get("rating"),
                "reviews": p.get("reviews"),
                "availability": p.get("availability"),
            }
            for p in top_products
        ],
        "platform_recommendations": platforms,
        "discount_suggestions": discount_suggestions,
        "ad_captions": ad_captions,
    }


def compute_sentiment_and_recommendations(
    products: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Estimate positive/negative review counts from aggregate rating and total reviews,
    and return top 5 products to promote based on sentiment and volume.

    Uses heuristic: with average rating R (1–5) and total reviews N,
    positive_est = N * (R-1)/4, negative_est = N * (5-R)/4 (so they sum to N).
    """
    if not products:
        return {
            "products_with_sentiment": [],
            "recommended_to_promote": [],
        }

    products_with_sentiment = []
    for p in products:
        rating = _to_float(p.get("rating"), 0.0)
        reviews = _to_int(p.get("reviews"), 0)

        if reviews <= 0 or rating <= 0:
            positive_est = 0
            negative_est = 0
        else:
            # Map R in [1,5] to positive/negative shares that sum to 1
            positive_ratio = (rating - 1.0) / 4.0 if rating <= 5 else 1.0
            positive_ratio = max(0.0, min(1.0, positive_ratio))
            negative_ratio = (5.0 - rating) / 4.0 if rating >= 1 else 0.0
            negative_ratio = max(0.0, min(1.0, negative_ratio))
            # Normalize so positive + negative = 1 (neutral implied in between)
            total_ratio = positive_ratio + negative_ratio
            if total_ratio > 0:
                positive_ratio /= total_ratio
                negative_ratio /= total_ratio
            positive_est = round(reviews * positive_ratio)
            negative_est = round(reviews * negative_ratio)

        # Promotion score: favor products with many positive reviews (and decent volume)
        if positive_est > 0:
            promote_score = positive_est * (1 + math.log1p(reviews) / 10.0)
        else:
            promote_score = rating * (1 + reviews / 10.0)

        products_with_sentiment.append(
            {
                "title": p.get("title") or "Unknown",
                "price": p.get("price") or "N/A",
                "rating": p.get("rating") or "N/A",
                "reviews": str(reviews),
                "availability": p.get("availability") or "Unknown",
                "positive_reviews": positive_est,
                "negative_reviews": negative_est,
                "_promote_score": promote_score,
            }
        )

    # Top 5 to promote: sort by promote_score (positive sentiment + volume)
    sorted_by_promote = sorted(
        products_with_sentiment,
        key=lambda x: (x["_promote_score"], x["positive_reviews"], _to_int(x["reviews"], 0)),
        reverse=True,
    )
    recommended = []
    for p in sorted_by_promote[:5]:
        rec = {k: v for k, v in p.items() if not k.startswith("_")}
        recommended.append(rec)

    return {
        "products_with_sentiment": [
            {k: v for k, v in p.items() if not k.startswith("_")}
            for p in products_with_sentiment
        ],
        "recommended_to_promote": recommended,
    }

