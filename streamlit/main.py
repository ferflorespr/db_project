from config import BASE_URL
import requests
import streamlit as st


st.title("Streamlit + Cloud FastAPI")




# --- Example 1: POST Request (Sending user input to FastAPI) ---
st.title("Car Tracking App")

# Quick test button to verify FastAPI responds
if st.button("Test API Connection"):
  try:
    res = requests.get(f"{BASE_URL}/", timeout=20)
    st.success(f"Connected! Status: {res.status_code}")
    st.json(res.json())
  except Exception as e:
    st.error(f"Connection failed: {e}")