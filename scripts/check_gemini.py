import os

from dotenv import load_dotenv
from google import genai


def main():
    load_dotenv()

    api_key = os.getenv("API_KEY")

    if not api_key:
        raise ValueError("API_KEY is not configured.")

    client = genai.Client(api_key=api_key)

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents="Reply with: Gemini API connected successfully.",
    )

    print(response.text)


if __name__ == "__main__":
    main()