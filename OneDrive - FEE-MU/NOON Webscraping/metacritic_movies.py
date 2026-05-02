import re
import csv
import json
import time
import random
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE_URL = "https://www.metacritic.com"
START_URL = "https://www.metacritic.com/browse/movie/all/all/2025/metascore/?network=amazon&network=apple-tv-plus&network=disney-plus&network=hulu&network=itunes&network=max&network=netflix&network=prime-video&network=starz&network=youtube-premium&genre=action&genre=adventure&genre=animation&genre=biography&genre=comedy&genre=crime&genre=drama&genre=family&genre=fantasy&genre=game---show&genre=sci---fi&genre=sport&genre=war"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.metacritic.com/",
}


def sleep_random(a=2.5, b=6.0):
    time.sleep(random.uniform(a, b))


def clean_text(text):
    if not text:
        return None
    return re.sub(r"\s+", " ", text).strip()


def extract_first(pattern, text, flags=re.I | re.S):
    m = re.search(pattern, text, flags)
    return clean_text(m.group(1)) if m else None


def extract_section(text, start_label, end_labels=None):
    end_labels = end_labels or []
    m = re.search(re.escape(start_label) + r"\s*(.*)", text, re.I | re.S)
    if not m:
        return None

    section = m.group(1)
    cut_points = []
    for lbl in end_labels:
        m2 = re.search(re.escape(lbl), section, re.I)
        if m2:
            cut_points.append(m2.start())

    if cut_points:
        section = section[: min(cut_points)]

    return clean_text(section)


def safe_get(session, url, retries=3):
    for attempt in range(retries):
        try:
            r = session.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            return r
        except Exception as e:
            if attempt == retries - 1:
                raise e
            time.sleep(3 + attempt * 2)


def get_movie_links_from_browse(session, browse_url, limit=30):
    r = safe_get(session, browse_url)
    soup = BeautifulSoup(r.text, "html.parser")

    movie_links = []
    seen = set()

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()

        if href.startswith("/movie/"):
            full_url = urljoin(BASE_URL, href.split("?")[0])
            if full_url not in seen:
                seen.add(full_url)
                movie_links.append(full_url)

    return movie_links[:limit]


def parse_awards(text):
    awards_block = extract_section(
        text, "Awards", ["Related Movies", "Related News", "Overview", "Details"]
    )
    if not awards_block:
        return []

    parts = re.split(r"\n+|(?<=\.)\s+(?=[A-Z])", awards_block)
    return [clean_text(x) for x in parts if clean_text(x)]


def parse_where_to_watch(text):
    block = extract_section(
        text,
        "Where to Watch",
        ["Top Cast", "Critic Reviews", "User Reviews", "Details", "Videos", "Photos"],
    )
    if not block:
        return []

    lines = [clean_text(x) for x in block.split("\n") if clean_text(x)]
    cleaned = []
    bad_words = {"where to watch", "subscription required", "see all"}
    for item in lines:
        if item.lower() not in bad_words:
            cleaned.append(item)

    # unique preserve order
    result = []
    seen = set()
    for x in cleaned:
        if x not in seen:
            seen.add(x)
            result.append(x)
    return result


def scrape_movie_page(session, movie_url):
    sleep_random()

    r = safe_get(session, movie_url)
    soup = BeautifulSoup(r.text, "html.parser")
    text = soup.get_text("\n", strip=True)

    data = {
        "movie_url": movie_url,
        "movie_name": None,
        "metascore": None,
        "critic_review_count": None,
        "critic_positive": None,
        "critic_negative": None,
        "critic_mixed": None,
        "user_rating": None,
        "user_rating_count": None,
        "user_positive": None,
        "user_negative": None,
        "user_mixed": None,
        "film_summary": None,
        "type": [],
        "directed_by": None,
        "written_by": None,
        "where_to_watch": [],
        "release_date": None,
        "duration": None,
        "rating": None,
        "awards": [],
        "production_company": [],
        "summary": None,
    }

    h1 = soup.find("h1")
    if h1:
        data["movie_name"] = clean_text(h1.get_text(" ", strip=True))
    if not data["movie_name"]:
        data["movie_name"] = extract_first(r"^(.*?)\s*METASCORE", text)

    data["metascore"] = extract_first(r"METASCORE.*?\n\s*(\d{1,3})\b", text)
    data["critic_review_count"] = extract_first(
        r"Based on\s+([\d,]+)\s+Critic Reviews", text
    )

    critic_block = (
        extract_section(text, "METASCORE", ["USER SCORE", "Where to Watch", "Details"])
        or ""
    )
    data["critic_positive"] = extract_first(r"(\d+)\s+positive reviews", critic_block)
    data["critic_mixed"] = extract_first(
        r"(\d+)\s+(?:mixed|neutral)\s+reviews", critic_block
    )
    data["critic_negative"] = extract_first(r"(\d+)\s+negative reviews", critic_block)

    user_block = (
        extract_section(
            text, "USER SCORE", ["MY SCORE", "Where to Watch", "Top Cast", "Details"]
        )
        or ""
    )
    data["user_rating"] = extract_first(r"USER SCORE.*?\n\s*([0-9.]+)\b", text)
    data["user_rating_count"] = extract_first(
        r"Based on\s+([\d,]+)\s+User Ratings", text
    )
    data["user_positive"] = extract_first(r"(\d+)\s+positive reviews", user_block)
    data["user_mixed"] = extract_first(
        r"(\d+)\s+(?:mixed|neutral)\s+reviews", user_block
    )
    data["user_negative"] = extract_first(r"(\d+)\s+negative reviews", user_block)

    summary = extract_section(
        text,
        "Summary",
        [
            "Directed By:",
            "Written By:",
            "METASCORE",
            "USER SCORE",
            "Where to Watch",
            "Details",
        ],
    )
    data["film_summary"] = summary
    data["summary"] = summary

    data["directed_by"] = extract_first(
        r"Directed By:\s*(.*?)(?:Written By:|Where to Watch|Details|METASCORE)", text
    )
    data["written_by"] = extract_first(
        r"Written By:\s*(.*?)(?:Where to Watch|Details|METASCORE)", text
    )

    data["release_date"] = extract_first(r"Release Date:\s*(.*?)\s*Duration:", text)
    data["duration"] = extract_first(r"Duration:\s*(.*?)\s*Rating:", text)
    data["rating"] = extract_first(r"Rating:\s*(.*?)\s*Genres:", text)

    genres_block = extract_first(
        r"Genres:\s*(.*?)(?:Tagline:|Production Company:|Release Date:)", text
    )
    if genres_block:
        data["type"] = [
            clean_text(x) for x in re.split(r",\s*", genres_block) if clean_text(x)
        ]

    prod_block = extract_first(
        r"Production Company:\s*(.*?)(?:Release Date:|Duration:|Rating:|Genres:)", text
    )
    if prod_block:
        data["production_company"] = [
            clean_text(x) for x in re.split(r",\s*", prod_block) if clean_text(x)
        ]

    data["where_to_watch"] = parse_where_to_watch(text)
    data["awards"] = parse_awards(text)

    return data


def save_csv(data, filename="metacritic_movies_batch.csv"):
    fields = [
        "movie_url",
        "movie_name",
        "metascore",
        "critic_review_count",
        "critic_positive",
        "critic_negative",
        "critic_mixed",
        "user_rating",
        "user_rating_count",
        "user_positive",
        "user_negative",
        "user_mixed",
        "film_summary",
        "type",
        "directed_by",
        "written_by",
        "where_to_watch",
        "release_date",
        "duration",
        "rating",
        "awards",
        "production_company",
        "summary",
    ]

    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()

        for row in data:
            row_copy = row.copy()
            row_copy["type"] = " | ".join(row_copy.get("type", []))
            row_copy["where_to_watch"] = " | ".join(row_copy.get("where_to_watch", []))
            row_copy["awards"] = " | ".join(row_copy.get("awards", []))
            row_copy["production_company"] = " | ".join(
                row_copy.get("production_company", [])
            )
            writer.writerow(row_copy)


def save_json(data, filename="metacritic_movies_batch.json"):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main():
    session = requests.Session()

    movie_links = get_movie_links_from_browse(session, START_URL, limit=20)
    print(f"Found {len(movie_links)} movie links")

    all_movies = []
    for i, movie_url in enumerate(movie_links, start=1):
        try:
            print(f"[{i}/{len(movie_links)}] Scraping: {movie_url}")
            movie_data = scrape_movie_page(session, movie_url)
            all_movies.append(movie_data)

            # extra delay after each movie page
            sleep_random(3.0, 7.0)

        except Exception as e:
            print(f"Failed to scrape {movie_url}: {e}")

    save_csv(all_movies, "metacritic_movies_batch_20.csv")
    save_json(all_movies, "metacritic_movies_batch_20.json")
    print("Done. Saved CSV and JSON.")


if __name__ == "__main__":
    main()
