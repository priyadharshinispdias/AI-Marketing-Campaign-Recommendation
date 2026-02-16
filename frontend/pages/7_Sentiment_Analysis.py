import streamlit as st
import pandas as pd
import requests

st.set_page_config(page_title="Sentiment Analysis", layout="wide")

st.title("Sentiment Analysis Dashboard")
st.markdown(
    "View estimated **positive** and **negative** reviews per product and the **top 5 products** recommended to promote."
)

results = st.session_state.get("scraped_results")

if not results:
    st.info("Go to the **Home** page, enter a store URL, and click **Scrape Data** first.")
else:
    with st.spinner("Computing sentiment and recommendations..."):
        try:
            response = requests.post(
                "http://127.0.0.1:8000/sentiment",
                json={"products": results},
                timeout=30,
            )
            data = response.json()
        except Exception as e:
            st.error(f"Could not reach backend. Is the server running?\n{e}")
            st.stop()

    if "error" in data:
        st.error(f"Backend error: {data['error']}")
        st.stop()

    products_with_sentiment = data.get("products_with_sentiment") or []
    recommended = data.get("recommended_to_promote") or []

    # --- Top 5 Recommended to Promote (show first) ---
    st.subheader("Top 5 Recommended Products to Promote")
    st.caption(
        "These products have the best combination of positive sentiment and review volume — ideal for campaigns."
    )
    if not recommended:
        st.warning("No recommended products (e.g. no ratings/reviews data).")
    else:
        for i, p in enumerate(recommended, 1):
            with st.container():
                col1, col2, col3 = st.columns([2, 1, 1])
                with col1:
                    st.markdown(f"**{i}. {p.get('title', 'Unknown')}**")
                    st.caption(f"Price: {p.get('price', 'N/A')}  ·  Rating: {p.get('rating', 'N/A')}/5  ·  Reviews: {p.get('reviews', '0')}")
                with col2:
                    st.metric("Positive reviews", p.get("positive_reviews", 0))
                with col3:
                    st.metric("Negative reviews", p.get("negative_reviews", 0))
                st.divider()

    # --- Full table: each product's positive & negative reviews ---
    st.subheader("All Products: Positive vs Negative Reviews")
    st.caption(
        "Estimated counts are derived from each product's average rating and total review count."
    )
    if not products_with_sentiment:
        st.warning("No product sentiment data available.")
    else:
        df = pd.DataFrame(products_with_sentiment)
        # Reorder columns for clarity
        cols = ["title", "price", "rating", "reviews", "positive_reviews", "negative_reviews", "availability"]
        cols = [c for c in cols if c in df.columns]
        df = df[cols]
        df = df.rename(columns={
            "title": "Product",
            "price": "Price",
            "rating": "Rating",
            "reviews": "Total Reviews",
            "positive_reviews": "Positive Reviews",
            "negative_reviews": "Negative Reviews",
            "availability": "Availability",
        })
        st.dataframe(df, use_container_width=True)
