import datetime
import html
import io
import os
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import requests
import streamlit as st
import yfinance as yf
from groq import Groq
from streamlit_autorefresh import st_autorefresh

try:
    from curl_cffi import requests as curl_requests
except ImportError:
    curl_requests = None

# ---------------------- PAGE CONFIG & REFRESH ----------------------
st.set_page_config(page_title='NSE Indices Heatmap Dashboard', layout="wide")
st_autorefresh(interval=300000, key="auto_refresh")

# ---------------------- CUSTOM CSS FOR ULTIMATE BEAUTY ----------------------
st.markdown("""
    <style>
    /* Global styles - Elegant, modern theme with gradients and shadows */
    .stApp {
        background: linear-gradient(to bottom right, #e6f0ff, #f0f4f8);
        color: #1e1e1e;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
    }
    /* Button styling - Vibrant, hover effects */
    .stButton > button {
        background: linear-gradient(135deg, #4CAF50, #45a049);
        color: white;
        border: none;
        border-radius: 8px;
        padding: 0.6rem 1.2rem;
        box-shadow: 0 4px 6px rgba(0,0,0,0.1);
        transition: all 0.3s ease;
    }
    .stButton > button:hover {
        background: linear-gradient(135deg, #45a049, #4CAF50);
        box-shadow: 0 6px 8px rgba(0,0,0,0.15);
        transform: translateY(-2px);
    }
    /* Selectbox and multiselect - Clean, with subtle borders */
    .stSelectbox > div, .stMultiselect > div {
        background-color: #ffffff;
        border: 1px solid #d1d1d1;
        border-radius: 8px;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
    }
    /* Header - Bold, centered with shadow */
    h1 {
        color: #007BFF;
        text-align: center;
        text-shadow: 1px 1px 2px rgba(0,0,0,0.1);
    }
    /* Caption - Elegant footer */
    .stCaption {
        text-align: center;
        color: #666666;
        font-style: italic;
    }
    /* Treemap - Enhanced hover and borders */
    .modebar {
        background-color: rgba(255,255,255,0.9) !important;
        border-radius: 8px;
        box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    }
    /* Pie chart - Smooth animations */
    .js-plotly-plot .plotly .modebar {
        left: 50%;
        transform: translateX(-50%);
    }
    /* Expander - Card-like with subtle gradient */
    .stExpander {
        background: linear-gradient(to bottom, #ffffff, #f9f9f9);
        border: 1px solid #e0e0e0;
        border-radius: 12px;
        box-shadow: 0 4px 8px rgba(0,0,0,0.05);
        transition: all 0.3s ease;
    }
    .stExpander:hover {
        box-shadow: 0 6px 12px rgba(0,0,0,0.1);
    }
    /* Spinner - Custom color */
    .stSpinner {
        color: #007BFF;
    }
    /* Divider - Stylish */
    hr {
        border: 0;
        height: 1px;
        background: linear-gradient(to right, transparent, #d1d1d1, transparent);
    }
    /* Add subtle animations for inputs */
    input, select {
        transition: border-color 0.3s ease;
    }
    input:focus, select:focus {
        border-color: #007BFF !important;
    }
    /* Market details styling */
    .market-details {
        background: #f9f9f9;
        border: 1px solid #e0e0e0;
        border-radius: 8px;
        padding: 1rem;
        margin-top: 1rem;
        box-shadow: 0 2px 4px rgba(0,0,0,0.05);
        line-height: 1.5;
    }
    </style>
    """, unsafe_allow_html=True)

# ---------------------- CONSTANTS & INDEX MAPPINGS ----------------------
NSE_WARMUP_URL = "https://www.nseindia.com/market-data/live-equity-market"
NSE_MARKET_WATCH_API = "https://www.nseindia.com/api/NextApi/apiClient/marketWatchApi"
NSE_ALL_INDICES_API = "https://www.nseindia.com/api/allIndices"

NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": NSE_WARMUP_URL,
}

# NSE's NextApi uses abbreviated index codes for several display names
DEFAULT_INDEX_API_MAP = {
    'NIFTY TOTAL MARKET': 'NIFTY TOTAL MKT',
    'NIFTY 50': 'NIFTY 50',
    'NIFTY NEXT 50': 'NIFTY NEXT 50',
    'NIFTY MIDCAP 50': 'NIFTY MIDCAP 50',
    'NIFTY MIDCAP 100': 'NIFTY MIDCAP 100',
    'NIFTY MIDCAP 150': 'NIFTY MIDCAP 150',
    'NIFTY SMALLCAP 50': 'NIFTY SMLCAP 50',
    'NIFTY SMALLCAP 100': 'NIFTY SMLCAP 100',
    'NIFTY SMALLCAP 250': 'NIFTY SMLCAP 250',
    'NIFTY MIDSMALLCAP 400': 'NIFTY MIDSML 400',
    'NIFTY 100': 'NIFTY 100',
    'NIFTY 200': 'NIFTY 200',
    'NIFTY AUTO': 'NIFTY AUTO',
    'NIFTY BANK': 'NIFTY BANK',
    'NIFTY ENERGY': 'NIFTY ENERGY',
    'NIFTY FINANCIAL SERVICES': 'NIFTY FIN SERVICE',
    'NIFTY FINANCIAL SERVICES 25/50': 'NIFTY FINSRV25 50',
    'NIFTY FMCG': 'NIFTY FMCG',
    'NIFTY IT': 'NIFTY IT',
    'NIFTY MEDIA': 'NIFTY MEDIA',
    'NIFTY METAL': 'NIFTY METAL',
    'NIFTY PHARMA': 'NIFTY PHARMA',
    'NIFTY PSU BANK': 'NIFTY PSU BANK',
    'NIFTY REALTY': 'NIFTY REALTY',
    'NIFTY PRIVATE BANK': 'NIFTY PVT BANK',
    'NIFTY DIVIDEND OPPORTUNITIES 50': 'NIFTY DIV OPPS 50',
    'NIFTY50 VALUE 20': 'NIFTY50 VALUE 20',
    'NIFTY100 QUALITY 30': 'NIFTY100 QUALTY30',
    'NIFTY50 EQUAL WEIGHT': 'NIFTY50 EQL WGT',
    'NIFTY100 EQUAL WEIGHT': 'NIFTY100 EQL WGT',
    'NIFTY100 LOW VOLATILITY 30': 'NIFTY100 LOWVOL30',
    'NIFTY ALPHA 50': 'NIFTY ALPHA 50',
    'NIFTY200 QUALITY 30': 'NIFTY200 QUALTY30',
    'NIFTY ALPHA LOW-VOLATILITY 30': 'NIFTY ALPHALOWVOL',
    'NIFTY200 MOMENTUM 30': 'NIFTY200MOMENTM30',
    'NIFTY COMMODITIES': 'NIFTY COMMODITIES',
    'NIFTY INDIA CONSUMPTION': 'NIFTY CONSUMPTION',
    'NIFTY CPSE': 'NIFTY CPSE',
    'NIFTY INFRASTRUCTURE': 'NIFTY INFRA',
    'NIFTY MNC': 'NIFTY MNC',
    'NIFTY GROWTH SECTORS 15': 'NIFTY GROWSECT 15',
    'NIFTY PSE': 'NIFTY PSE',
    'NIFTY SERVICES SECTOR': 'NIFTY SERV SECTOR',
    'NIFTY100 LIQUID 15': 'NIFTY100 LIQ 15',
    'NIFTY MIDCAP LIQUID 15': 'NIFTY MID LIQ 15',
}

# Constituent CSVs used for sector enrichment and Yahoo Finance fallback
NSEARCHIVES_CSV_MAP = {
    'NIFTY TOTAL MARKET': 'ind_niftytotalmarket_list.csv',
    'NIFTY 50': 'ind_nifty50list.csv',
    'NIFTY50 EQUAL WEIGHT': 'ind_nifty50list.csv',
    'NIFTY NEXT 50': 'ind_niftynext50list.csv',
    'NIFTY 100': 'ind_nifty100list.csv',
    'NIFTY100 EQUAL WEIGHT': 'ind_nifty100list.csv',
    'NIFTY 200': 'ind_nifty200list.csv',
    'NIFTY 500': 'ind_nifty500list.csv',
    'NIFTY MIDCAP 50': 'ind_niftymidcap50list.csv',
    'NIFTY MIDCAP 100': 'ind_niftymidcap100list.csv',
    'NIFTY MIDCAP 150': 'ind_niftymidcap150list.csv',
    'NIFTY SMALLCAP 50': 'ind_niftysmallcap50list.csv',
    'NIFTY SMALLCAP 100': 'ind_niftysmallcap100list.csv',
    'NIFTY SMALLCAP 250': 'ind_niftysmallcap250list.csv',
    'NIFTY MIDSMALLCAP 400': 'ind_niftymidsmallcap400list.csv',
    'NIFTY AUTO': 'ind_niftyautolist.csv',
    'NIFTY BANK': 'ind_niftybanklist.csv',
    'NIFTY ENERGY': 'ind_niftyenergylist.csv',
    'NIFTY FINANCIAL SERVICES': 'ind_niftyfinancelist.csv',
    'NIFTY FINANCIAL SERVICES 25/50': 'ind_niftyfinancialservices25-50list.csv',
    'NIFTY FMCG': 'ind_niftyfmcglist.csv',
    'NIFTY IT': 'ind_niftyitlist.csv',
    'NIFTY MEDIA': 'ind_niftymedialist.csv',
    'NIFTY METAL': 'ind_niftymetallist.csv',
    'NIFTY PHARMA': 'ind_niftypharmalist.csv',
    'NIFTY PSU BANK': 'ind_niftypsubanklist.csv',
    'NIFTY REALTY': 'ind_niftyrealtylist.csv',
    'NIFTY PRIVATE BANK': 'ind_nifty_privatebanklist.csv',
    'NIFTY COMMODITIES': 'ind_niftycommoditieslist.csv',
    'NIFTY INDIA CONSUMPTION': 'ind_niftyconsumptionlist.csv',
    'NIFTY CPSE': 'ind_niftycpselist.csv',
    'NIFTY INFRASTRUCTURE': 'ind_niftyinfralist.csv',
    'NIFTY MNC': 'ind_niftymnclist.csv',
    'NIFTY PSE': 'ind_niftypselist.csv',
    'NIFTY SERVICES SECTOR': 'ind_niftyservicelist.csv',
}

PREFERRED_GROQ_MODELS = [
    "qwen/qwen3.8-27b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "allam-2-7b",
]


# ---------------------- HTTP & NSE HELPERS ----------------------
def _build_http_clients():
    """Return ordered HTTP session factories: Chrome-impersonated curl_cffi first, then requests."""
    clients = []
    if curl_requests is not None:
        clients.append(("curl_cffi", lambda: curl_requests.Session(impersonate="chrome")))
    clients.append(("requests", requests.Session))
    return clients


def _nse_get_json(url, params=None, timeout=10):
    """Fetch JSON from NSE India with browser warm-up and TLS fingerprint fallback."""
    last_error = None
    for client_name, make_session in _build_http_clients():
        try:
            session = make_session()
            if client_name == "requests":
                session.headers.update(NSE_HEADERS)
            # Warm up on live-equity-market page so Akamai/NSE cookies are set
            warm = session.get(NSE_WARMUP_URL, timeout=timeout)
            if warm.status_code >= 400 and client_name == "curl_cffi":
                session.get("https://www.nseindia.com/", timeout=timeout)
            resp = session.get(url, params=params, headers=NSE_HEADERS, timeout=timeout)
            if resp.status_code != 200:
                last_error = f"{client_name} HTTP {resp.status_code}"
                continue
            return resp.json(), None
        except Exception as exc:
            last_error = f"{client_name}: {exc}"
    return None, last_error or "Unknown NSE request error"


def _fetch_csv_df(filename):
    """Download an NSE index constituent CSV from nsearchives or niftyindices mirror."""
    urls = [
        f"https://nsearchives.nseindia.com/content/indices/{filename}",
        f"https://www.niftyindices.com/IndexConstituent/{filename}",
    ]
    for url in urls:
        for _, make_session in _build_http_clients():
            try:
                session = make_session()
                resp = session.get(url, headers={"User-Agent": NSE_HEADERS["User-Agent"]}, timeout=10)
                if resp.status_code == 200 and "Symbol" in resp.text:
                    return pd.read_csv(io.StringIO(resp.text))
            except Exception:
                continue
    return pd.DataFrame()


# ---------------------- CACHING & DATA LOADERS ----------------------
@st.cache_data(ttl=86400)
def get_nse_index_map():
    """Fetch display-name -> API-symbol index map from NSE, merged with static fallback."""
    merged = dict(DEFAULT_INDEX_API_MAP)
    payload, _ = _nse_get_json(NSE_MARKET_WATCH_API, params={"functionName": "getIndexList"})
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        for group in payload["data"].values():
            if isinstance(group, dict):
                for display_name, api_symbol in group.items():
                    if display_name and api_symbol:
                        merged[display_name] = api_symbol
    return merged


@st.cache_data(ttl=86400)
def get_sector_map_from_nse_total_market():
    """Fetch official NSE Symbol -> Industry mapping for NIFTY Total Market (750+ stocks)."""
    sector_map = {}

    # Seed from local sector_map.csv first so offline environments still work
    if os.path.exists("sector_map.csv"):
        try:
            local_df = pd.read_csv("sector_map.csv", index_col=0)
            if "sector" in local_df.columns:
                for idx_sym, sec in local_df["sector"].dropna().items():
                    clean_sym = str(idx_sym).replace(".NS", "").strip()
                    sector_map[clean_sym] = str(sec).strip()
        except Exception:
            pass

    # Overlay fresh official NSE Total Market classifications
    df_map = _fetch_csv_df("ind_niftytotalmarket_list.csv")
    if not df_map.empty and {"Symbol", "Industry"}.issubset(df_map.columns):
        df_map = df_map.dropna(subset=["Symbol", "Industry"]).drop_duplicates(subset=["Symbol"])
        for sym, ind in zip(df_map["Symbol"], df_map["Industry"]):
            sector_map[str(sym).strip()] = str(ind).strip()

    return sector_map


@st.cache_data(ttl=86400)
def get_sector_data_yfinance(symbols):
    """Fetch sector/industry for missing symbols via Yahoo Finance in parallel (bounded)."""
    sector_map = {}
    targets = list(dict.fromkeys(symbols))[:40]
    if not targets:
        return sector_map

    def _lookup(yf_sym):
        try:
            info = yf.Ticker(yf_sym).info
            return yf_sym, info.get("sector") or info.get("industry") or "Other"
        except Exception:
            return yf_sym, "Other"

    with ThreadPoolExecutor(max_workers=8) as pool:
        for yf_sym, sector in pool.map(_lookup, targets):
            sector_map[yf_sym] = sector
    return sector_map


def enrich_sectors(df, index_name):
    """Attach official NSE sectors without dropping constituents that lack sector metadata."""
    sector_map = dict(get_sector_map_from_nse_total_market())

    # If index has its own constituent CSV, overlay any extra symbols (e.g. niche indices)
    csv_name = NSEARCHIVES_CSV_MAP.get(index_name)
    if csv_name and csv_name != "ind_niftytotalmarket_list.csv":
        df_idx_csv = _fetch_csv_df(csv_name)
        if not df_idx_csv.empty and {"Symbol", "Industry"}.issubset(df_idx_csv.columns):
            for sym, ind in zip(df_idx_csv["Symbol"], df_idx_csv["Industry"]):
                if pd.notna(sym) and pd.notna(ind):
                    sector_map.setdefault(str(sym).strip(), str(ind).strip())

    df = df.copy()
    df["sector"] = df["symbol"].astype(str).map(sector_map)

    # Try Yahoo Finance only for a small set of genuinely unmapped symbols
    missing_mask = df["sector"].isna()
    if missing_mask.any():
        missing_yf = df.loc[missing_mask, "yf_symbol"].tolist()
        if len(missing_yf) <= 40:
            yf_sectors = get_sector_data_yfinance(missing_yf)
            df.loc[missing_mask, "sector"] = df.loc[missing_mask, "yf_symbol"].map(yf_sectors)

    df["sector"] = df["sector"].fillna("Other")
    return df


def _fetch_yfinance_fallback(category):
    """Fallback index loader using nsearchives constituent CSVs + batched yf.download."""
    csv_name = NSEARCHIVES_CSV_MAP.get(category)
    if not csv_name:
        return pd.DataFrame(), f"No CSV fallback available for {category}."

    constituents = _fetch_csv_df(csv_name)
    if constituents.empty or "Symbol" not in constituents.columns:
        return pd.DataFrame(), f"Could not download constituent list ({csv_name})."

    constituents = constituents.drop_duplicates(subset=["Symbol"]).copy()
    symbols = [str(s).strip() for s in constituents["Symbol"].dropna()]
    yf_tickers = [f"{s}.NS" for s in symbols]

    # Download in chunks so broad indices like NIFTY TOTAL MARKET (750 tickers) succeed cleanly
    frames = []
    chunk_size = 150
    for i in range(0, len(yf_tickers), chunk_size):
        chunk = yf_tickers[i:i + chunk_size]
        try:
            raw = yf.download(
                chunk,
                period="5d",
                group_by="ticker",
                auto_adjust=True,
                progress=False,
                threads=True,
            )
        except Exception:
            continue

        if raw is None or raw.empty:
            continue

        is_multi = isinstance(raw.columns, pd.MultiIndex)
        for sym, ysym in zip(symbols[i:i + chunk_size], chunk):
            try:
                if is_multi:
                    if ysym not in raw.columns.get_level_values(0):
                        continue
                    sub = raw[ysym].dropna(subset=["Close"])
                else:
                    sub = raw.dropna(subset=["Close"])
                if sub.empty:
                    continue
                last_price = float(sub["Close"].iloc[-1])
                prev_close = float(sub["Close"].iloc[-2]) if len(sub) >= 2 else float(sub["Open"].iloc[-1])
                if not prev_close:
                    continue
                vol = float(sub["Volume"].iloc[-1]) if "Volume" in sub and pd.notna(sub["Volume"].iloc[-1]) else 0.0
                change = last_price - prev_close
                pchange = (change / prev_close) * 100.0
                turnover_cr = round(max((last_price * vol) / 1e7, 0.01), 2)
                frames.append({
                    "symbol": sym,
                    "yf_symbol": ysym,
                    "lastPrice": round(last_price, 2),
                    "previousClose": round(prev_close, 2),
                    "change": round(change, 2),
                    "pChange": round(pchange, 2),
                    "ffmc": turnover_cr,
                    "totalTradedVolume": int(vol),
                })
            except Exception:
                continue

    if not frames:
        return pd.DataFrame(), "Yahoo Finance fallback returned no price rows."

    df = pd.DataFrame(frames)
    if "Company Name" in constituents.columns:
        name_map = constituents.set_index("Symbol")["Company Name"].to_dict()
        df["companyName"] = df["symbol"].map(name_map)
    return df, None


@st.cache_data(ttl=300)
def fetch_index_data(category):
    """Fetch index constituents + price data from NSE NextApi with Yahoo Finance fallback."""
    index_map = get_nse_index_map()
    api_symbol = index_map.get(category, category)

    payload, nse_err = _nse_get_json(
        NSE_MARKET_WATCH_API,
        params={"functionName": "getIndicesData", "symbol": api_symbol},
    )

    if isinstance(payload, dict):
        inner = payload.get("data")
        rows = inner.get("data", []) if isinstance(inner, dict) else (inner if isinstance(inner, list) else [])
        df = pd.DataFrame(rows)
        if not df.empty:
            # Strip the top summary index row (priority == 1) instead of blind iloc[1:]
            if "priority" in df.columns:
                df = df[df["priority"] != 1].copy()
            elif "symbol" in df.columns:
                df = df[df["symbol"] != api_symbol].copy()

            if "meta" in df.columns:
                df = df.drop(columns=["meta"])

            if "symbol" in df.columns:
                df = df.dropna(subset=["symbol"]).drop_duplicates(subset=["symbol"], keep="first")

            for col in ["pChange", "ffmc", "lastPrice", "previousClose", "change", "totalTradedValue"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")

            if "ffmc" in df.columns:
                df["ffmc"] = (df["ffmc"] / 1e7).round(2)
                if "totalTradedValue" in df.columns:
                    fallback_size = (df["totalTradedValue"] / 1e7).round(2)
                    df["ffmc"] = df["ffmc"].fillna(fallback_size)
                df["ffmc"] = df["ffmc"].fillna(1.0).clip(lower=0.01)
            else:
                df["ffmc"] = 1.0

            df = df.dropna(subset=["pChange"]).reset_index(drop=True)
            if not df.empty:
                df["yf_symbol"] = df["symbol"].astype(str) + ".NS"
                return df, "NSE India Live", None

    # Layer 2 fallback: nsearchives CSV + batched yfinance
    df_yf, yf_err = _fetch_yfinance_fallback(category)
    if not df_yf.empty:
        return df_yf, "Yahoo Finance Fallback (box size = traded turnover proxy)", nse_err

    combined_err = f"NSE error: {nse_err or 'empty payload'}"
    if yf_err:
        combined_err += f" | Fallback error: {yf_err}"
    return pd.DataFrame(), "Unavailable", combined_err


@st.cache_data(ttl=300)
def get_index_details(category):
    """Backward-compatible helper returning only the index constituents DataFrame."""
    df, _, _ = fetch_index_data(category)
    return df


@st.cache_data(ttl=300)
def get_all_indices_metadata():
    """Fetch official NSE P/E, P/B, Dividend Yield and breadth stats for all indices."""
    payload, _ = _nse_get_json(NSE_ALL_INDICES_API)
    meta = {}
    if isinstance(payload, dict):
        for item in payload.get("data", []):
            for key_field in ("index", "indexSymbol"):
                val = item.get(key_field)
                if val:
                    meta[val] = item
    return meta


# ---------------------- GROQ API INTEGRATION ----------------------
def resolve_groq_api_key(override_key=""):
    """Resolve Groq API key safely from session override, st.secrets, or environment."""
    if override_key and override_key.strip():
        return override_key.strip()
    try:
        secret_val = st.secrets.get("GROQ_API_KEY")
        if secret_val:
            return str(secret_val).strip()
    except Exception:
        pass
    env_val = os.getenv("GROQ_API_KEY", "").strip()
    return env_val


def _build_groq_summary_context(df):
    """Create a compact, information-dense stats string for Groq without noisy columns."""
    adv = int((df["pChange"] > 0).sum())
    dec = int((df["pChange"] < 0).sum())
    unch = int((df["pChange"] == 0).sum())
    top_g = df.nlargest(3, "pChange")[["symbol", "pChange"]].to_dict("records")
    top_l = df.nsmallest(3, "pChange")[["symbol", "pChange"]].to_dict("records")
    sector_perf = (
        df.groupby("sector")["pChange"]
        .mean()
        .sort_values(ascending=False)
        .round(2)
        .to_dict()
    )
    top_sectors = dict(list(sector_perf.items())[:3])
    bot_sectors = dict(list(sector_perf.items())[-3:])
    return (
        f"Stocks={len(df)}, Advances={adv}, Declines={dec}, Unchanged={unch}, "
        f"Mean pChange={df['pChange'].mean():.2f}%, Median={df['pChange'].median():.2f}%, "
        f"StdDev={df['pChange'].std():.2f}%, Min={df['pChange'].min():.2f}%, Max={df['pChange'].max():.2f}%. "
        f"Total FFMC(Cr)={df['ffmc'].sum():,.0f}. "
        f"Top Gainers={top_g}. Top Losers={top_l}. "
        f"Strongest Sectors={top_sectors}. Weakest Sectors={bot_sectors}."
    )


@st.cache_data(ttl=300)
def get_market_details_groq(index_name, df_summary, groq_api_key):
    """Generate concise AI market insights using an active Groq chat model."""
    if not groq_api_key:
        return (
            "Groq AI Insights unavailable: no GROQ_API_KEY configured. "
            "Add it in Streamlit Secrets, environment variables, or Settings above."
        )

    client = Groq(api_key=groq_api_key)
    prompt = f"""
Summarize today's performance of the {index_name} index on NSE using this data. Keep the summary under 75 words:
{df_summary}

In 4 concise numbered lines, highlight:
1) Overall index trend (average % change, breadth & volatility).
2) Market cap / weight drivers.
3) Sector performance leaders and laggards.
4) Notable sentiment or key movers.
Keep it neutral and data-driven. Do not include any preamble.
""".strip()

    try:
        available_ids = [m.id for m in client.models.list().data]
    except Exception as exc:
        return f"Groq API authentication/connection error: {exc}"

    # Exclude non-chat models (audio transcription, TTS, prompt guard)
    blocked_tokens = ("whisper", "orpheus", "prompt-guard", "tts")
    chat_available = [m for m in available_ids if not any(tok in m.lower() for tok in blocked_tokens)]

    candidates = [m for m in PREFERRED_GROQ_MODELS if m in chat_available]
    for m in chat_available:
        if m not in candidates:
            candidates.append(m)

    if not candidates:
        return "No active Groq chat models are enabled for this API key."

    last_error = None
    for model_id in candidates[:4]:
        try:
            # Reasoning models (gpt-oss-*) need extra token budget so final content isn't empty
            token_budget = 1024 if "gpt-oss" in model_id else 350
            chat_completion = client.chat.completions.create(
                messages=[{"role": "user", "content": prompt}],
                model=model_id,
                max_tokens=token_budget,
            )
            content = (chat_completion.choices[0].message.content or "").strip()
            if content:
                return content
            last_error = f"{model_id} returned empty content"
        except Exception as exc:
            last_error = f"{model_id}: {exc}"
            continue

    return f"Error generating AI insights: {last_error}"


# ---------------------- TOTAL MARKET INSIGHTS ----------------------
@st.cache_data(ttl=300)
def get_total_market_insights(df, index_name="NIFTY TOTAL MARKET"):
    """Compute aggregate market metrics cleanly from NSE metadata + live constituent DataFrame."""
    insights = {}
    insights['Total Market Cap (Cr)'] = f"{df['ffmc'].sum():,.0f}"
    insights['Number of Stocks'] = len(df)
    std_val = df['pChange'].std()
    insights['Volatility (Std Dev of pChange)'] = f"{std_val:.2f}%" if pd.notna(std_val) else "N/A"

    advances = int((df['pChange'] > 0).sum())
    declines = int((df['pChange'] < 0).sum())
    insights['Advances / Declines'] = f"{advances} / {declines}"

    meta = get_all_indices_metadata().get(index_name) or get_all_indices_metadata().get("NIFTY TOTAL MKT")
    if meta:
        insights['Index P/E'] = meta.get('pe') or 'N/A'
        insights['Index P/B'] = meta.get('pb') or 'N/A'
        dy = meta.get('dy')
        insights['Dividend Yield (%)'] = f"{dy}%" if dy else 'N/A'
    else:
        # Lightweight parallel sample of top 15 constituents if NSE allIndices is unavailable
        sample_syms = df.nlargest(15, 'ffmc')['symbol'].astype(str).apply(lambda s: f"{s}.NS").tolist()
        pe_ratios, div_yields = [], []

        def _fetch_ratios(sym):
            try:
                info = yf.Ticker(sym).info
                return info.get('trailingPE'), info.get('dividendYield')
            except Exception:
                return None, None

        with ThreadPoolExecutor(max_workers=6) as pool:
            for pe, dy in pool.map(_fetch_ratios, sample_syms):
                if pe and pe > 0:
                    pe_ratios.append(pe)
                if dy and dy > 0:
                    div_yields.append(dy * 100 if dy < 1 else dy)

        insights['Average P/E (Top 15 Sample)'] = round(sum(pe_ratios) / len(pe_ratios), 2) if pe_ratios else 'N/A'
        insights['Average Dividend Yield (%)'] = round(sum(div_yields) / len(div_yields), 2) if div_yields else 'N/A'

    top_gainers = df.nlargest(5, 'pChange')[['symbol', 'pChange']].reset_index(drop=True)
    top_losers = df.nsmallest(5, 'pChange')[['symbol', 'pChange']].reset_index(drop=True)
    return insights, top_gainers, top_losers


# ---------------------- CONFIG ----------------------
index_list = list(DEFAULT_INDEX_API_MAP.keys())


# ---------------------- TREEMAP & PIE HELPERS ----------------------
def prepare_treemap_data(df, slice_by):
    """Filter and configure treemap sizing and color scale safely."""
    work_df = df.copy()
    color_midpoint = None

    if slice_by == 'Market Cap':
        work_df = work_df[work_df['ffmc'] > 0].copy()
        slice_factor = 'ffmc'
        color_scale = px.colors.diverging.RdYlGn
        color_midpoint = 0
    elif slice_by == 'Gainers':
        work_df = work_df[work_df['pChange'] > 0].copy()
        slice_factor = 'pChange'
        color_scale = ['#e8f8e5', '#2e9e4f']
    else:  # Losers
        work_df = work_df[work_df['pChange'] < 0].copy()
        work_df['Abs'] = work_df['pChange'].abs()
        slice_factor = 'Abs'
        color_scale = ['#e04f2a', '#fde8e3']

    return work_df, slice_factor, color_scale, color_midpoint


def build_treemap(df, slice_factor, color_scale, color_midpoint=None, height=900):
    """Reusable treemap for both single and multi index modes."""
    kwargs = dict(
        path=['sector', 'symbol'],
        values=slice_factor,
        color='pChange',
        color_continuous_scale=color_scale,
        custom_data=['pChange', 'ffmc', 'sector'],
    )
    if color_midpoint is not None:
        kwargs['color_continuous_midpoint'] = color_midpoint

    fig = px.treemap(df, **kwargs)
    fig.update_layout(
        margin=dict(t=30, l=0, r=0, b=0),
        height=height,
        paper_bgcolor="rgba(0, 0, 0, 0)",
        plot_bgcolor="rgba(0, 0, 0, 0)",
    )
    fig.update_traces(
        hovertemplate=(
            '<b>%{label}</b><br>'
            'Sector: %{customdata[2]}<br>'
            'Size: %{value:,.2f}<br>'
            'Market Cap: %{customdata[1]:,.0f} Cr<br>'
            'pChange: %{customdata[0]:.2f}%'
            '<extra></extra>'
        ),
        texttemplate='%{label}<br>%{customdata[0]:.2f}%',
        textposition='middle center',
        marker=dict(cornerradius=8, line=dict(width=2, color='#ffffff')),
    )
    fig.update_coloraxes(showscale=False)
    return fig


def build_pie_chart(df):
    """Build market breadth donut chart for advances, declines, and unchanged stocks."""
    advances = int((df['pChange'] > 0).sum())
    declines = int((df['pChange'] < 0).sum())
    no_change = int((df['pChange'] == 0).sum())

    if advances + declines + no_change == 0:
        advances, declines, no_change = 0, 0, 1

    fig = px.pie(
        names=['Advances', 'Declines', 'No Change'],
        values=[advances, declines, no_change],
        color=['Advances', 'Declines', 'No Change'],
        color_discrete_sequence=['#3AA864', '#F38039', '#E0E0E0'],
    )
    fig.update_traces(hole=0.7, textinfo='none', marker=dict(line=dict(color='#ffffff', width=2)))
    fig.update_layout(
        width=180, height=180, showlegend=False,
        annotations=[dict(
            text=f'Positive: {advances}<br>Negative: {declines}',
            x=0.5, y=0.5, font_size=12, showarrow=False, font_color='#333333',
        )],
        margin=dict(l=0, r=0, t=0, b=0),
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def render_ai_insights(index_name, df, groq_api_key):
    """Render Groq AI market commentary cleanly without halting the rest of the UI."""
    summary_text = _build_groq_summary_context(df)
    market_details = get_market_details_groq(index_name, summary_text, groq_api_key)
    safe_html = html.escape(market_details).replace("\n", "<br>")
    st.markdown(
        f'<div class="market-details"><b>Market Insights (Powered by Groq AI):</b><br>{safe_html}</div>',
        unsafe_allow_html=True,
    )


# ---------------------- UI ----------------------
st.title("📊 NSE Indices Heatmap Dashboard")

ist_now = datetime.datetime.now(ZoneInfo("Asia/Kolkata")).strftime('%Y-%m-%d %H:%M:%S')
st.markdown(
    f"<div style='text-align: center; color: #007BFF; font-weight: bold; margin-bottom: 20px;'>Last Updated: {ist_now} IST</div>",
    unsafe_allow_html=True,
)

# Global filters in an expander at the top
with st.expander("⚙ Settings", expanded=True):
    col1, col2 = st.columns(2)
    with col1:
        mode = st.radio(
            "View Mode",
            ["Single Index", "Multi Index Comparison"],
            horizontal=True,
            help="Choose between detailed single index view or side-by-side comparisons.",
        )
    with col2:
        slice_by = st.selectbox(
            "Slice By",
            ["Market Cap", "Gainers", "Losers"],
            index=0,
            help="Determine how treemap boxes are sized and filtered.",
        )

    configured_key = resolve_groq_api_key()
    key_override = ""
    if not configured_key:
        key_override = st.text_input(
            "Groq API Key (optional, for AI Market Insights)",
            type="password",
            help="Set GROQ_API_KEY in .streamlit/secrets.toml or environment, or paste a key here for this session.",
        )
    groq_api_key = resolve_groq_api_key(key_override)

    st.caption("Auto-refreshes every 5 minutes for live data. 💹")

# ---------------------- SINGLE INDEX MODE ----------------------
if mode == "Single Index":
    with st.expander("Single Index Filters", expanded=True):
        col1, col2, col3 = st.columns(3)
        with col1:
            index_filter = st.selectbox("Choose Index", index_list, index=0, help="Select an NSE index to visualize.")
        with col2:
            search_query = st.text_input(
                "🔍 Search Stock Symbol",
                "",
                help="Filter stocks by symbol (case-insensitive).",
            )
        with col3:
            sort_by = st.selectbox(
                "Sort By",
                [
                    "pChange (High to Low)", "pChange (Low to High)",
                    "ffmc (High to Low)", "ffmc (Low to High)",
                ],
                help="Sort the data before rendering the treemap.",
            )

    with st.spinner("Fetching latest index data... 🌟"):
        df, data_source, fetch_error = fetch_index_data(index_filter)

    if not df.empty:
        st.caption(f"Data feed: {data_source} | Constituents loaded: {len(df)}")
        df = enrich_sectors(df, index_filter)

        if search_query.strip():
            df = df[df['symbol'].astype(str).str.contains(search_query.strip().upper(), regex=False, na=False)]

        if df.empty:
            st.warning(f"No stocks match symbol filter '{search_query}'.")
        else:
            # Sort before slicing
            sort_col = "pChange" if "pChange" in sort_by else "ffmc"
            sort_asc = "Low to High" in sort_by
            df = df.sort_values(by=sort_col, ascending=sort_asc)

            plot_df, slice_factor, color_scale, color_midpoint = prepare_treemap_data(df, slice_by)

            header1, header2 = st.columns([3, 1])
            with header1:
                if plot_df.empty:
                    st.warning(f"No stocks to display for '{slice_by}' in {index_filter}.")
                else:
                    fig = build_treemap(
                        plot_df,
                        slice_factor,
                        color_scale,
                        color_midpoint=color_midpoint,
                        height=625,
                    )
                    st.plotly_chart(fig, use_container_width=True)

            with header2:
                st.subheader("Advance/Decline Ratio :")
                pie_fig = build_pie_chart(df)
                st.plotly_chart(pie_fig, use_container_width=True)
                render_ai_insights(index_filter, df, groq_api_key)

            if index_filter == 'NIFTY TOTAL MARKET':
                st.subheader("Total Market Overview")
                with st.spinner("Computing total market insights... 📊"):
                    insights, top_gainers, top_losers = get_total_market_insights(df, index_filter)

                st.markdown("*Key Aggregates*")
                aggregate_df = pd.DataFrame(
                    [(k, str(v)) for k, v in insights.items()],
                    columns=['Metric', 'Value'],
                )
                st.table(aggregate_df)

                col_g, col_l = st.columns(2)
                with col_g:
                    st.markdown("*Top 5 Gainers*")
                    st.dataframe(top_gainers, use_container_width=True)
                with col_l:
                    st.markdown("*Top 5 Losers*")
                    st.dataframe(top_losers, use_container_width=True)

            with st.expander("📋 View Raw Data", expanded=False):
                preferred_cols = [
                    'symbol', 'companyName', 'sector', 'lastPrice', 'change',
                    'pChange', 'ffmc', 'open', 'dayHigh', 'dayLow',
                    'previousClose', 'totalTradedVolume',
                ]
                display_cols = [c for c in preferred_cols if c in df.columns] or list(df.columns)
                raw_view = df[display_cols].reset_index(drop=True)
                try:
                    st.dataframe(
                        raw_view.style.background_gradient(cmap='viridis', subset=['pChange']),
                        use_container_width=True,
                    )
                except Exception:
                    st.dataframe(raw_view, use_container_width=True)

                st.download_button(
                    "📥 Download as CSV",
                    raw_view.to_csv(index=False),
                    "index_data.csv",
                    "text/csv",
                    help="Download the filtered data as a CSV file.",
                )
    else:
        st.error(f"⚠ Failed to fetch data for {index_filter}. ({fetch_error})")

# ---------------------- MULTI INDEX MODE ----------------------
else:
    with st.expander("Multi Index Filters", expanded=True):
        selected_indices = st.multiselect(
            "Select up to 3 Indices",
            index_list,
            default=["NIFTY 50", "NIFTY BANK"],
            max_selections=3,
            help="Choose 1-3 indices for side-by-side comparison.",
        )

    if selected_indices:
        cols = st.columns(len(selected_indices))
        for i, idx in enumerate(selected_indices):
            with cols[i]:
                st.subheader(idx)
                with st.spinner(f"Fetching {idx} data... 🌟"):
                    df, data_source, fetch_error = fetch_index_data(idx)

                if not df.empty:
                    st.caption(f"Feed: {data_source} ({len(df)} stocks)")
                    df = enrich_sectors(df, idx)
                    plot_df, slice_factor, color_scale, color_midpoint = prepare_treemap_data(df, slice_by)

                    if not plot_df.empty:
                        fig = build_treemap(
                            plot_df,
                            slice_factor,
                            color_scale,
                            color_midpoint=color_midpoint,
                            height=625,
                        )
                        st.plotly_chart(fig, use_container_width=True)
                    else:
                        st.warning(f"No data to display for '{slice_by}' in {idx}.")

                    pie_fig = build_pie_chart(df)
                    st.plotly_chart(pie_fig, use_container_width=True)
                    render_ai_insights(idx, df, groq_api_key)
                else:
                    st.error(f"⚠ No data for {idx}. ({fetch_error})")
    else:
        st.info("Please select at least one index to compare. ✨")

st.markdown("---")
st.caption("Made with ❤ by M.Chandra Sekhara Sri Sai | Data sourced from NSE India and Yahoo Finance")
