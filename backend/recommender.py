"""
AI Marketing Campaign Recommendation — Decision Tree only.

All scoring, sentiment, platform choice, and discount tier use sklearn DecisionTree
(DecisionTreeRegressor and DecisionTreeClassifier).
"""
from typing import List, Dict, Any
import re
import statistics
import numpy as np
from sklearn.tree import DecisionTreeRegressor, DecisionTreeClassifier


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


def _parse_price(price_val: Any) -> float:
    raw = str(price_val or "").replace(",", "")
    m = re.search(r"\d+(\.\d+)?", raw)
    return float(m.group(0)) if m else 0.0


# --- Decision Tree: product promotion score (regressor) ---
def _build_product_features(products: List[Dict], get_price: bool = True) -> np.ndarray:
    rows = []
    for p in products:
        r = _to_float(p.get("rating"), 0.0)
        rev = _to_int(p.get("reviews"), 0)
        if get_price:
            pr = _parse_price(p.get("price"))
            rows.append([r, rev, pr])
        else:
            rows.append([r, rev])
    return np.array(rows) if rows else np.zeros((0, 3 if get_price else 2))


def _score_products_with_decision_tree(products: List[Dict]) -> List[float]:
    """Use DecisionTreeRegressor to predict promotion score from [rating, reviews, price]."""
    if not products:
        return []
    X = _build_product_features(products, get_price=True)
    # Target: engagement-like score (same idea as before, used only to train the tree)
    y = np.array([
        _to_float(p.get("rating"), 0) * (1 + _to_int(p.get("reviews"), 0) / 10.0)
        for p in products
    ])
    tree = DecisionTreeRegressor(max_depth=4, random_state=42)
    tree.fit(X, y)
    scores = tree.predict(X)
    return scores.tolist()


# --- Decision Tree: sentiment (positive/negative estimates) ---
def _sentiment_with_decision_tree(rating: float, reviews: int) -> tuple:
    """Use DecisionTreeRegressor to estimate positive/negative review counts from (rating, reviews)."""
    if reviews <= 0 or rating <= 0:
        return 0, 0
    # Train on synthetic targets: positive_ratio = (rating-1)/4 normalized with negative
    X_train = []
    y_pos = []
    for r in [1.0, 2.0, 3.0, 4.0, 5.0]:
        for n in [1, 5, 10, 20, 50]:
            pos_r = max(0, min(1, (r - 1) / 4.0))
            neg_r = max(0, min(1, (5 - r) / 4.0))
            tot = pos_r + neg_r
            if tot > 0:
                pos_r, neg_r = pos_r / tot, neg_r / tot
            X_train.append([r, n])
            y_pos.append(round(n * pos_r))
    X_train = np.array(X_train)
    y_pos = np.array(y_pos)
    tree = DecisionTreeRegressor(max_depth=3, random_state=42)
    tree.fit(X_train, y_pos)
    pos_est = int(max(0, round(tree.predict([[rating, reviews]])[0])))
    neg_est = max(0, reviews - pos_est)
    return pos_est, neg_est


# --- Decision Tree: discount tier (classifier 0=low, 1=mid, 2=high) ---
def _discount_tier_with_decision_tree(rating: float, reviews: int) -> int:
    """DecisionTreeClassifier: (rating, reviews) -> discount tier 0, 1, or 2."""
    X_train = []
    y_train = []
    for r in [2.0, 3.0, 4.0, 4.5, 5.0]:
        for n in [0, 3, 5, 10, 20, 50]:
            if r >= 4.5 and n >= 20:
                tier = 2
            elif r >= 4.0 and n >= 5:
                tier = 1
            else:
                tier = 0
            X_train.append([r, n])
            y_train.append(tier)
    tree = DecisionTreeClassifier(max_depth=3, random_state=42)
    tree.fit(np.array(X_train), np.array(y_train))
    return int(tree.predict([[rating, reviews]])[0])


# --- Decision Tree: platform recommendation (binary classifier per platform) ---
PLATFORM_INFO = [
    ("Instagram Ads", "Instagram Ads reach a highly engaged, visually-driven audience. Ideal for lifestyle and aspirational products with strong imagery. Use carousel and story ads to showcase multiple products and drive traffic to your store.", "Holiday (Nov–Dec) and Spring/Summer — peak shopping and new-season demand.", 2),
    ("YouTube Ads", "YouTube Ads work best for products that benefit from demonstration or storytelling. Skippable in-stream and discovery ads help build brand awareness and reach intent-driven viewers. Use for hero products where you can show quality and use cases in 15–30 seconds.", "Holiday (Oct–Dec) and Back-to-School (Aug–Sep) — when purchase intent is highest.", 2),
    ("Instagram Influencers", "Influencer posts and reels add authenticity and trust. Choose micro- or macro-influencers whose audience matches your brand. Strong reviews and ratings give influencers credible content to share and drive conversions.", "Summer and Holiday — when social feeds are most active and gifting peaks.", 3),
    ("TV Ads (Connected TV / OTT)", "TV-style ads on streaming (OTT/CTV) offer broad reach and premium positioning. Best for one or two hero products with a clear, simple message. Use short 15–30 second spots to build brand recall and direct viewers to your site or app.", "Holiday (Nov–Dec) and major sale events (Black Friday, Prime Day) — when ad spend pays off most.", 1),
    ("Facebook Ads", "Facebook Ads offer precise targeting by interest, behavior, and demographics. Effective for mid- to low-priced products and impulse buys. Use lead forms, catalog ads, and retargeting to convert warm audiences.", "Year-round; boost during Black Friday, Valentine's, and Mother's Day for seasonal spikes.", 3),
    ("Google Ads (Search)", "Search ads capture users actively looking for your product or category. Best for brand and category keywords to convert high-intent traffic. Combine with Shopping ads to show product images and prices directly in search.", "Year-round; scale during Holiday and any sale period when search volume increases.", 3),
]


def _build_platform_synthetic_data() -> tuple:
    """Synthetic (avg_rating, avg_price, product_count, avg_reviews) and labels per platform."""
    np.random.seed(42)
    X_list = []
    # Labels: [insta_ads, youtube, insta_infl, tv, facebook, google]
    Y_list = [[] for _ in range(6)]
    for _ in range(80):
        avg_r = round(np.random.uniform(2.5, 5.0), 1)
        avg_p = round(np.random.uniform(5, 100), 1)
        count = int(np.random.choice([3, 5, 8, 10, 15, 20]))
        avg_rev = int(np.random.uniform(0, 30))
        X_list.append([avg_r, avg_p, count, avg_rev])
        # Rules (mirror original logic)
        Y_list[0].append(1 if (avg_r >= 3.8 or avg_p >= 30) else 0)  # Instagram Ads
        Y_list[1].append(1 if (avg_p >= 40 or count >= 5) else 0)   # YouTube
        Y_list[2].append(1 if (avg_r >= 4.0 and avg_rev >= 5) else 0)  # Instagram Influencers
        Y_list[3].append(1 if (avg_p >= 50 or (avg_r >= 4.2 and count >= 10)) else 0)  # TV
        Y_list[4].append(1)  # Facebook always
        Y_list[5].append(1)  # Google always
    X = np.array(X_list)
    return X, Y_list


def _platform_trees():
    X, Y_list = _build_platform_synthetic_data()
    trees = []
    for i in range(6):
        clf = DecisionTreeClassifier(max_depth=4, random_state=42)
        clf.fit(X, np.array(Y_list[i]))
        trees.append(clf)
    return trees


_PLATFORM_TREES = None


def _get_platform_recommendations(avg_rating: float, avg_price: float, product_count: int, avg_reviews: float, top_titles: List[str]) -> List[Dict]:
    global _PLATFORM_TREES
    if _PLATFORM_TREES is None:
        _PLATFORM_TREES = _platform_trees()
    x = np.array([[avg_rating, avg_price, product_count, avg_reviews]])
    platforms = []
    for i, (name, why, season, n_prods) in enumerate(PLATFORM_INFO):
        if _PLATFORM_TREES[i].predict(x)[0] == 1:
            platforms.append({
                "platform": name,
                "why_choose": why,
                "products_to_promote": top_titles[:n_prods],
                "best_season": season,
            })
    if not platforms:
        platforms.append({
            "platform": "Facebook Ads",
            "why_choose": "Facebook Ads offer precise targeting by interest, behavior, and demographics.",
            "products_to_promote": top_titles[:3],
            "best_season": "Year-round.",
        })
    return platforms


def analyze_products(products: List[Dict[str, Any]], source_url: str) -> Dict[str, Any]:
    """
    Analysis using Decision Tree only: product score (regressor), platform (classifier), discount tier (classifier).
    """
    if not products:
        return {
            "summary": {"message": "No products found for analysis."},
            "top_products": [],
            "platform_recommendations": [],
            "discount_suggestions": [],
            "ad_captions": [],
        }

    # Enrich with parsed numbers
    enriched = []
    for p in products:
        rating = _to_float(p.get("rating"), 0.0)
        reviews = _to_int(p.get("reviews"), 0)
        price_num = _parse_price(p.get("price"))
        enriched.append({
            **p,
            "_rating_num": rating,
            "_reviews_num": reviews,
            "_price_num": price_num,
        })

    # --- Decision Tree: promotion score → top 5 products ---
    scores = _score_products_with_decision_tree(enriched)
    for i, e in enumerate(enriched):
        e["_score"] = scores[i] if i < len(scores) else 0.0
    top_products = sorted(enriched, key=lambda x: x["_score"], reverse=True)[:5]
    top_titles = [p.get("title") or "This product" for p in top_products]

    # Summary stats
    ratings = [p["_rating_num"] for p in enriched if p["_rating_num"] > 0]
    prices = [p["_price_num"] for p in enriched if p["_price_num"] > 0]
    review_counts = [p["_reviews_num"] for p in enriched]
    avg_rating = round(statistics.mean(ratings), 2) if ratings else 0.0
    avg_price = round(statistics.mean(prices), 2) if prices else 0.0
    avg_reviews = round(statistics.mean(review_counts), 2) if review_counts else 0.0

    summary = {
        "source_url": source_url,
        "product_count": len(products),
        "avg_rating": avg_rating,
        "avg_price": avg_price,
    }

    # --- Decision Tree: platform recommendations ---
    platforms = _get_platform_recommendations(avg_rating, avg_price, len(products), avg_reviews, top_titles)

    # --- Decision Tree: discount tier per top product ---
    discount_suggestions = []
    tier_messages = {
        0: "low social proof — focus on organic content first, then test small-budget ads.",
        1: "good traction — try a 10–15% discount or bundle with related items.",
        2: "bestseller — run a 5–10% limited-time discount and highlight reviews.",
    }
    for p in top_products:
        tier = _discount_tier_with_decision_tree(p["_rating_num"], p["_reviews_num"])
        title = p.get("title") or "This product"
        discount_suggestions.append(f"{title}: {tier_messages.get(tier, tier_messages[0])}")

    # Ad captions (unchanged structure, use top 3 from tree-selected products)
    ad_captions = []
    for p in top_products[:3]:
        title = p.get("title") or "this product"
        price = p.get("price") or ""
        rating = p.get("rating") or ""
        base = f"Fall in love with {title} — a timeless piece designed for everyday wear. "
        if rating and rating != "N/A":
            base += f"Rated {rating}/5 by shoppers. "
        if price:
            base += f"Now available at {price}. "
        base += "Tap to shop and elevate your wardrobe. #NewArrivals #ShopNow"
        ad_captions.append({"product": title, "platform": "Instagram", "caption": base})

    return {
        "summary": summary,
        "top_products": [
            {"title": p.get("title"), "price": p.get("price"), "rating": p.get("rating"), "reviews": p.get("reviews"), "availability": p.get("availability")}
            for p in top_products
        ],
        "platform_recommendations": platforms,
        "discount_suggestions": discount_suggestions,
        "ad_captions": ad_captions,
    }


def compute_sentiment_and_recommendations(products: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Sentiment (positive/negative) and top 5 to promote using Decision Tree only.
    Positive/negative estimates from DecisionTreeRegressor; promote score from DecisionTreeRegressor.
    """
    if not products:
        return {"products_with_sentiment": [], "recommended_to_promote": []}

    # One Decision Tree for promote score on all products (same logic as analyze_products)
    X_all = _build_product_features(products, get_price=True)
    if len(X_all) > 0:
        y_all = np.array([_to_float(p.get("rating"), 0) * (1 + _to_int(p.get("reviews"), 0) / 10.0) for p in products])
        tree = DecisionTreeRegressor(max_depth=4, random_state=42)
        tree.fit(X_all, y_all)
        promote_scores = tree.predict(X_all).tolist()
    else:
        promote_scores = [0.0] * len(products)

    products_with_sentiment = []
    for i, p in enumerate(products):
        rating = _to_float(p.get("rating"), 0.0)
        reviews = _to_int(p.get("reviews"), 0)
        pos_est, neg_est = _sentiment_with_decision_tree(rating, reviews)
        promote_score = promote_scores[i] if i < len(promote_scores) else 0.0
        products_with_sentiment.append({
            "title": p.get("title") or "Unknown",
            "price": p.get("price") or "N/A",
            "rating": p.get("rating") or "N/A",
            "reviews": str(reviews),
            "availability": p.get("availability") or "Unknown",
            "positive_reviews": pos_est,
            "negative_reviews": neg_est,
            "_promote_score": promote_score,
        })

    sorted_by_promote = sorted(products_with_sentiment, key=lambda x: (x["_promote_score"], x["positive_reviews"], _to_int(x["reviews"], 0)), reverse=True)
    recommended = [{k: v for k, v in p.items() if not k.startswith("_")} for p in sorted_by_promote[:5]]

    return {
        "products_with_sentiment": [{k: v for k, v in p.items() if not k.startswith("_")} for p in products_with_sentiment],
        "recommended_to_promote": recommended,
    }
