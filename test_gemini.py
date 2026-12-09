from dotenv import load_dotenv
from google import genai
import os
import time

load_dotenv()

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)

start = time.time()

try:
    response = client.models.generate_content(
        model=os.getenv("GEMINI_MODEL"),
        contents="Write a short LinkedIn post about learning Python."
    )

    print("Generated post:")
    print(response.text)
    print("Time taken:", round(time.time() - start, 2), "seconds")

except Exception as e:
    print("Error type:", type(e).__name__)
    print("Error:", repr(e))