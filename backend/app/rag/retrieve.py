import os
import requests
import re
from collections import Counter, defaultdict
from app import config
from app.services.database import get_database
from app.rag.bm25 import rank_bm25

# app.config loads the existing backend .env file.
OLLAMA_URL = os.environ["OLLAMA_URL"].rstrip("/")
QDRANT_URL = os.environ["QDRANT_URL"].rstrip("/")
QDRANT_API_KEY = os.environ["QDRANT_API_KEY"]
COLLECTION = "qwen3_embedding_06b_pages"
EMBEDDING_MODEL = "qwen3-embedding:0.6b"
TOP_K = 10

# Read the counts for this question and rank the matching pages.
def retrieve_keyword_ids(question, limit=TOP_K):
    words = set(re.findall(r"\w+", question.lower()))
    if not words:
        return []

    # Make one SQL placeholder per search word.
    placeholders = ", ".join(["%s"] * len(words))
    database = get_database()
    connection = next(database)

    try:
        # Read both queries from the same database snapshot.
        connection.start_transaction(isolation_level="REPEATABLE READ", readonly=True)
        with connection.cursor() as cursor:
            # Get the total number of indexed pages and tokens.
            cursor.execute("SELECT COUNT(*), SUM(token_count) FROM pages WHERE token_count IS NOT NULL")
            total_pages, total_words = cursor.fetchone()

            # Get the term counts and lengths of matching pages.
            cursor.execute(f"""
                SELECT i.term, i.page_id, i.term_frequency, p.token_count
                FROM inverted_index AS i
                JOIN pages AS p ON p.id = i.page_id
                WHERE i.term IN ({placeholders}) AND p.token_count IS NOT NULL
                ORDER BY i.page_id
            """, tuple(words))
            rows = cursor.fetchall()
    finally:
        database.close()

    # Group the counts by page ID.
    term_counts = {}
    lengths = {}
    for term, page_id, frequency, token_count in rows:
        if page_id not in term_counts:
            term_counts[page_id] = Counter()

        term_counts[page_id][term] = frequency
        lengths[page_id] = token_count

    return rank_bm25(words, term_counts, lengths, total_pages, int(total_words or 0), limit)


# Load the slides selected by RRF.
def load_ranked_pages(ranked_page_ids):
    if not ranked_page_ids:
        return []

    # Fetch the saved text and source details by page ID.
    placeholders = ", ".join(["%s"] * len(ranked_page_ids))
    database = get_database()
    connection = next(database)

    # Turns the page IDs RRF picked into actual slide excerpts
    try:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(f"""
                SELECT p.id, d.filename, p.page_number, p.title AS page_title, p.text
                FROM pages AS p
                JOIN documents AS d ON d.id = p.document_id
                WHERE p.id IN ({placeholders})
            """, tuple(ranked_page_ids))
            rows = cursor.fetchall()
    finally:
        database.close()

    # Look up each page by ID.
    pages = {}
    for row in rows:
        pages[row["id"]] = row

    # Return the pages in RRF order.
    results = []
    for ranked_page_id in ranked_page_ids:
        if ranked_page_id in pages:
            results.append({"id": ranked_page_id, "payload": pages[ranked_page_id]})

    return results


# Combine the two rankings and return the best page IDs.
def fuse_rankings(vector_ids, keyword_ids, limit=3):
    scores = {}
    for ranking in (vector_ids, keyword_ids):
        for rank, page_id in enumerate(ranking, start=1):
            scores[page_id] = scores.get(page_id, 0) + 1 / (60 + rank)
    
    # Return the highest-scoring page IDs.
    return sorted(scores, key=scores.get, reverse=True)[:limit]


# Embed a question and retrieve the three closest slides.
def retrieve_pages(question, hybrid=True):
    embedding_request = {
        "model": EMBEDDING_MODEL,
        "input": question,
        "truncate": False,
        "keep_alive": "10m"
    }

    # Use the same embedding model used during ingestion.
    response = requests.post(f"{OLLAMA_URL}/api/embed", json=embedding_request, timeout=300)
    response.raise_for_status()
    vector = response.json()["embeddings"][0]

    # Search Qdrant and include the stored text and source metadata.
    search_request = {
        "query": vector,
        "limit": TOP_K if hybrid else 3,
        "with_payload": True
    }
    headers = {"api-key": QDRANT_API_KEY}
    url = f"{QDRANT_URL}/collections/{COLLECTION}/points/query"

    response = requests.post(url, headers=headers, json=search_request, timeout=60)
    response.raise_for_status()

     # Keep vector-only retrieval available for comparison.
    vector_results = response.json()["result"]["points"]
    if not hybrid:
        return vector_results

    # Search the titles and text of the indexed pages with BM25.
    keyword_ids = retrieve_keyword_ids(question, limit=10)
    vector_ids = [point["id"] for point in vector_results]
    ranked_ids = fuse_rankings(vector_ids, keyword_ids)
    return load_ranked_pages(ranked_ids)
