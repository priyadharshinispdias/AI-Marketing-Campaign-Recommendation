import streamlit as st

st.set_page_config(page_title="Suggested Marketing Platforms", layout="wide")

st.title("Suggested Marketing Platforms")
st.markdown("Where to promote, **why** to choose each channel, **which products** to push, and **when** (season) to run campaigns.")

insights = st.session_state.get("scraped_insights") or {}
platforms = insights.get("platform_recommendations") or []

if not platforms:
    st.info("Go to the **Home** page, enter a store URL, and click **Scrape Data** first.")
else:
    # Support both new format (list of dicts) and legacy (list of strings)
    for i, rec in enumerate(platforms):
        if isinstance(rec, dict):
            platform_name = rec.get("platform") or "Marketing platform"
            why = rec.get("why_choose") or ""
            products = rec.get("products_to_promote") or []
            season = rec.get("best_season") or ""

            st.subheader(f"📢 {platform_name}")
            st.markdown("**Why choose this platform**")
            st.markdown(why)
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("**Products to promote**")
                if products:
                    for prod in products:
                        st.markdown(f"- {prod}")
                else:
                    st.caption("Use your top-rated products from the store.")
            with col2:
                st.markdown("**Best season to promote**")
                st.success(season)
            st.divider()
        else:
            st.markdown(f"- {rec}")

