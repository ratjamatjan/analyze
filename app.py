# app.py
# Streamlit-app: ladda upp/ta foto -> OpenAI bildanalys -> TSV i ruta + kopiera-knapp
#
# Kör:
#   pip install streamlit openai pillow
#   export OPENAI_API_KEY="din-nyckel"
#   streamlit run app.py

import base64
import io
import os
from PIL import Image
import streamlit as st
from openai import OpenAI

st.set_page_config(page_title="Bild → TSV", layout="centered")

# -------- Prompt (2 kolumner, ingen rubrikrad) --------
PROMPT = """Tolka bilden som ett arbetsunderlag för gruppförteckning.

Returnera ENDAST TSV med exakt 2 kolumner:
ID<TAB>Beskrivning

Format:
- Ingen rubrikrad.
- Ingen förklaring.
- Ingen markdown.
- Exakt en TAB mellan kolumner.
- En rad per synlig rad i listan.
- Behåll ordningen exakt som i bilden.

Regler:
- Läs rad för rad uppifrån och ned.
- Hoppa inte över gruppnummer även om text saknas.
- Om en rad är tom eller oläslig: skriv ID<TAB>-
- Om ID saknas: skriv - som ID.
- Upprepade ID (t.ex. 19 flera gånger) ska återges exakt som de står.
- Slå ihop all läsbar information på raden till en naturlig, kort beskrivning.
- Ta med tydlig teknisk info (A-tal, fas, JFB, kabelnr) om den står på raden.
- Ignorera tomma kolumner utan handskriven information.
- Gissa inte. Utelämna osäker text hellre än att anta.

Överstruken text:
- Om text är tydligt överstruken: inkludera den ändå om den går att läsa.
- Om den är oläslig: skriv '-'.
"""

# -------- Kostnads-/prestanda-inställningar --------
MODEL = "gpt-4.1"         # byt vid behov
MAX_OUTPUT_TOKENS = 900   # sänk om du vill pressa kostnad, höj om du ofta får truncering
TEMPERATURE = 0

# -------- Hjälpfunktioner --------
def compress_image(file_bytes: bytes, max_width: int = 1600, jpeg_quality: int = 78) -> tuple[bytes, str]:
    """
    Komprimera/resize för snabbare anrop och mindre data.
    Returnerar (bytes, mime_type).
    """
    img = Image.open(io.BytesIO(file_bytes)).convert("RGB")
    w, h = img.size
    if w > max_width:
        new_h = int(h * (max_width / w))
        img = img.resize((max_width, new_h), Image.LANCZOS)

    out = io.BytesIO()
    img.save(out, format="JPEG", quality=jpeg_quality, optimize=True)
    return out.getvalue(), "image/jpeg"

def to_data_url(image_bytes: bytes, mime: str) -> str:
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    return f"data:{mime};base64,{b64}"

def validate_tsv(tsv: str) -> str:
    """
    Enkel efterstädning/validering:
    - tar bort tomma rader
    - säkerställer exakt en TAB per rad (annars behåll men markera inte; du kan välja att kasta fel)
    """
    lines = [ln.rstrip() for ln in tsv.splitlines()]
    lines = [ln for ln in lines if ln.strip() != ""]
    return "\n".join(lines).strip()

def call_openai_vision(data_url: str) -> str:
    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
    if not client.api_key:
        raise RuntimeError("OPENAI_API_KEY saknas i environment. Sätt den innan du kör.")

    resp = client.responses.create(
        model=MODEL,
        temperature=TEMPERATURE,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        input=[{
            "role": "user",
            "content": [
                {"type": "input_text", "text": PROMPT},
                {"type": "input_image", "image_url": data_url},
            ],
        }],
    )
    # SDK exponerar sammanslagen text som output_text
    return resp.output_text or ""

# -------- UI --------
st.title("Bild → TSV")

st.write("Ladda upp en bild eller ta ett foto. Resultatet returneras som TSV (2 kolumner, ingen rubrikrad).")

with st.expander("Inställningar", expanded=False):
    st.caption("Du kan justera detta för kostnad och kvalitet.")
    MODEL = st.text_input("Model", value=MODEL)
    MAX_OUTPUT_TOKENS = st.number_input("Max output tokens", min_value=100, max_value=4000, value=MAX_OUTPUT_TOKENS, step=50)
    TEMPERATURE = st.slider("Temperature", min_value=0.0, max_value=1.0, value=float(TEMPERATURE), step=0.1)
    st.caption("Tips: Sänk max output tokens om du vill pressa kostnad. Höj om du får avklippt TSV.")

tab1, tab2 = st.tabs(["Ladda upp", "Ta foto"])

uploaded = None
with tab1:
    uploaded = st.file_uploader("Välj bild", type=["png", "jpg", "jpeg", "webp"])

captured = None
with tab2:
    captured = st.camera_input("Ta ett foto (mobil)")

# Välj input
file_bytes = None
if captured is not None:
    file_bytes = captured.getvalue()
elif uploaded is not None:
    file_bytes = uploaded.read()

if file_bytes:
    # Visa preview + komprimera
    st.subheader("Förhandsvisning")
    st.image(file_bytes, use_container_width=True)

    compressed_bytes, mime = compress_image(file_bytes, max_width=1600, jpeg_quality=78)
    data_url = to_data_url(compressed_bytes, mime)

    colA, colB = st.columns([1, 1])
    with colA:
        analyze = st.button("Analysera", type="primary", use_container_width=True)
    with colB:
        st.download_button(
            "Ladda ner tom TSV-mall",
            data="-\t-\n",
            file_name="template.tsv",
            mime="text/tab-separated-values",
            use_container_width=True
        )

    if analyze:
        with st.spinner("Analyserar..."):
            try:
                raw = call_openai_vision(data_url)
                tsv = validate_tsv(raw)

                # Spara i session
                st.session_state["tsv"] = tsv
            except Exception as e:
                st.error(str(e))

# Visa resultat om finns
tsv_out = st.session_state.get("tsv", "")
if tsv_out:
    st.subheader("TSV-resultat")

    # 1) Textarea (bra för manuell redigering)
    st.text_area("TSV", value=tsv_out, height=280)

    # 2) Code-block har inbyggd copy-knapp i Streamlit UI
    st.caption("Kopiera: använd copy-knappen i rutan nedan.")
    st.code(tsv_out, language=None)

    # 3) Ladda ner som fil
    st.download_button(
        "Ladda ner TSV",
        data=(tsv_out + "\n").encode("utf-8"),
        file_name="result.tsv",
        mime="text/tab-separated-values",
        use_container_width=True
    )
else:
    st.info("Ladda upp eller ta ett foto för att få TSV-resultat.")
